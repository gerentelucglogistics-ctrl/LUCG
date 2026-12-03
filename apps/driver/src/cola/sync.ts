import { db, type EventoEnviado, type EventoPendiente } from "../db";
import type { paths } from "@lucg/api-client";
import type { api as ApiReal } from "../lib";
import { conReintento } from "./almacen";
import { obtenerDispositivoId } from "./dispositivo";
import { subirFotos } from "./subir-fotos";

// Sincronización de la cola (D-05, D-10, D-14). Nada se borra hasta aceptado o duplicado (regla 4).
const TAMANO_LOTE = 50;
const MAX_ENVIADOS = 50;
const TIMEOUT_MS = 15000;
const INTERVALO_MS = 120000;
const RUTA_EVENTOS = "/api/v1/prueba-campo/eventos" as const;
const CLAVE_ULTIMO_INTENTO = "lucg.ultimo_intento";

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
  fotosSubidas: number;
  sinRed: boolean;
}
export interface DepsSync {
  api: typeof ApiReal;
  subir: typeof fetch;
  refrescarSesion: () => Promise<void>;
  ahora?: () => Date;
}

const vacio = (): ResultadoSync => ({ enviados: 0, aceptados: 0, duplicados: 0, rechazados: 0, fotosSubidas: 0, sinRed: false });
const porHora = (a: { hora_dispositivo: string }, b: { hora_dispositivo: string }) => (a.hora_dispositivo < b.hora_dispositivo ? -1 : a.hora_dispositivo > b.hora_dispositivo ? 1 : 0);

// 401 se resuelve refrescando la sesión; 408 y 429 son transitorios. El resto de 4xx es permanente.
const TRANSITORIOS_4XX = new Set([401, 408, 429]);
const esRechazoPermanente = (status: number) => status >= 400 && status < 500 && !TRANSITORIOS_4XX.has(status);

/** Código estable del problem+json (`title`, p. ej. LOTE_FUERA_DE_ORDEN) o, si no lo hay, `HTTP <status>`. */
function motivoDeError(error: unknown, status: number): string {
  const titulo = (error as { title?: unknown } | undefined)?.title;
  return typeof titulo === "string" && titulo ? titulo : `HTTP ${status}`;
}

function aItem(e: EventoEnviable): ItemApi {
  return { id: e.id, tipo: e.tipo as ItemApi["tipo"], envio_ref: e.envio_ref, bulto_ref: e.bulto_ref ?? null, hora_dispositivo: e.hora_dispositivo, payload: e.payload };
}

/** Conserva solo los MAX_ENVIADOS más recientes por hora del dispositivo. */
async function recortarEnviados(): Promise<void> {
  if ((await db.eventos_enviados.count()) <= MAX_ENVIADOS) return;
  const todos = await db.eventos_enviados.toArray();
  const sobran = todos.sort((a, b) => porHora(b, a)).slice(MAX_ENVIADOS);
  await db.eventos_enviados.bulkDelete(sobran.map((e) => e.id));
}

