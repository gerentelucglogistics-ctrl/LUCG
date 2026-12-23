import { bultosDelItem, db, estadoLocalDelServidor, type BultoRuta, type EstadoLocal, type EventoEnviado, type EventoPendiente } from "../db";
import type { paths } from "@lucg/api-client";
import type { api as ApiReal } from "../lib";
import { conReintento } from "./almacen";
import type { ResultadoEvidencias } from "./evidencias";
import type { CambiosRuta } from "./ruta";
import { consultarTelefono, guardarEstadoTelefono, type EstadoTelefono } from "./telefono";

// Sincronización de la cola (D-05, D-10, D-13, D-14). Nada se borra hasta aceptado o duplicado (regla 4).
const TAMANO_LOTE = 50;
const MAX_ENVIADOS = 50;
const TIMEOUT_MS = 15000;
const INTERVALO_MS = 120_000;
const RUTA_EVENTOS = "/api/v1/sync/eventos" as const;
const CLAVE_ULTIMO_INTENTO = "lucg.ultimo_intento";
// El servidor ya guardó otra respuesta con esta clave (Pitfall 4): los ítems son idempotentes por su id, así que se
// reintenta con un lote nuevo. DISTINTA_DEL_LOTE no debería ocurrir (la clave siempre es el lote_id), igual se recupera.
const CODIGOS_LOTE_NUEVO = new Set(["IDEMPOTENCY_KEY_REUTILIZADA", "IDEMPOTENCY_KEY_DISTINTA_DEL_LOTE"]);
// Pitfall 5: el teléfono o la sesión no sirven; no es culpa de los ítems. La cola espera y la pantalla cambia (meta.telefono).
const CODIGOS_BLOQUEO: Record<string, EstadoTelefono> = {
  DISPOSITIVO_NO_REGISTRADO: "NO_REGISTRADO",
  DISPOSITIVO_REVOCADO: "REVOCADO",
  SESION_REVOCADA: "SESION_REVOCADA",
};

/** Guarda la hora del último intento de sincronización y la devuelve (pantalla Cola). */
export function marcarIntento(): string {
  const hora = new Date().toISOString();
  localStorage.setItem(CLAVE_ULTIMO_INTENTO, hora);
  return hora;
}
export const leerUltimoIntento = (): string | null => localStorage.getItem(CLAVE_ULTIMO_INTENTO);

type ItemApi = paths[typeof RUTA_EVENTOS]["post"]["requestBody"]["content"]["application/json"]["items"][number];
type EventoEnviable = Omit<EventoPendiente, "estado">;

type Resultado = "aceptado" | "duplicado" | "rechazado";
export interface ResultadoSync {
  enviados: number;
  aceptados: number;
  duplicados: number;
  rechazados: number;
  sinRed: boolean;
}
export interface DepsSync {
  api: typeof ApiReal;
  refrescarSesion: () => Promise<void>;
  ahora?: () => Date;
}

const vacio = (): ResultadoSync => ({ enviados: 0, aceptados: 0, duplicados: 0, rechazados: 0, sinRed: false });
// Pitfall 7: el orden es el de creación en el teléfono (seq), nunca la hora del dispositivo (el reloj puede retroceder).
const porSeq = (a: { seq: number }, b: { seq: number }) => a.seq - b.seq;

/** Código estable del problem+json (`title`, p. ej. DISPOSITIVO_REVOCADO) o, si no lo hay, `HTTP <status>`. */
function motivoDeError(error: unknown, status: number): string {
  const titulo = (error as { title?: unknown } | undefined)?.title;
  return typeof titulo === "string" && titulo ? titulo : `HTTP ${status}`;
}

function aItem(e: EventoEnviable): ItemApi {
  return { id: e.id, tipo: e.tipo, hora_dispositivo: e.hora_dispositivo, payload: e.payload };
}

/** Más reciente primero: por hora de envío y, a igual hora, por orden de creación. */
const recientePrimero = (a: EventoEnviado, b: EventoEnviado) => (a.enviado_en < b.enviado_en ? 1 : a.enviado_en > b.enviado_en ? -1 : b.seq - a.seq);

