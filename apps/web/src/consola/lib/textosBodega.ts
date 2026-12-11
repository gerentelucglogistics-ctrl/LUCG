import type { EstadoConteo, EstadoOperativo, ResultadoClasificacion, ResultadoLecturaConteo } from "./consultas";
import { ErrorApi, textoError } from "./errores";

// Textos de clasificación, bloqueos e inventario (2.5): solo presentación de los códigos estables de la API (reglas 5
// y 8). La API decide resultados, zonas y alcance; un código nuevo cae al `detail` de la API o al texto por defecto.

const TEXTO_ERROR: Record<string, string> = {
  ZONA_INVALIDA: "La zona no es una zona activa del catálogo.",
  ZONA_DISTINTA: "El envío ya tiene otra zona: clasifica el bulto en la zona del envío o corrige la zona.",
  ZONA_REQUERIDA: "El envío aún no tiene zona: elige una zona para liberarlo.",
  DIFERENCIA_SIN_CONFIRMAR: "El bulto llegó con diferencia en la recepción: confirma la diferencia para clasificarlo.",
  MOTIVO_INVALIDO: "El motivo no es un motivo de bloqueo activo.",
  NADA_QUE_RETENER: "El envío no tiene bultos que se puedan retener o liberar en su estado actual.",
  NO_UBICADO_INVALIDO: "«No ubicado en conteo» solo aplica a un bulto que un conteo cerrado no encontró.",
  ZONA_NO_CORREGIBLE: "La zona de este envío no se puede corregir en su estado actual o ya es esa zona.",
  BULTO_NO_ENCONTRADO: "No encontramos ese bulto.",
  CONTEO_CERRADO: "El conteo ya no está abierto: no admite lecturas ni anulación.",
  CONTEO_YA_ABIERTO: "Ya hay un conteo abierto de esta bodega con los mismos filtros.",
  CONTEO_NO_ENCONTRADO: "No encontramos ese conteo.",
  CONTEO_NO_CERRADO: "El conteo aún no está cerrado: todavía no tiene reporte.",
  INTEGRIDAD_CONTEO: "El reporte del conteo no coincide con su huella. Avisa a soporte.",
  BODEGA_INVALIDA: "La bodega no existe o no está activa.",
  FILTRO_INVALIDO: "La cuenta o la zona del filtro no es válida.",
};

/**
 * Texto de un rechazo de bodega o inventario por su código estable (`title`); sin código conocido, la foto que no se
 * pudo preparar, el `detail` de la API o `porDefecto`.
 */
export function textoErrorBodega(e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi) {
    const texto = TEXTO_ERROR[e.message];
    if (texto) return texto;
  }
  return textoError(e, porDefecto);
}

/** Código estable del rechazo (`title`) si vino de la API; para ubicar el error junto a su campo. */
export function codigoError(e: unknown): string | undefined {
  return e instanceof ErrorApi ? e.message : undefined;
}

export const TEXTO_RESULTADO_CLASIFICACION: Record<ResultadoClasificacion, string> = {
  IDENTIFICADO: "Bulto identificado",
  AMBIGUO: "El código corresponde a varios bultos.",
  LEER_CODIGO_BULTO: "El envío tiene varios bultos: lee el código del bulto.",
  YA_CLASIFICADO: "El bulto ya está clasificado.",
  NO_ENCONTRADO: "No encontramos ningún bulto con ese código.",
  NO_CLASIFICABLE: "El bulto no se puede clasificar en su estado actual.",
};

/**
 * Nombre del estado operativo que la API manda como código en las lecturas de bodega (mismos nombres que
 * `NOMBRE_ESTADO` de la API; regla 8: el código es estable, el texto es presentación). Un código nuevo se muestra tal cual.
 */
const NOMBRE_ESTADO: Record<EstadoOperativo, string> = {
  GUIA_CREADA: "Guía creada",
  PENDIENTE_RECOGIDA: "Pendiente de recogida",
  EN_TRANSITO_A_LUCG: "En viaje troncal hacia LUCG",
  RECIBIDO_BODEGA: "Recibido en bodega",
  CON_DIFERENCIA_RECEPCION: "Recibido con diferencia",
  DISPONIBLE_ASIGNACION: "Disponible para asignación",
  BLOQUEADO_BODEGA: "Retenido en bodega",
  ASIGNADO: "Asignado al repartidor",
  EN_PODER_REPARTIDOR: "Recibido por repartidor",
  EN_RUTA: "En ruta de entrega",
  ENTREGADO: "Entregado",
  ENTREGADO_PARCIAL: "Entregado parcialmente",
  CON_NOVEDAD: "Novedad reportada",
  REPROGRAMADO: "Pendiente de reintento / Reprogramado",
  DEVUELTO_BODEGA: "Devuelto a bodega",
  FALTANTE: "Faltante",
  EN_DEVOLUCION: "En proceso de devolución al remitente",
  DEVUELTO_REMITENTE: "Devuelto al remitente",
  ENTREGADO_TRANSPORTADOR_TERCERO: "Entregado a otra transportadora",
  SINIESTRADO: "Siniestrado (perdido o dañado sin reparación)",
  ANULADO: "Anulado",
};

export function textoEstadoOperativo(estado: string): string {
  return NOMBRE_ESTADO[estado as EstadoOperativo] ?? estado;
}

export const TEXTO_RESULTADO_CONTEO: Record<ResultadoLecturaConteo, string> = {
  LEIDO: "Bulto contado",
  YA_LEIDO: "El bulto ya estaba contado en este conteo.",
  NO_IDENTIFICADO: "Código no identificado: queda en el reporte.",
  AMBIGUO: "El código corresponde a varios bultos: lee el código del bulto.",
  LEER_CODIGO_BULTO: "El envío tiene varios bultos: lee el código del bulto.",
};

export const TEXTO_ESTADO_CONTEO: Record<EstadoConteo, string> = {
  ABIERTO: "Abierto",
  CERRADO: "Cerrado",
  ANULADO: "Anulado",
};

/** Alcance de un conteo: «Toda la bodega», «Cuenta: …» o «Zona: …», con los nombres que da la API. */
export function textoAlcance(c: { cuenta?: string | null; zona?: string | null }): string {
  if (c.cuenta) return `Cuenta: ${c.cuenta}`;
  if (c.zona) return `Zona: ${c.zona}`;
  return "Toda la bodega";
}
