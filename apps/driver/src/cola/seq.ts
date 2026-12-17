// Orden de la cola (D-18): el servidor procesa los ítems por `seq`, así que un ítem nuevo nunca puede quedar detrás de
// uno ya encolado (una ENTREGA antes de su RUTA_INICIADA o de su CUSTODIA_REPARTIDOR sería un rechazo en cascada).
import { db } from "../db";

/**
 * Siguiente `seq`: max(meta.seq, último seq de la cola de cualquier usuario) + 1, y lo deja en `meta.seq`. Se llama
 * **dentro** de la transacción que guarda el ítem y que incluye `db.meta` y `db.eventos_pendientes` (Dexie lanza si
 * no están en su ámbito): si el ítem no se guarda, el contador tampoco avanza.
 */
export async function siguienteSeq(): Promise<number> {
  const meta = (await db.meta.get("seq"))?.valor;
  const ultimo = (await db.eventos_pendientes.orderBy("seq").last())?.seq ?? 0;
  const seq = Math.max(typeof meta === "number" ? meta : 0, ultimo) + 1;
  await db.meta.put({ clave: "seq", valor: seq });
  return seq;
}