/** Conserva solo los MAX_ENVIADOS enviados más recientes. */
async function recortarEnviados(): Promise<void> {
  if ((await db.eventos_enviados.count()) <= MAX_ENVIADOS) return;
  const todos = await db.eventos_enviados.toArray();
  const sobran = todos.sort(recientePrimero).slice(MAX_ENVIADOS);
  await db.eventos_enviados.bulkDelete(sobran.map((e) => e.id));
}

/** Estado que confirma en sus bultos cada tipo de ítem aceptado o duplicado. */
const CONFIRMADO_POR_TIPO: Record<string, EstadoLocal> = {
  CUSTODIA_REPARTIDOR: "recibido",
  RUTA_INICIADA: "en_ruta",
  NOVEDAD: "con_novedad",
  REPROGRAMADO: "reprogramado",
  ENTREGA: "entregado",
};
/**
 * Avance de cada estado local: un ítem confirmado nunca hace retroceder un bulto que ya va más adelante. La novedad
 * queda entre la ruta y la entrega: una entrega posterior avanza (D-03) y una novedad confirmada tarde no devuelve un
 * entregado; un RUTA_INICIADA previo al reintento no borra la novedad que lo sigue (D-03).
 */
const AVANCE: Record<EstadoLocal, number> = {
  por_recibir: 0,
  recibido_pendiente: 1,
  recibido: 1,
  en_ruta_pendiente: 2,
  en_ruta: 2,
  novedad_pendiente: 3,
  con_novedad: 3,
  reprogramado: 3,
  entregado_pendiente: 4,
  entregado: 4,
};
const esPendiente = (e: EstadoLocal) => e.endsWith("_pendiente");
/**
 * Estado del servidor que deja en el bulto cada tipo de ítem aceptado o duplicado (WR-07). `estado` guarda el del
 * servidor al descargar; sin avanzarlo, revertir un rechazo posterior devolvería el bulto al estado de la mañana.
 */
const SERVIDOR_POR_TIPO: Record<string, BultoRuta["estado"]> = {
  CUSTODIA_REPARTIDOR: "EN_PODER_REPARTIDOR",
  RUTA_INICIADA: "EN_RUTA",
  NOVEDAD: "CON_NOVEDAD",
  REPROGRAMADO: "REPROGRAMADO",
  ENTREGA: "ENTREGADO",
};

/** Bultos que nombran los ítems de tipos que mueven el estado local. */
/**
 * IN-05 de 3.4: el único retroceso legítimo del servidor que confirma un ítem aceptado. Un bulto REPROGRAMADO vuelve a
 * EN_RUTA con la RUTA_INICIADA del reintento; la guarda `AVANCE` lo impedía (reprogramado va por delante de en_ruta).
 */
const RETROCESO_LEGITIMO: Partial<Record<BultoRuta["estado"], BultoRuta["estado"]>> = { REPROGRAMADO: "EN_RUTA" };

const bultosDe = (eventos: EventoEnviable[]): string[] => eventos.filter((e) => Object.hasOwn(CONFIRMADO_POR_TIPO, e.tipo)).flatMap(bultosDelItem);

/**
 * WR-02 generalizado: tras un rechazo, el bulto que el teléfono marcó «… (pendiente)» vuelve al estado que dio el
 * servidor (una recepción rechazada se puede volver a escanear; una ENTREGA rechazada deja el bulto en ruta). Si otro
 * ítem del mismo bulto sigue por subir, se queda como está. Corre dentro de una transacción sobre `eventos_pendientes`
 * y `bultos_ruta`, después de borrar y confirmar los aceptados del lote (IN-05).
 */
async function revertirBultos(rechazados: EventoEnviable[]): Promise<void> {
  const bultos = new Set(bultosDe(rechazados));
  if (!bultos.size) return;
  const ids = new Set(rechazados.map((e) => e.id));
  const porSubir = await db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando").toArray();
  for (const b of bultosDe(porSubir.filter((e) => !ids.has(e.id)))) bultos.delete(b);
  await db.bultos_ruta
    .where("bulto_id")
    .anyOf([...bultos])
    .modify((b) => {
      if (esPendiente(b.estado_local)) b.estado_local = estadoLocalDelServidor(b.estado);
    });
}

