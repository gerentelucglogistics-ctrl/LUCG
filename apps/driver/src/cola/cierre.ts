// Cierre de ruta (D-07): el resumen sale de los eventos locales (sin calcular estados, regla 5) y el cierre
// es un evento CIERRE_RUTA con envio_ref fijo "RUTA" (convención del plan 06).
import { db } from "../db";
import { conReintento, guardarEvento, leerEventosLocales } from "./almacen";
import { disparar, nuevoEvento } from "./eventos";

export interface ResumenCierre {
  entregadas: number;
  parciales: number;
  conNovedad: number;
  /** Bultos de la ruta que no figuran en ninguna entrega registrada en este teléfono. */
  porDevolver: string[];
}

export async function leerResumenCierre(): Promise<ResumenCierre> {
  const [eventos, bultos] = await Promise.all([leerEventosLocales(), conReintento(() => db.bultos.toArray())]);
  const envios = (tipo: string) => new Set(eventos.filter((e) => e.tipo === tipo).map((e) => e.envio_ref)).size;
  const entregados = new Set<string>();
  for (const e of eventos) {
    if (e.tipo !== "ENTREGA" && e.tipo !== "ENTREGA_PARCIAL") continue;
    const lista = (e.payload as { bultos_entregados?: string[] }).bultos_entregados ?? [];
    lista.forEach((b) => entregados.add(b));
  }
  return {
    entregadas: envios("ENTREGA"),
    parciales: envios("ENTREGA_PARCIAL"),
    conNovedad: envios("NOVEDAD"),
    porDevolver: bultos.map((b) => b.bulto_ref).filter((b) => !entregados.has(b)).sort(),
  };
}

export async function registrarCierreRuta(d: { devueltos: string[]; faltantes: string[] }): Promise<void> {
  await guardarEvento(nuevoEvento("CIERRE_RUTA", "RUTA", { devueltos: d.devueltos, faltantes: d.faltantes }));
  disparar();
}
