import { db } from "../db";
import type { api as ApiReal } from "../lib";
import { conReintento } from "./almacen";

// Subida de fotos (D-12, regla 6): solo tras aceptado o duplicado del evento. Las URL firmadas valen 2 h,
// por eso se piden aquí, al sincronizar, y nunca se guardan (T-00.3-35).
const TIMEOUT_PUT_MS = 30000;
const ESTADOS_DUPLICADO = new Set([400, 409]);

export interface DepsFotos {
  api: typeof ApiReal;
  subir: typeof fetch;
}

/** Devuelve cuántas fotos quedaron subidas y confirmadas. Un fallo deja la foto pendiente con sus datos. */
export async function subirFotos(deps: DepsFotos): Promise<number> {
  // Solo metadatos: el contenido de cada foto se lee justo antes de su PUT.
  const pendientes: { id: string; evento_id: string; bytes: number }[] = [];
  await conReintento(() => {
    pendientes.length = 0;
    return db.fotos_pendientes.where("estado").equals("pendiente").each((f) => {
      pendientes.push({ id: f.id, evento_id: f.evento_id, bytes: f.bytes });
    });
  });
  if (!pendientes.length) return 0;
  const enCola = new Set(await conReintento(() => db.eventos_pendientes.toCollection().primaryKeys()));
  const listas = pendientes.filter((f) => !enCola.has(f.evento_id)); // el evento ya salió de la cola
  if (!listas.length) return 0;

  let urls;
  try {
    urls = await deps.api.POST("/api/v1/prueba-campo/fotos/urls", {
      params: { header: { "Idempotency-Key": crypto.randomUUID() } },
      body: { fotos: listas.map((f) => ({ id: f.id, evento_id: f.evento_id, bytes: f.bytes })) },
    });
  } catch {
    return 0;
  }
  if (!urls.data) return 0;
  const porId = new Map(urls.data.fotos.map((u) => [u.id, u]));

  let subidas = 0;
  for (const f of listas) {
    const u = porId.get(f.id);
    if (!u || u.estado === "rechazada") continue;
    try {
      if (u.estado === "PENDIENTE") {
        if (!u.url) continue;
        const fila = await conReintento(() => db.fotos_pendientes.get(f.id));
        if (!fila) continue;
        const put = await deps.subir(u.url, {
          method: "PUT",
          headers: { "Content-Type": "image/jpeg" },
          body: fila.datos,
          signal: AbortSignal.timeout(TIMEOUT_PUT_MS),
        });
        // 400/409 es el `Duplicate` de Storage: un PUT anterior llegó y su confirmación no. Se confirma
        // igual; el servidor comprueba el objeto (info_objeto) y responde 409 si no está.
        if (!put.ok && !ESTADOS_DUPLICADO.has(put.status)) continue;
      }
      const conf = await deps.api.PATCH("/api/v1/prueba-campo/fotos/{foto_id}", {
        params: { path: { foto_id: f.id }, header: { "Idempotency-Key": crypto.randomUUID() } },
      });
      if (conf.data?.estado !== "SUBIDA") continue;
      // Se libera el contenido solo con la confirmación del servidor.
      await conReintento(() => db.fotos_pendientes.update(f.id, { estado: "subida", datos: new ArrayBuffer(0) }));
      subidas += 1;
    } catch {
      // sin red o timeout: la foto sigue pendiente con sus datos
    }
  }
  return subidas;
}
