import { db, type EventoEnviado, type EventoPendiente, type FotoPendiente } from "../db";

const PERDIDA = "Connection to Indexed Database server lost";

function esCierre(e: unknown): boolean {
  if (!(e instanceof Error)) return false;
  return e.name === "DatabaseClosedError" || e.message.includes(PERDIDA);
}

/** Reabre la base y reintenta una vez ante el cierre de IndexedDB (iOS la cierra en segundo plano). */
export async function conReintento<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (e) {
    if (!esCierre(e)) throw e;
    if (!db.isOpen()) await db.open();
    return fn();
  }
}

type EventoNuevo = Omit<EventoPendiente, "estado" | "intentos">;

/** Fila de la cola para un evento recién registrado (para escribirla dentro de una transacción propia). */
export const filaPendiente = (e: EventoNuevo): EventoPendiente => ({ ...e, estado: "pendiente", intentos: 0 });

export async function guardarEvento(e: EventoNuevo): Promise<void> {
  await conReintento(() => db.eventos_pendientes.add(filaPendiente(e)));
}

/**
 * Escribe la foto o firma una sola vez (`add`, nunca `put`) y la relee para comprobar el tamaño (Pitfall 7: WebKit
 * puede perder lo escrito). Corre dentro de la transacción de su ítem ENTREGA: si la relectura falla, lanza
 * FOTO_NO_GUARDADA y la transacción completa se revierte.
 */
export async function escribirFoto(fila: FotoPendiente): Promise<void> {
  await db.fotos_pendientes.add(fila);
  const leida = await db.fotos_pendientes.get(fila.id);
  if (!leida || leida.datos.byteLength !== fila.bytes) throw new Error("FOTO_NO_GUARDADA");
}

/** Eventos registrados en este teléfono: los de la cola más las copias de los ya enviados. */
export async function leerEventosLocales(): Promise<(EventoPendiente | EventoEnviado)[]> {
  const [pendientes, enviados] = await Promise.all([
    conReintento(() => db.eventos_pendientes.toArray()),
    conReintento(() => db.eventos_enviados.toArray()),
  ]);
  return [...pendientes, ...enviados];
}
