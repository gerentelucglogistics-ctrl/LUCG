// Registro de eventos de campo en la cola local (D-05, D-07). El evento se guarda primero; la sincronización
// es un efecto posterior que nunca bloquea ni borra lo guardado. La app no calcula estados (regla 5).
// La entrega y la novedad del prototipo de 0.3 se retiraron en 3.2 (D-21); 3.3 las recupera del historial.
import { db } from "../db";
import { conReintento, filaPendiente } from "./almacen";
import { sincronizar } from "./sync";

export type LeidoPor = "escaner" | "manual";

export function nuevoEvento(tipo: string, envio_ref: string, payload: Record<string, unknown>, bulto_ref?: string) {
  return { id: crypto.randomUUID(), tipo, envio_ref, bulto_ref, hora_dispositivo: new Date().toISOString(), payload };
}

/** Dispara la sincronización si hay red; un fallo aquí no afecta lo ya guardado. */
export function disparar(): void {
  if (typeof navigator !== "undefined" && navigator.onLine) void sincronizar().catch(() => {});
}

export async function registrarRecepcion(d: { bulto_ref: string; envio_ref: string; leido_por: LeidoPor; ms: number | null }): Promise<string> {
  const e = nuevoEvento("RECEPCION", d.envio_ref, { leido_por: d.leido_por, ms: d.ms }, d.bulto_ref);
  // Una sola transacción: nunca queda el evento sin el bulto marcado, ni el bulto marcado sin evento.
  await conReintento(() =>
    db.transaction("rw", db.eventos_pendientes, db.bultos, async () => {
      await db.eventos_pendientes.add(filaPendiente(e));
      await db.bultos.update(d.bulto_ref, { estado_local: "recibido" });
    }),
  );
  disparar();
  return e.id;
}
