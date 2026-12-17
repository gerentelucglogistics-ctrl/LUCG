// Límites de forma de la entrega que refleja la pantalla. Fuente: apps/api/app/modules/entregas/esquemas.py
// (`ReceptorIn`, `PayloadEntrega`, `MAX_FOTOS`; si cambia allá, cambia acá). Solo reflejan el contrato para que la
// entrega no se rechace después sin señal: el servidor sigue siendo la autoridad y revalida todo (regla 5).

/** Fotos por entrega (`MAX_FOTOS`, D-11). */
export const MAX_FOTOS = 3;
/** `ReceptorIn.documento`: letras y números, 3 a 20, tras normalizar. */
export const DOCUMENTO_RE = /^[0-9A-Za-z]{3,20}$/;
/** `ReceptorIn.nombre`, sobre el texto recortado. */
export const NOMBRE_MIN = 2;
export const NOMBRE_MAX = 120;
/** `PayloadEntrega.observaciones`. */
export const OBSERVACIONES_MAX = 500;

/** `TipoDocumento` (D-10, D-23). El documento se digita; nunca se fotografía. */
export const TIPOS_DOCUMENTO = [
  { codigo: "CC", nombre: "Cédula de ciudadanía" },
  { codigo: "CE", nombre: "Cédula de extranjería" },
  { codigo: "PPT", nombre: "Permiso por protección temporal" },
  { codigo: "PEP", nombre: "Permiso especial de permanencia" },
  { codigo: "PA", nombre: "Pasaporte" },
  { codigo: "NIT", nombre: "NIT" },
] as const;
/** Tipos que solo llevan números: el teclado numérico ahorra toques. */
export const DOCUMENTO_NUMERICO = new Set(["CC", "NIT"]);

/** Quita puntos, espacios y guiones («1.234.567-8» → «12345678»); no cambia mayúsculas. */
export function normalizarDocumento(texto: string): string {
  return texto.replace(/[.\s-]/g, "");
}

export type CampoEntrega = "bultos" | "receptor" | "nombre" | "documento_tipo" | "documento" | "observaciones" | "fotos" | "firma" | "recaudo";

/** Orden de la pantalla: el foco va al primer campo con error. */
export const ORDEN_CAMPOS: readonly CampoEntrega[] = ["bultos", "receptor", "nombre", "documento_tipo", "documento", "fotos", "firma", "recaudo", "observaciones"];

export interface CamposEntrega {
  bultos: number;
  receptor: string;
  nombre: string;
  documento_tipo: string;
  documento: string;
  observaciones: string;
  fotos: number;
  /** `reglas_entrega.evidencias_requeridas` incluye "foto". */
  fotoRequerida: boolean;
  /** `reglas_entrega.firma_requerida` y el lienzo está vacío. */
  firmaFalta: boolean;
  /** La parada cobra (cobraRecaudo) y la casilla «Recibí $X» no está marcada. */
  recaudoFalta: boolean;
}

export interface ErrorEntrega {
  campo: CampoEntrega;
  mensaje: string;
}

/** Errores de la entrega en el orden de la pantalla; lista vacía si se puede guardar. */
export function validarEntrega(c: CamposEntrega): ErrorEntrega[] {
  const e: ErrorEntrega[] = [];
  if (c.bultos < 1) e.push({ campo: "bultos", mensaje: "Marca al menos un bulto." });
  if (!c.receptor) e.push({ campo: "receptor", mensaje: "Elige quién recibe." });
  const nombre = c.nombre.trim();
  if (!nombre) e.push({ campo: "nombre", mensaje: "Escribe el nombre de quien recibe." });
  else if (nombre.length < NOMBRE_MIN || nombre.length > NOMBRE_MAX)
    e.push({ campo: "nombre", mensaje: `El nombre debe tener entre ${NOMBRE_MIN} y ${NOMBRE_MAX} caracteres.` });
  if (!c.documento_tipo) e.push({ campo: "documento_tipo", mensaje: "Elige el tipo de documento." });
  const documento = normalizarDocumento(c.documento);
  if (!documento) e.push({ campo: "documento", mensaje: "Escribe el número de documento." });
  else if (!DOCUMENTO_RE.test(documento)) e.push({ campo: "documento", mensaje: "El documento lleva de 3 a 20 letras o números." });
  if (c.fotoRequerida && c.fotos < 1) e.push({ campo: "fotos", mensaje: "Falta la foto." });
  if (c.fotos > MAX_FOTOS) e.push({ campo: "fotos", mensaje: `Máximo ${MAX_FOTOS} fotos.` });
  if (c.firmaFalta) e.push({ campo: "firma", mensaje: "Falta la firma." });
  if (c.recaudoFalta) e.push({ campo: "recaudo", mensaje: "Confirma que recibiste el dinero." });
  if (c.observaciones.length > OBSERVACIONES_MAX)
    e.push({ campo: "observaciones", mensaje: `Las observaciones llevan máximo ${OBSERVACIONES_MAX} caracteres.` });
  return e;
}
