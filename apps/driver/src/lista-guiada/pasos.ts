// Pasos de la prueba humana de 3.2 (D-19). Solo dev: cada paso se guarda en el teléfono (`pasos_prueba`) con su hora;
// no viaja como evento (el módulo prueba_campo de 0.3 se retira, D-21). Nunca se guarda el texto de un código leído.
import { db } from "../db";
import { conReintento, leerEventosLocales } from "../cola/almacen";

export const PASOS_3_2 = ["modo_avion", "cinco_recepciones", "cierre_forzado", "reapertura", "reconexion", "todo_subido", "reenvio", "persist"] as const;
export type Paso = (typeof PASOS_3_2)[number];

export interface PasoHecho {
  hecho_en: string;
  datos: Record<string, unknown>;
}

/** Guarda el paso con la hora del teléfono (UTC); marcarlo de nuevo deja la última hora. */
export async function marcarPaso(paso: Paso, datos: Record<string, unknown> = {}): Promise<void> {
  const hecho_en = new Date().toISOString();
  await conReintento(() => db.pasos_prueba.add({ id: crypto.randomUUID(), paso, hecho_en, datos }));
}

/** Último registro de cada paso de 3.2; los pasos de la prueba de 0.3 que queden en el teléfono se ignoran. */
export async function pasosHechos(): Promise<Partial<Record<Paso, PasoHecho>>> {
  const filas = await conReintento(() => db.pasos_prueba.where("paso").anyOf([...PASOS_3_2]).toArray());
  const hechos: Partial<Record<Paso, PasoHecho>> = {};
  for (const f of filas.sort((a, b) => a.hecho_en.localeCompare(b.hecho_en))) {
    hechos[f.paso as Paso] = { hecho_en: f.hecho_en, datos: (f.datos ?? {}) as Record<string, unknown> };
  }
  return hechos;
}

/** Recepciones registradas en este teléfono (pendientes + enviadas). Las entregas son de 3.3 y no cuentan. */
export async function contarRecepciones(): Promise<number> {
  return (await leerEventosLocales()).filter((e) => e.tipo === "CUSTODIA_REPARTIDOR").length;
}
