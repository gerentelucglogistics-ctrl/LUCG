import type { EstadoRelacion, ResultadoFilaRelacion } from "./consultas";

// Textos de relaciones de llegada y recepción (2.3): solo presentación de los códigos estables de la API (reglas 5 y 8).
// La API decide estados y resultados; un código nuevo se muestra tal cual hasta tener texto.

export const TEXTO_ESTADO_RELACION: Record<EstadoRelacion, string> = {
  IMPORTANDO: "Procesando",
  ABIERTA: "Abierta",
  EN_RECEPCION: "En recepción",
  CERRADA: "Cerrada",
  FALLIDA: "Fallida",
};

export function textoEstadoRelacion(estado: string): string {
  return TEXTO_ESTADO_RELACION[estado as EstadoRelacion] ?? estado;
}

export const TEXTO_RESULTADO_FILA_RELACION: Record<ResultadoFilaRelacion, string> = {
  creada: "Creada",
  repetida: "Repetida",
  error: "Con error",
};

// Motivos por fila: la API manda códigos (nunca valores de celdas); aquí solo se traducen.
const TEXTO_MOTIVO: Record<string, string> = {
  REFERENCIA_OBLIGATORIA: "Falta la referencia del envío",
  REFERENCIA_INVALIDA: "La referencia no es válida o es muy larga",
  REFERENCIA_REPETIDA: "La referencia está repetida en el archivo",
  BULTOS_OBLIGATORIO: "Falta el número de bultos",
  BULTOS_INVALIDO: "El número de bultos no es un entero",
  BULTOS_FUERA_DE_RANGO: "El número de bultos está fuera del rango permitido",
  CODIGOS_NO_COINCIDEN: "La cantidad de códigos de bulto no coincide con los bultos",
  CODIGOS_REPETIDOS: "Hay códigos de bulto repetidos",
  CODIGO_BULTO_INVALIDO: "Un código de bulto es muy largo",
  CODIGO_EN_OTRA_FILA: "Un código de bulto se repite en otra fila del archivo o coincide con su referencia",
  CODIGO_DE_OTRO_ENVIO: "La referencia ya pertenece a otro envío de la cuenta",
  DESTINATARIO_OBLIGATORIO: "Falta el destinatario",
  DESTINATARIO_INVALIDO: "El destinatario es muy largo",
  DIRECCION_OBLIGATORIA: "Falta la dirección",
  DIRECCION_INVALIDA: "La dirección es muy larga",
  MUNICIPIO_OBLIGATORIO: "Falta el municipio",
  MUNICIPIO_INVALIDO: "El municipio no es válido",
  MUNICIPIO_DESCONOCIDO: "El municipio no está en la cobertura de LUCG",
  TELEFONO_INVALIDO: "El teléfono no es válido",
  VALOR_INVALIDO: "El valor declarado no es un número válido",
  RECAUDO_INVALIDO: "El recaudo no es un número válido",
  RECAUDO_NO_PERMITIDO: "La cuenta no tiene recaudo contratado",
  OBSERVACIONES_INVALIDAS: "Las observaciones son muy largas",
  ENVIO_YA_ANUNCIADO: "El envío ya fue anunciado en otra relación de la cuenta",
  ERROR_INESPERADO: "Error inesperado al procesar la fila",
};

export function textoMotivoFilaRelacion(motivo: string | null): string {
  if (motivo === null) return "—";
  return TEXTO_MOTIVO[motivo] ?? motivo;
}

// Recepción por escaneo (D-07..D-09). Causas de daño: códigos estables del catálogo de causas de novedad
// (app.causas_novedad). La consola no tiene ruta de ese catálogo; la API valida que la causa exista y esté activa.
export const CAUSAS_DANO = [
  { valor: "DANO", texto: "Bulto dañado" },
  { valor: "OTRO", texto: "Otra novedad (p. ej. rótulo ilegible)" },
];

// Orígenes de la novedad (B-05): el aliado y los terceros van como EXTERNO; la API valida el código.
export const ORIGENES_DANO = [
  { valor: "EXTERNO", texto: "Aliado o tercero" },
  { valor: "LUCG", texto: "LUCG" },
  { valor: "REMITENTE", texto: "Remitente" },
  { valor: "DESTINATARIO", texto: "Destinatario" },
  { valor: "OTRO", texto: "Otro" },
];
