import Dexie, { type EntityTable, type Table } from "dexie";
import type { components } from "@lucg/api-client";

type Esquemas = components["schemas"];

// Cola local (skill pwa-offline). Nada se borra hasta que el servidor confirme aceptado o duplicado.
// Ítem autocontenido (RESEARCH Patrón 7): con guía y código, «No se pudo subir» se muestra aunque la ruta ya no esté.
export interface EventoPendiente {
  id: string; // uuid generado en el teléfono
  usuario_id: string; // usuario de la sesión que lo registró: solo se sube con su token (D-02, D-04)
  tipo: string;
  fecha: string; // fecha de la ruta (D-09)
  seq: number; // orden de creación en el teléfono
  hora_dispositivo: string;
  payload: Record<string, unknown>;
  guia: string;
  codigo_mostrado: string;
  estado: "pendiente" | "enviando" | "aceptado" | "rechazado";
  intentos: number;
  motivo?: string;
  lote_id?: string;
  visto?: boolean; // rechazado ya visto por el repartidor
  conflicto?: boolean; // 3.5: el rechazo quedó en la bandeja del coordinador (D-10); sin el campo, false
}
// Las fotos se guardan como ArrayBuffer (no Blob): WebKit pierde Blobs de IndexedDB (D-12).
// Se escriben en la misma transacción que su ítem ENTREGA (D-08, D-20) y suben solo cuando el ítem fue aceptado.
export interface FotoPendiente {
  id: string; // uuid del teléfono: es el `id` de la evidencia declarada en el ítem ENTREGA (ADR-031 §8)
  usuario_id: string; // solo se sube con el token de quien la registró
  entrega_id: string; // id del ítem ENTREGA de la cola
  clase: "FOTO" | "FIRMA";
  sha256: string; // hex, el mismo que declara el ítem
  bytes: number;
  datos: ArrayBuffer;
  tipo: "image/jpeg";
  /**
   * `rechazada`: el servidor no la acepta por su contenido o su dueño (403, 413, 422) y reintentar no lo arregla
   * (WR-04). No se vuelve a subir ni cuenta como «por subir»; se muestra en «No se pudo subir» y se borra cuando el
   * repartidor toca «Entendido».
   */
  estado: "pendiente" | "subida" | "rechazada";
  motivo?: string; // código del rechazo (p. ej. EVIDENCIA_DISTINTA) o `HTTP <status>`
  guia?: string; // guía de la entrega, para mostrarla en «No se pudo subir»
}
/** Ruta descargada de un día (D-07): se muestra siempre desde aquí. */
export interface RutaGuardada {
  fecha: string;
  version: string;
  generada_en: string;
  descargada_en: string;
  hoja: Esquemas["HojaDescargadaOut"] | null;
  paradas: Esquemas["ParadaRutaOut"][];
  /** Causas activas con la evidencia que exigen (3.4, D-02). Falta en una ruta guardada por la app de 3.3. */
  causas?: Esquemas["CausaRutaOut"][];
}
/**
 * Estado del bulto en el teléfono; `*_pendiente` = registrado aquí y aún sin confirmar por el servidor (regla 5).
 * `novedad_pendiente` cubre la NOVEDAD y el REPROGRAMADO por subir (3.4, ADR-033 §3-4).
 */
export type EstadoLocal =
  | "por_recibir"
  | "recibido_pendiente"
  | "recibido"
  | "en_ruta_pendiente"
  | "en_ruta"
  | "novedad_pendiente"
  | "con_novedad"
  | "reprogramado"
  | "entregado_pendiente"
  | "entregado";
export interface BultoRuta {
  bulto_id: string;
  fecha: string;
  envio_id: string;
  guia: string;
  codigo_mostrado: string;
  posicion: string;
  estado: Esquemas["EstadoOperativo"]; // el del servidor al descargar
  estado_local: EstadoLocal;
}
const DEL_SERVIDOR: Partial<Record<BultoRuta["estado"], EstadoLocal>> = {
  EN_PODER_REPARTIDOR: "recibido",
  EN_RUTA: "en_ruta",
  CON_NOVEDAD: "con_novedad",
  REPROGRAMADO: "reprogramado",
  ENTREGADO: "entregado",
};
/** Estado local que da el estado del servidor cuando no hay nada del bulto por subir (la API decidió, regla 5). */
export const estadoLocalDelServidor = (estado: BultoRuta["estado"]): EstadoLocal => DEL_SERVIDOR[estado] ?? "por_recibir";
/**
 * Bultos que nombra un ítem: `payload.bulto_id` (CUSTODIA_REPARTIDOR, RUTA_INICIADA) o `payload.bultos` (ENTREGA,
 * NOVEDAD, REPROGRAMADO).
 * Vive aquí y no en cola/ruta.ts para que cola/sync.ts lo use sin cargar lib.ts (Supabase) al importarse.
 */
