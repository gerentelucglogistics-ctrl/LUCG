import Dexie, { type EntityTable } from "dexie";

// Cola local (skill pwa-offline). Nada se borra hasta que el servidor confirme aceptado o duplicado.
export interface EventoPendiente {
  id: string; // uuid generado en el teléfono
  tipo: string;
  envio_ref: string;
  bulto_ref?: string;
  hora_dispositivo: string;
  payload: Record<string, unknown>;
  estado: "pendiente" | "enviando" | "aceptado" | "rechazado";
  intentos: number;
  motivo?: string;
  lote_id?: string;
}
// Las fotos se guardan como ArrayBuffer (no Blob): WebKit pierde Blobs de IndexedDB (D-12).
export interface FotoPendiente {
  id: string;
  evento_id: string;
  clase: "foto" | "firma";
  datos: ArrayBuffer;
  tipo: "image/jpeg";
  bytes: number;
  estado: "pendiente" | "subida";
}
export interface RutaLocal { id: string; version: number; fecha: string; datos: unknown; descargada_en?: string }
export interface BultoLocal { bulto_ref: string; envio_ref: string; estado_local: string; [campo: string]: unknown }
export interface Borrador { id: string; actualizado_en: string; datos: unknown }
export interface PasoPrueba { id: string; paso: string; hecho_en: string; datos: unknown }
/** Copia de un evento aceptado o duplicado (máx. 50), para el reenvío de la prueba. */
export type EventoEnviado = Omit<EventoPendiente, "estado"> & { estado: "aceptado" | "duplicado"; enviado_en: string };

export const db = new Dexie("lucg-driver") as Dexie & {
  ruta: EntityTable<RutaLocal, "id">;
  bultos: EntityTable<BultoLocal, "bulto_ref">;
  eventos_pendientes: EntityTable<EventoPendiente, "id">;
  fotos_pendientes: EntityTable<FotoPendiente, "id">;
  borradores: EntityTable<Borrador, "id">;
  pasos_prueba: EntityTable<PasoPrueba, "id">;
  eventos_enviados: EntityTable<EventoEnviado, "id">;
};
db.version(1).stores({ ruta: "id, version", eventos_pendientes: "id, estado, hora_dispositivo", fotos_pendientes: "id, evento_id, estado" });
db.version(2)
  .stores({
    ruta: "id, version",
    bultos: "bulto_ref, envio_ref, estado_local",
    eventos_pendientes: "id, estado, hora_dispositivo, lote_id",
    fotos_pendientes: "id, evento_id, estado",
    borradores: "id",
    pasos_prueba: "id, paso",
    eventos_enviados: "id, enviado_en",
  })
  .upgrade(() => {
    // v1 no tenía datos reales: sin migración de contenido.
  });