/**
 * Lo aceptado o duplicado queda confirmado en sus bultos (recibido, en_ruta, entregado), en orden de creación. Un
 * bulto que ya va más adelante no retrocede: una recepción aceptada no revierte «en ruta (pendiente)» (D-18). También
 * avanza `estado` (lo que el servidor ya confirmó, WR-07), para que un rechazo posterior revierta a lo confirmado y
 * no a la ruta de la mañana.
 */
async function confirmarBultos(hechos: EventoEnviable[]): Promise<void> {
  for (const e of [...hechos].sort(porSeq)) {
    const destino = Object.hasOwn(CONFIRMADO_POR_TIPO, e.tipo) ? CONFIRMADO_POR_TIPO[e.tipo] : undefined;
    const bultos = destino ? bultosDelItem(e) : [];
    if (!destino || !bultos.length) continue;
    const servidor = SERVIDOR_POR_TIPO[e.tipo];
    await db.bultos_ruta
      .where("bulto_id")
      .anyOf(bultos)
      .modify((b) => {
        if (AVANCE[b.estado_local] <= AVANCE[destino]) b.estado_local = destino;
        // `<=`: CON_NOVEDAD y REPROGRAMADO comparten avance y el último confirmado es el que deja el servidor.
        if (AVANCE[estadoLocalDelServidor(b.estado)] <= AVANCE[destino] || RETROCESO_LEGITIMO[b.estado] === servidor) b.estado = servidor;
      });
  }
}

/**
 * D-15, D-24: una ENTREGA con recaudo aceptada o duplicada deja COBRADO la parada de su envío en las rutas guardadas,
 * sin esperar la descarga: la pantalla y `registrarEntrega` ya no vuelven a ofrecer ni mandar el cobro (T-3.3-58).
 * Corre dentro de una transacción sobre `rutas`.
 */
async function marcarRecaudoCobrado(hechos: EventoEnviable[]): Promise<void> {
  const envios = new Set(
    hechos.flatMap((e) => (e.tipo === "ENTREGA" && e.payload.recaudo != null && typeof e.payload.envio_id === "string" ? [e.payload.envio_id] : [])),
  );
  if (!envios.size) return;
  await db.rutas
    .filter((r) => r.paradas.some((p) => envios.has(p.envio_id)))
    .modify((r) => {
      for (const p of r.paradas) if (envios.has(p.envio_id)) p.estado_recaudo = "COBRADO";
    });
}

async function usuarioActual(): Promise<string | null> {
  const valor = (await conReintento(() => db.meta.get("usuario_id")))?.valor;
  return typeof valor === "string" ? valor : null;
}

/**
 * D-11 (ADR-033 §10): ítems del usuario de la sesión que siguen en la cola fuera del lote y aún pueden subir
 * (pendientes o enviando). Los de otro usuario no cuentan: no viajan con este token.
 *
 * WR-07 de la revisión de 3.4: un rechazado (visto o no) no cuenta, porque nunca sube y «abra la app con señal» no lo
 * vacía. Así el último lote de un vaciado siempre reporta 0: todo ítem contado sale de la cola por otro POST, que
 * vuelve a reportar. Las fotos y firmas por subir tampoco cuentan: §10 habla de ítems de la cola (lo que mueve el
 * estado de un bulto y decide el FALTANTE); una foto no cambia ese estado, sube después de los eventos y ningún POST
 * de `/sync/eventos` la seguiría para bajar el contador a 0.
 */
async function colaRestante(enLote: string[]): Promise<number> {
  const usuario = await usuarioActual();
  if (!usuario) return 0;
  const ids = new Set(enLote);
  return conReintento(() =>
    db.eventos_pendientes
      .where("usuario_id")
      .equals(usuario)
      .filter((e) => !ids.has(e.id) && (e.estado === "pendiente" || e.estado === "enviando"))
      .count(),
  );
}