export function bultosDelItem(e: Pick<EventoPendiente, "payload">): string[] {
  const { bulto_id, bultos } = e.payload;
  if (typeof bulto_id === "string") return [bulto_id];
  return Array.isArray(bultos) ? bultos.filter((b): b is string => typeof b === "string") : [];
}
/** Lo que respondería el servidor a un código leído (D-12, D-16). */
export interface Lectura {
  fecha: string;
  codigo: string;
  resultado: Esquemas["LecturaRutaOut"]["resultado"];
  bulto_id?: string | null;
}
/** Cambios de la ruta de un día que el repartidor aún no ha visto (D-08), acumulados entre descargas. */
export interface CambiosPendientes {
  usuario_id: string;
  fecha: string;
  quitados: number;
  nuevos: number;
}
/** usuario_id, dispositivo_id, seq, ultima_descarga, persistente, telefono, motivo_revocacion, autorizacion, cambios_ruta, hora_servidor. */
export interface Meta {
  clave: string;
  valor: string | number | boolean | Esquemas["AutorizacionEstadoOut"] | CambiosPendientes;
}
/** Borrador de pantalla con dueño (CR-01): solo lo lee `usuario_id` y vence (cola/borrador.ts). Filas viejas sin dueño no se leen. */
export interface Borrador { id: string; usuario_id?: string; actualizado_en: string; datos: unknown }
export interface PasoPrueba { id: string; paso: string; hecho_en: string; datos: unknown }
/** Copia de un evento aceptado o duplicado (máx. 50), para el reenvío de la prueba. */
export type EventoEnviado = Omit<EventoPendiente, "estado"> & { estado: "aceptado" | "duplicado"; enviado_en: string };

export const db = new Dexie("lucg-driver") as Dexie & {
  rutas: EntityTable<RutaGuardada, "fecha">;
  bultos_ruta: EntityTable<BultoRuta, "bulto_id">;
  lecturas: Table<Lectura, [string, string]>;
  eventos_pendientes: EntityTable<EventoPendiente, "id">;
  fotos_pendientes: EntityTable<FotoPendiente, "id">;
  borradores: EntityTable<Borrador, "id">;
  pasos_prueba: EntityTable<PasoPrueba, "id">;
  eventos_enviados: EntityTable<EventoEnviado, "id">;
  meta: EntityTable<Meta, "clave">;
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
// Dexie no admite cambiar la clave primaria: `ruta` y `bultos` se borran (null) y se reemplazan por tablas nuevas.
db.version(3)
  .stores({
    ruta: null,
    bultos: null,
    rutas: "fecha",
    bultos_ruta: "bulto_id, fecha, envio_id, estado_local",
    lecturas: "[fecha+codigo], fecha",
    eventos_pendientes: "id, estado, hora_dispositivo, lote_id, seq, fecha, usuario_id",
    fotos_pendientes: "id, evento_id, estado",
    eventos_enviados: "id, enviado_en",
    borradores: "id",
    pasos_prueba: "id, paso",
    meta: "clave",
  })
  .upgrade(async (tx) => {
    // Lo único que puede haber en la cola v2 viene del prototipo de 0.3 (D-21): tipos que /sync/eventos rechazaría.
    // En prod la cola v2 está vacía («Mi hoja» de 3.1 es solo en línea). Borradores y pasos de prueba se conservan.
    await tx.table("eventos_pendientes").clear();
    await tx.table("fotos_pendientes").clear();
    await tx.table("eventos_enviados").clear();
  });
// Fotos verificables (ADR-031 §8): índices por usuario y por entrega para subirlas tras su ítem. Dexie hereda las
// tablas que no se nombran: la cola, borradores, rutas y meta pasan intactos.
db.version(4)
  .stores({ fotos_pendientes: "id, usuario_id, entrega_id, estado" })
  .upgrade(() => {
    // v3 vació fotos_pendientes; no hay contenido que migrar.
  });
