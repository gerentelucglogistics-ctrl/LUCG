// Registro de eventos de campo en la cola local (D-05, D-07). El evento se guarda primero; la sincronización
// es un efecto posterior que nunca bloquea ni borra lo guardado. La app no calcula estados (regla 5).
import { db } from "../db";
import { conReintento, filaPendiente, guardarEvento, guardarFoto } from "./almacen";
import { sincronizar } from "./sync";

export type LeidoPor = "escaner" | "manual";
export interface Coordenadas { lat: number; lon: number; precision: number }

export function nuevoEvento(tipo: string, envio_ref: string, payload: Record<string, unknown>, bulto_ref?: string) {
  return { id: crypto.randomUUID(), tipo, envio_ref, bulto_ref, hora_dispositivo: new Date().toISOString(), payload };
}

/** Dispara la sincronización si hay red; un fallo aquí no afecta lo ya guardado. */
export function disparar(): void {
  if (typeof navigator !== "undefined" && navigator.onLine) void sincronizar().catch(() => {});
}

/** Guarda fotos y evento; si el evento falla, retira las fotos recién guardadas para no dejar huérfanas. */
async function guardarConFotos(
  evento: ReturnType<typeof nuevoEvento>,
  firma: ArrayBuffer | null,
  fotos: ArrayBuffer[],
  payload: (ids: { firma: string | null; fotos: string[] }) => Record<string, unknown>,
): Promise<string> {
  const guardadas: string[] = [];
  try {
    let firma_id: string | null = null;
    if (firma) {
      firma_id = await guardarFoto({ evento_id: evento.id, clase: "firma", datos: firma });
      guardadas.push(firma_id);
    }
    const foto_ids: string[] = [];
    for (const datos of fotos) {
      const id = await guardarFoto({ evento_id: evento.id, clase: "foto", datos });
      guardadas.push(id);
      foto_ids.push(id);
    }
    await guardarEvento({ ...evento, payload: { ...evento.payload, ...payload({ firma: firma_id, fotos: foto_ids }) } });
  } catch (e) {
    await conReintento(() => db.fotos_pendientes.bulkDelete(guardadas)).catch(() => {});
    throw e;
  }
  disparar();
  return evento.id;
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

export interface DatosEntrega {
  envio_ref: string;
  bultos_entregados: string[];
  bultos_total: number;
  tipo_receptor: string;
  nombre_receptor: string;
  firma: ArrayBuffer;
  fotos: ArrayBuffer[];
  coordenadas: Coordenadas | null;
  recaudo: { esperado: number; recibido: number } | null;
}

export async function registrarEntrega(d: DatosEntrega): Promise<string> {
  // Parcial por las casillas de la pantalla, no por una regla de estado.
  const tipo = d.bultos_entregados.length < d.bultos_total ? "ENTREGA_PARCIAL" : "ENTREGA";
  const e = nuevoEvento(tipo, d.envio_ref, {});
  return guardarConFotos(e, d.firma, d.fotos, (ids) => ({
    tipo_receptor: d.tipo_receptor,
    nombre_receptor: d.nombre_receptor,
    firma_foto_id: ids.firma,
    foto_ids: ids.fotos,
    coordenadas: d.coordenadas,
    recaudo: d.recaudo,
    bultos_entregados: d.bultos_entregados,
  }));
}

export async function registrarNovedad(d: { envio_ref: string; causa: string; observacion: string; fotos: ArrayBuffer[] }): Promise<string> {
  const e = nuevoEvento("NOVEDAD", d.envio_ref, {});
  return guardarConFotos(e, null, d.fotos, (ids) => ({ causa: d.causa, observacion: d.observacion, foto_ids: ids.fotos }));
}

/** Registro de escaneos de la prueba: solo leyó sí/no y ms; nunca el texto leído (D-17). */
export async function registrarLectura(d: { leyo: boolean; ms: number | null; enRuta: boolean }): Promise<void> {
  await conReintento(() =>
    db.pasos_prueba.add({ id: crypto.randomUUID(), paso: "lectura", hecho_en: new Date().toISOString(), datos: { leyo: d.leyo, ms: d.ms, enRuta: d.enRuta } }),
  );
}