export function crearSincronizador(deps: DepsSync) {
  const ahora = deps.ahora ?? (() => new Date());
  let enCurso: Promise<ResultadoSync> | null = null;

  async function postLote(lote_id: string, items: EventoEnviable[]) {
    const restante = await colaRestante(items.map((e) => e.id));
    return deps.api.POST(RUTA_EVENTOS, {
      // D-11: X-Cola-Restante dice cuánto le queda al teléfono fuera de este lote (aviso del cierre de ruta).
      params: { header: { "Idempotency-Key": lote_id, "X-Cola-Restante": restante } },
      // El teléfono va en la cabecera X-Dispositivo-Id (lib.ts), no en el cuerpo.
      body: { lote_id, items: items.map(aItem) },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  }

  async function volverAPendiente(ids: string[]): Promise<void> {
    // Se conserva lote_id: el reintento reusa la misma clave de idempotencia (T-00.3-33).
    await conReintento(() => db.eventos_pendientes.where("id").anyOf(ids).modify((f) => { f.estado = "pendiente"; f.intentos += 1; }));
  }

  async function enviarLote(chunk: EventoPendiente[], res: ResultadoSync, loteNuevo = false): Promise<boolean> {
    const compartido = !loteNuevo && chunk[0].lote_id && chunk.every((e) => e.lote_id === chunk[0].lote_id) ? chunk[0].lote_id : undefined;
    const lote_id = compartido ?? crypto.randomUUID();
    const ids = chunk.map((e) => e.id);
    // Se fija y guarda el lote_id ANTES de enviar.
    await conReintento(() => db.eventos_pendientes.where("id").anyOf(ids).modify((f) => { f.estado = "enviando"; f.lote_id = lote_id; }));
    let respuesta;
    try {
      respuesta = await postLote(lote_id, chunk);
    } catch {
      // Sin red, timeout o abortado: manda el resultado del fetch, no navigator.onLine.
      await volverAPendiente(ids);
      res.sinRed = true;
      return false;
    }
    const status = respuesta.response.status;
    if (status === 401) {
      // Pitfall 12: se refresca la sesión sin tocar la cola; se reintenta en el siguiente disparo.
      await volverAPendiente(ids);
      try { await deps.refrescarSesion(); } catch { /* la cola espera */ }
      return false;
    }
    if (!respuesta.data) {
      const motivo = motivoDeError(respuesta.error, status);
      const bloqueo = Object.hasOwn(CODIGOS_BLOQUEO, motivo) ? CODIGOS_BLOQUEO[motivo] : undefined;
      if (bloqueo) {
        await volverAPendiente(ids);
        await guardarEstadoTelefono(bloqueo);
        return false;
      }
      if (CODIGOS_LOTE_NUEVO.has(motivo)) {
        // Pitfall 4: una sola vez con lote nuevo; si vuelve a pasar, el lote espera al siguiente disparo.
        if (!loteNuevo) return enviarLote(chunk, res, true);
        await volverAPendiente(ids);
        return false;
      }
      // WR-05: cualquier otro error del lote entero (403 por un cambio de rol, 409, 413 de un proxy, 422, 5xx) no es una
      // decisión del servidor sobre los ítems (D-14 es por ítem): vuelven a pendiente y la cola espera al siguiente
      // disparo. Solo `items[].resultado === "rechazado"` marca un ítem rechazado.
      await volverAPendiente(ids);
      return false;
    }
    const porId = new Map(respuesta.data.items.map((i) => [i.id, i]));
    const hechos: string[] = [];
    const sinRespuesta: string[] = [];
    const enviados: EventoEnviado[] = [];
    const rechazados: { key: string; changes: Partial<EventoPendiente> }[] = [];
    for (const e of chunk) {
      const r = porId.get(e.id);
      if (!r) { sinRespuesta.push(e.id); continue; }
      res.enviados += 1;
      if (r.resultado === "rechazado") {
        // D-14: queda en la cola sin reintento automático hasta que el repartidor lo vea.
        res.rechazados += 1;
        // D-10: `conflicto` dice si el rechazo quedó en la bandeja del coordinador (decisión del servidor, no del
        // teléfono); una respuesta guardada antes de 3.5 no lo trae y se trata como rechazo técnico.
        rechazados.push({ key: e.id, changes: { estado: "rechazado", motivo: r.motivo ?? "RECHAZADO", conflicto: r.conflicto ?? false, visto: false } });
      } else {
        if (r.resultado === "aceptado") res.aceptados += 1; else res.duplicados += 1;
        hechos.push(e.id);
        enviados.push({ ...e, estado: r.resultado, enviado_en: ahora().toISOString() });
      }
    }
    const idsRechazados = new Set(rechazados.map((r) => r.key));
    await conReintento(async () => {
      await db.transaction("rw", [db.eventos_pendientes, db.eventos_enviados, db.bultos_ruta, db.rutas], async () => {
        await db.eventos_pendientes.bulkUpdate(rechazados);
        await db.eventos_enviados.bulkPut(enviados);
        await db.eventos_pendientes.bulkDelete(hechos); // única forma de borrar de la cola
        // Primero se confirma lo aceptado y luego se revierte lo rechazado del mismo lote, para que el revert parta del
        // estado del servidor ya actualizado (IN-05: RUTA_INICIADA aceptada y NOVEDAD rechazada sobre un REPROGRAMADO
        // dejan el bulto en ruta; RUTA_INICIADA aceptada y ENTREGA rechazada, también).
        await confirmarBultos(enviados);
        await revertirBultos(chunk.filter((e) => idsRechazados.has(e.id)));
        await marcarRecaudoCobrado(enviados);
      });
    });
    if (sinRespuesta.length) await volverAPendiente(sinRespuesta);
    await recortarEnviados();
    return sinRespuesta.length === 0;
  }

  async function ejecutar(): Promise<ResultadoSync> {
    const res = vacio();
    // Solo los ítems del usuario de la sesión: los de otro usuario esperan en la cola y nunca se mandan con este token.
    const usuario = await usuarioActual();
    if (!usuario) return res;
    const filas = (await conReintento(() => db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando").toArray())).filter(
      (f) => f.usuario_id === usuario,
    );
    filas.sort(porSeq);
    for (let i = 0; i < filas.length; i += TAMANO_LOTE) {
      if (!(await enviarLote(filas.slice(i, i + TAMANO_LOTE), res))) break; // el orden de creación no se salta
    }
    return res;
  }

  function sincronizar(): Promise<ResultadoSync> {
    if (!enCurso) enCurso = ejecutar().finally(() => { enCurso = null; });
    return enCurso;
  }

  async function reenviarUltimos(n: number): Promise<Record<Resultado, number>> {
    const cuenta: Record<Resultado, number> = { aceptado: 0, duplicado: 0, rechazado: 0 };
    const usuario = await usuarioActual();
    if (!usuario) return cuenta;
    const propios = (await conReintento(() => db.eventos_enviados.toArray())).filter((e) => e.usuario_id === usuario);
    const ultimos = propios.sort(recientePrimero).slice(0, n).sort(porSeq);
    if (!ultimos.length) return cuenta;
    const lote_id = crypto.randomUUID();
    const r = await postLote(lote_id, ultimos);
    for (const i of r.data?.items ?? []) cuenta[i.resultado] += 1;
    return cuenta;
  }

  return { sincronizar, reenviarUltimos };
}

// Instancia ligada a la API real; se enlaza de forma diferida para no cargar Supabase al importar el módulo.
let ligado: ReturnType<typeof crearSincronizador> | null = null;
async function instancia() {
  if (!ligado) {
    const { api, supabase } = await import("../lib");
    ligado = crearSincronizador({
      api,
      refrescarSesion: async () => { await supabase.auth.refreshSession(); },
    });
  }
  return ligado;
}
export const sincronizar = async () => (await instancia()).sincronizar();
export const reenviarUltimos = async (n: number) => (await instancia()).reenviarUltimos(n);

export interface DepsCiclo {
  consultarTelefono: () => Promise<EstadoTelefono>;
  sincronizar: () => Promise<ResultadoSync>;
  subirEvidencias: () => Promise<ResultadoEvidencias>;
  descargarRuta: () => Promise<{ cambios: CambiosRuta } | void>;
}

/**
 * D-07 / D-17 / D-20: «teléfono → subir eventos → subir evidencias → bajar», con single-flight. Las evidencias van
 * después de los eventos porque solo suben las de una ENTREGA que ya salió de la cola. Un teléfono revocado sigue subiendo (la API acepta lo
 * previo a la revocación, D-02) pero solo uno ACTIVO descarga la ruta (T-3.2-54). Un fallo en un paso no detiene el resto.
 * Devuelve los cambios de la descarga (aviso de D-08) o null si no se descargó.
 */
export function crearCiclo(deps: DepsCiclo): () => Promise<CambiosRuta | null> {
  let enCurso: Promise<CambiosRuta | null> | null = null;
  async function ejecutar(): Promise<CambiosRuta | null> {
    const estado = await deps.consultarTelefono().catch((): EstadoTelefono => "DESCONOCIDO");
    await deps.sincronizar().catch(() => undefined);
    await deps.subirEvidencias().catch(() => undefined);
    if (estado !== "ACTIVO") return null;
    const descarga = await deps.descargarRuta().catch(() => undefined);
    return descarga?.cambios ?? null;
  }
  return () => {
    if (!enCurso) enCurso = ejecutar().finally(() => { enCurso = null; });
    return enCurso;
  };
}

let ciclo: (() => Promise<CambiosRuta | null>) | null = null;
export async function cicloCompleto(): Promise<CambiosRuta | null> {
  // La ruta se importa al usarla: ruta.ts carga lib.ts (Supabase) y este módulo no debe hacerlo al importarse.
  ciclo ??= crearCiclo({
    consultarTelefono: () => consultarTelefono(),
    sincronizar,
    subirEvidencias: async () => (await import("./evidencias")).subirEvidencias(),
    descargarRuta: async () => (await import("./ruta")).descargarRuta(),
  });
  return ciclo();
}

/**
 * ¿Hay ítems o evidencias (fotos y firmas, D-20) del usuario de la sesión por subir? Los de otro usuario no cuentan: con
 * este token no se suben.
 */
async function hayPendientes(): Promise<boolean> {
  const usuario = await usuarioActual();
  if (!usuario) return false;
  const n = await db.eventos_pendientes.where("usuario_id").equals(usuario).filter((f) => f.estado === "pendiente" || f.estado === "enviando").count();
  if (n > 0) return true;
  return (await db.fotos_pendientes.where("usuario_id").equals(usuario).filter((f) => f.estado === "pendiente").count()) > 0;
}

/**
 * ¿La ruta guardada más reciente espera la salida? Hoja ABIERTA con bultos ya recibidos: bodega suele registrar la
 * salida justo después de la recepción y, sin otra descarga, el teléfono no se entera (WR-03).
 */
async function esperaSalida(): Promise<boolean> {
  const ruta = await db.rutas.orderBy("fecha").last();
  if (ruta?.hoja?.estado !== "ABIERTA") return false;
  return (await db.bultos_ruta.where("fecha").equals(ruta.fecha).filter((b) => b.estado_local !== "por_recibir").count()) > 0;
}

/**
 * Disparadores de la skill pwa-offline (sin Background Sync, que iPhone no tiene): al abrir, con `online`, al volver a
 * primer plano y cada 2 min mientras haya pendientes o la ruta guardada espere la salida de bodega (WR-03). Devuelve
 * la función que quita los oyentes.
 */
export function iniciarDisparadores(ejecutarCiclo: () => Promise<unknown> = cicloCompleto): () => void {
  const intentar = () => {
    marcarIntento();
    void ejecutarCiclo().catch(() => {});
  };
  const alVolver = () => { if (document.visibilityState === "visible") intentar(); };
  const periodico = async () => {
    if ((await hayPendientes().catch(() => false)) || (await esperaSalida().catch(() => false))) intentar();
  };
  window.addEventListener("online", intentar);
  document.addEventListener("visibilitychange", alVolver);
  const timer = setInterval(() => void periodico(), INTERVALO_MS);
  intentar();
  return () => {
    window.removeEventListener("online", intentar);
    document.removeEventListener("visibilitychange", alVolver);
    clearInterval(timer);
  };
}