export function crearSincronizador(deps: DepsSync) {
  const ahora = deps.ahora ?? (() => new Date());
  let enCurso: Promise<ResultadoSync> | null = null;

  async function postLote(lote_id: string, items: EventoEnviable[]) {
    return deps.api.POST(RUTA_EVENTOS, {
      params: { header: { "Idempotency-Key": lote_id } },
      body: { lote_id, dispositivo_id: obtenerDispositivoId(), items: items.map(aItem) },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  }

  async function volverAPendiente(ids: string[]): Promise<void> {
    // Se conserva lote_id: el reintento reusa la misma clave de idempotencia (T-00.3-33).
    await conReintento(() => db.eventos_pendientes.where("id").anyOf(ids).modify((f) => { f.estado = "pendiente"; f.intentos += 1; }));
  }

  async function enviarLote(chunk: EventoPendiente[], res: ResultadoSync): Promise<boolean> {
    const compartido = chunk[0].lote_id && chunk.every((e) => e.lote_id === chunk[0].lote_id) ? chunk[0].lote_id : undefined;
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
    if (respuesta.response.status === 401) {
      // Pitfall 12: se refresca la sesión sin tocar la cola; se reintenta en el siguiente disparo.
      await volverAPendiente(ids);
      try { await deps.refrescarSesion(); } catch { /* la cola espera */ }
      return false;
    }
    if (!respuesta.data) {
      const status = respuesta.response.status;
      if (esRechazoPermanente(status)) {
        // Un 4xx no cambia al reintentar: dejarlo pendiente bloquearía la cola para siempre. Queda
        // rechazado y visible en Cola como los rechazos por ítem; la cola sigue con el siguiente lote.
        const motivo = motivoDeError(respuesta.error, status);
        await conReintento(() => db.eventos_pendientes.where("id").anyOf(ids).modify((f) => { f.estado = "rechazado"; f.motivo = motivo; }));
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
        res.rechazados += 1;
        rechazados.push({ key: e.id, changes: { estado: "rechazado", motivo: r.motivo ?? "Rechazado por el servidor" } });
      } else {
        if (r.resultado === "aceptado") res.aceptados += 1; else res.duplicados += 1;
        hechos.push(e.id);
        enviados.push({ ...e, estado: r.resultado, enviado_en: ahora().toISOString() });
      }
    }
    await conReintento(async () => {
      await db.transaction("rw", db.eventos_pendientes, db.eventos_enviados, async () => {
        await db.eventos_pendientes.bulkUpdate(rechazados);
        await db.eventos_enviados.bulkPut(enviados);
        await db.eventos_pendientes.bulkDelete(hechos); // única forma de borrar de la cola
      });
    });
    if (sinRespuesta.length) await volverAPendiente(sinRespuesta);
    await recortarEnviados();
    return sinRespuesta.length === 0;
  }

  async function ejecutar(): Promise<ResultadoSync> {
    const res = vacio();
    const filas = await conReintento(() => db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando").toArray());
    filas.sort(porHora);
    for (let i = 0; i < filas.length; i += TAMANO_LOTE) {
      if (!(await enviarLote(filas.slice(i, i + TAMANO_LOTE), res))) break; // el orden cronológico no se salta
    }
    // Las fotos suben después de que su evento salió de la cola; un fallo aquí no afecta a los eventos.
    // Sin red no se intenta: los eventos ya lo comprobaron.
    if (res.sinRed) return res;
    try { res.fotosSubidas = await subirFotos({ api: deps.api, subir: deps.subir }); } catch { /* quedan pendientes */ }
    return res;
  }

  function sincronizar(): Promise<ResultadoSync> {
    if (!enCurso) enCurso = ejecutar().finally(() => { enCurso = null; });
    return enCurso;
  }

  async function reenviarUltimos(n: number): Promise<Record<Resultado, number>> {
    const cuenta: Record<Resultado, number> = { aceptado: 0, duplicado: 0, rechazado: 0 };
    const todos = await conReintento(() => db.eventos_enviados.toArray());
    const ultimos = todos.sort((a, b) => porHora(b, a)).slice(0, n).sort(porHora);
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
      subir: (...a) => fetch(...a),
      refrescarSesion: async () => { await supabase.auth.refreshSession(); },
    });
  }
  return ligado;
}
export const sincronizar = async () => (await instancia()).sincronizar();
export const reenviarUltimos = async (n: number) => (await instancia()).reenviarUltimos(n);

/** Disparadores de la skill pwa-offline: al cargar, visibilitychange (visible), online y cada 2 min con pendientes. */
export function iniciarDisparadores(): () => void {
  const intentar = () => {
    marcarIntento();
    void sincronizar().catch(() => {}); // single-flight dentro de crearSincronizador
  };
  const alVolver = () => { if (document.visibilityState === "visible") intentar(); };
  const periodico = async () => {
    const n = await db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando").count();
    if (n > 0) intentar();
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
