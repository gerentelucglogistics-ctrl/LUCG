// Cierre de ruta (D-07): el resumen sale de los eventos locales (sin calcular estados, regla 5) y el cierre
// es un evento CIERRE_RUTA con envio_ref fijo "RUTA" (convención del plan 06).
import { db } from "../db";
import { conReintento, guardarEvento } from "./almacen";
import { sincronizar } from "./sync";

export interface ResumenCierre {
  entregadas: number;
  parciales: number;
  conNovedad: number;
  /** Bultos de la ruta que no figuran en ninguna entrega registrada en este teléfono. */
  porDevolver: string[];
}

interface EventoLeido { tipo: string; envio_ref: string; payload?: unknown }

export async function leerResumenCierre(): Promise<ResumenCierre> {
  const [pendientes, enviados, bultos] = await Promise.all([
    conReintento(() => db.eventos_pendientes.toArray()),
    conReintento(() => db.eventos_enviados.toArray()),
    conReintento(() => db.bultos.toArray()),
  ]);
  const eventos = [...pendientes, ...(enviados as unknown as EventoLeido[])] as EventoLeido[];
  const envios = (tipo: string) => new Set(eventos.filter((e) => e.tipo === tipo).map((e) => e.envio_ref)).size;
  const entregados = new Set<string>();
  for (const e of eventos) {
    if (e.tipo !== "ENTREGA" && e.tipo !== "ENTREGA_PARCIAL") continue;
    const lista = (e.payload as { bultos_entregados?: string[] } | undefined)?.bultos_entregados ?? [];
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
  await guardarEvento({
    id: crypto.randomUUID(),
    tipo: "CIERRE_RUTA",
    envio_ref: "RUTA",
    hora_dispositivo: new Date().toISOString(),
    payload: { devueltos: d.devueltos, faltantes: d.faltantes },
  });
  if (navigator.onLine) void sincronizar().catch(() => {});
}
