import { db, estadoLocalDelServidor, type EventoEnviado, type EventoPendiente } from "../db";
import type { paths } from "@lucg/api-client";
import type { api as ApiReal } from "../lib";
import { conReintento } from "./almacen";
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

// 401 se resuelve refrescando la sesión; 408 y 429 son transitorios. El resto de 4xx es permanente.
const TRANSITORIOS_4XX = new Set([401, 408, 429]);
const esRechazoPermanente = (status: number) => status >= 400 && status < 500 && !TRANSITORIOS_4XX.has(status);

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

/** Bultos de las recepciones (CUSTODIA_REPARTIDOR) entre estos eventos. */
function bultosDeCustodia(eventos: EventoEnviable[]): string[] {
  return eventos.flatMap((e) => (e.tipo === "CUSTODIA_REPARTIDOR" && typeof e.payload.bulto_id === "string" ? [e.payload.bulto_id] : []));
}

/**
 * WR-02: tras un rechazo, el bulto marcado «recibido (pendiente)» vuelve al estado que dio el servidor: deja de contar
 * como recibido y se puede volver a escanear. Si otra recepción del mismo bulto sigue por subir, se queda como está.
 * Debe correr dentro de una transacción sobre `eventos_pendientes` y `bultos_ruta`.
 */
async function revertirRecepciones(rechazados: EventoEnviable[]): Promise<void> {
  const bultos = new Set(bultosDeCustodia(rechazados));
  if (!bultos.size) return;
  const ids = new Set(rechazados.map((e) => e.id));
  const porSubir = await db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando").toArray();
  for (const b of bultosDeCustodia(porSubir.filter((e) => !ids.has(e.id)))) bultos.delete(b);
  await db.bultos_ruta
    .where("bulto_id")
    .anyOf([...bultos])
    .modify((b) => {
      if (b.estado_local === "recibido_pendiente") b.estado_local = estadoLocalDelServidor(b.estado);
    });
}

async function usuarioActual(): Promise<string | null> {
  const valor = (await conReintento(() => db.meta.get("usuario_id")))?.valor;
  return typeof valor === "string" ? valor : null;
}

export function crearSincronizador(deps: DepsSync) {
  const ahora = deps.ahora ?? (() => new Date());
  let enCurso: Promise<ResultadoSync> | null = null;

  async function postLote(lote_id: string, items: EventoEnviable[]) {
    return deps.api.POST(RUTA_EVENTOS, {
      params: { header: { "Idempotency-Key": lote_id } },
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
      if (esRechazoPermanente(status)) {
        // Un 4xx de validación del lote no cambia al reintentar: dejarlo pendiente bloquearía la cola para siempre.
        // Queda rechazado y visible en Cola como los rechazos por ítem; la cola sigue con el siguiente lote.
        await conReintento(() =>
          db.transaction("rw", db.eventos_pendientes, db.bultos_ruta, async () => {
            await db.eventos_pendientes.where("id").anyOf(ids).modify((f) => { f.estado = "rechazado"; f.motivo = motivo; f.visto = false; });
            await revertirRecepciones(chunk);
          }),
        );
        res.enviados += ids.length;
        res.rechazados += ids.length;
        return true;
      }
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
        rechazados.push({ key: e.id, changes: { estado: "rechazado", motivo: r.motivo ?? "RECHAZADO", visto: false } });
      } else {
        if (r.resultado === "aceptado") res.aceptados += 1; else res.duplicados += 1;
        hechos.push(e.id);
        enviados.push({ ...e, estado: r.resultado, enviado_en: ahora().toISOString() });
      }
    }
    const recibidos = bultosDeCustodia(enviados);
    const idsRechazados = new Set(rechazados.map((r) => r.key));
    await conReintento(async () => {
      await db.transaction("rw", db.eventos_pendientes, db.eventos_enviados, db.bultos_ruta, async () => {
        await db.eventos_pendientes.bulkUpdate(rechazados);
        await revertirRecepciones(chunk.filter((e) => idsRechazados.has(e.id)));
        await db.eventos_enviados.bulkPut(enviados);
        await db.eventos_pendientes.bulkDelete(hechos); // única forma de borrar de la cola
        if (recibidos.length) await db.bultos_ruta.where("bulto_id").anyOf(recibidos).modify({ estado_local: "recibido" });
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
  descargarRuta: () => Promise<{ cambios: CambiosRuta } | void>;
}

/**
 * D-07 / D-17: «teléfono → subir → bajar», con single-flight. Un teléfono revocado sigue subiendo (la API acepta lo
 * previo a la revocación, D-02) pero solo uno ACTIVO descarga la ruta (T-3.2-54). Un fallo en un paso no detiene el resto.
 * Devuelve los cambios de la descarga (aviso de D-08) o null si no se descargó.
 */
export function crearCiclo(deps: DepsCiclo): () => Promise<CambiosRuta | null> {
  let enCurso: Promise<CambiosRuta | null> | null = null;
  async function ejecutar(): Promise<CambiosRuta | null> {
    const estado = await deps.consultarTelefono().catch((): EstadoTelefono => "DESCONOCIDO");
    await deps.sincronizar().catch(() => undefined);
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
    descargarRuta: async () => (await import("./ruta")).descargarRuta(),
  });
  return ciclo();
}

/** ¿Hay ítems del usuario de la sesión por subir? Los de otro usuario no cuentan: con este token no se suben. */
async function hayPendientes(): Promise<boolean> {
  const usuario = await usuarioActual();
  if (!usuario) return false;
  const n = await db.eventos_pendientes.where("usuario_id").equals(usuario).filter((f) => f.estado === "pendiente" || f.estado === "enviando").count();
  return n > 0;
}

/**
 * Disparadores de la skill pwa-offline (sin Background Sync, que iPhone no tiene): al abrir, con `online`, al volver a
 * primer plano y cada 2 min mientras haya pendientes. Devuelve la función que quita los oyentes.
 */
export function iniciarDisparadores(ejecutarCiclo: () => Promise<unknown> = cicloCompleto): () => void {
  const intentar = () => {
    marcarIntento();
    void ejecutarCiclo().catch(() => {});
  };
  const alVolver = () => { if (document.visibilityState === "visible") intentar(); };
  const periodico = async () => { if (await hayPendientes().catch(() => false)) intentar(); };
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
