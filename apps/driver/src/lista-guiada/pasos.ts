// Pasos de las pruebas humanas en el teléfono. Solo dev: cada paso se guarda en el teléfono (`pasos_prueba`) con su hora;
// no viaja como evento (la prueba de campo de 0.3 se retiró, D-21). Nunca se guarda el texto de un código leído.
// - 3.2 (D-19): la prueba sin red de la recepción.
// - 3.5 (D-13, D-14): el guion de la compuerta H3, en el orden en que se sigue en cada teléfono.
import { db } from "../db";
import { conReintento, leerEventosLocales } from "../cola/almacen";

export const PASOS_3_2 = ["modo_avion", "cinco_recepciones", "cierre_forzado", "reapertura", "reconexion", "todo_subido", "reenvio", "persist"] as const;

export const PASOS_3_5 = [
  "iphone_sin_instalar_bloquea",
  "recepcion_sin_senal_cierre_forzado",
  "lista_3_2_completa",
  "como_llegar_llamar_whatsapp",
  "iniciar_ruta",
  "entrega_con_firma",
  "entrega_parcial",
  "novedad_con_foto",
  "reprogramacion_fecha_maxima",
  "segunda_visita",
  "entrega_con_recaudo",
  "todo_subido",
  "conflicto_lo_revisa",
  "camara_sin_galeria",
  "guia_antes_de_la_camara",
  "marca_de_agua_guia_hora",
  "gps_rural_sin_bloqueo",
  "firma_con_el_dedo",
] as const;

export type Paso3_2 = (typeof PASOS_3_2)[number];
export type Paso3_5 = (typeof PASOS_3_5)[number];
export type Paso = Paso3_2 | Paso3_5;

/** Cada lista guarda sus pasos con su propio prefijo: `todo_subido` está en las dos y no deben pisarse. */
const SECCIONES = {
  "3.2": { pasos: PASOS_3_2, prefijo: "" },
  "3.5": { pasos: PASOS_3_5, prefijo: "3.5:" },
} as const;
export type Seccion = keyof typeof SECCIONES;
type PasoDe<S extends Seccion> = (typeof SECCIONES)[S]["pasos"][number];

export interface PasoHecho {
  hecho_en: string;
  datos: Record<string, unknown>;
}

/** Guarda el paso de la sección con la hora del teléfono (UTC); marcarlo de nuevo deja la última hora. */
export async function marcarPaso<S extends Seccion = "3.2">(
  paso: PasoDe<S>,
  datos: Record<string, unknown> = {},
  seccion: S = "3.2" as S,
): Promise<void> {
  const hecho_en = new Date().toISOString();
  const clave = `${SECCIONES[seccion].prefijo}${paso}`;
  await conReintento(() => db.pasos_prueba.add({ id: crypto.randomUUID(), paso: clave, hecho_en, datos }));
}

/** Último registro de cada paso de la sección; los pasos de otras secciones o de la prueba de 0.3 se ignoran. */
export async function pasosHechos<S extends Seccion = "3.2">(seccion: S = "3.2" as S): Promise<Partial<Record<PasoDe<S>, PasoHecho>>> {
  const { pasos, prefijo } = SECCIONES[seccion];
  const filas = await conReintento(() =>
    db.pasos_prueba
      .where("paso")
      .anyOf(pasos.map((p) => `${prefijo}${p}`))
      .toArray(),
  );
  const hechos: Partial<Record<PasoDe<S>, PasoHecho>> = {};
  for (const f of filas.sort((a, b) => a.hecho_en.localeCompare(b.hecho_en))) {
    hechos[f.paso.slice(prefijo.length) as PasoDe<S>] = { hecho_en: f.hecho_en, datos: (f.datos ?? {}) as Record<string, unknown> };
  }
  return hechos;
}

/** Recepciones registradas en este teléfono (pendientes + enviadas). Las entregas son de 3.3 y no cuentan. */
export async function contarRecepciones(): Promise<number> {
  return (await leerEventosLocales()).filter((e) => e.tipo === "CUSTODIA_REPARTIDOR").length;
}
