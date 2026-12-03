// Ruta del día: se descarga de la API de prueba y se guarda en Dexie; se muestra siempre desde Dexie (D-05, D-11).
import type { paths } from "@lucg/api-client";
import { db, type BultoLocal, type RutaLocal } from "../db";
import { api } from "../lib";

export type RutaOut = paths["/api/v1/prueba-campo/ruta"]["get"]["responses"]["200"]["content"]["application/json"];
export type ParadaOut = RutaOut["paradas"][number];

/** Estado inicial de un bulto en el teléfono; el plan de recepción lo cambia a "recibido". */
export const ESTADO_LOCAL_INICIAL = "por_recibir";

export async function descargarRuta(): Promise<RutaLocal> {
  const { data, error } = await api.GET("/api/v1/prueba-campo/ruta");
  if (error || !data) throw new Error("RUTA_NO_DESCARGADA");
  const descargada_en = new Date().toISOString();
  const fila: RutaLocal = { id: data.id, version: data.version, fecha: data.fecha, datos: data, descargada_en };
  await db.transaction("rw", db.ruta, db.bultos, async () => {
    const previos = new Map((await db.bultos.toArray()).map((b) => [b.bulto_ref, b.estado_local]));
    const bultos: BultoLocal[] = data.paradas.flatMap((p) =>
      p.bultos.map((b) => ({ bulto_ref: b.bulto_ref, envio_ref: p.envio_ref, estado_local: previos.get(b.bulto_ref) ?? ESTADO_LOCAL_INICIAL })),
    );
    await db.ruta.clear();
    await db.ruta.put(fila);
    await db.bultos.bulkPut(bultos);
  });
  return fila;
}

/** Última ruta guardada en el teléfono, o undefined si nunca se descargó. */
export async function leerRutaLocal(): Promise<RutaLocal | undefined> {
  const filas = await db.ruta.toArray();
  return filas.sort((a, b) => (a.descargada_en ?? "").localeCompare(b.descargada_en ?? "")).at(-1);
}
