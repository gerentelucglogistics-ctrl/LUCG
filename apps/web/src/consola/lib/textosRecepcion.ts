import type { EstadoRelacion, ResultadoFilaRelacion } from "./consultas";
import { ErrorApi } from "./errores";
import { textoFallo } from "./textos";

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
  CODIGO_EN_OTRA_FILA: "Un código de bulto o la referencia se repite en otra fila del archivo",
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
  PESO_INVALIDO: "El peso no es un número válido, mayor que 0",
  RECAUDO_NO_PERMITIDO: "La cuenta no tiene recaudo contratado",
  OBSERVACIONES_INVALIDAS: "Las observaciones son muy largas",
  ENVIO_YA_ANUNCIADO: "El envío ya fue anunciado en otra relación de la cuenta",
  CODIGO_RESERVADO: "La referencia o un código de bulto tiene la forma de una guía LUCG",
  REMITENTE_OBLIGATORIO: "Falta el remitente",
  REMITENTE_INVALIDO: "El remitente es muy largo",
  TELEFONO_REMITENTE_INVALIDO: "El teléfono del remitente no es válido",
  ERROR_INESPERADO: "Error inesperado al procesar la fila",
};

export function textoMotivoFilaRelacion(motivo: string | null): string {
  if (motivo === null) return "—";
  return TEXTO_MOTIVO[motivo] ?? motivo;
}

// Rechazos de captura, sobrantes y etiquetas (2.4): la API decide (D-08, regla 5); aquí solo el texto del código.
// La captura rechaza un dato con el mismo código que una fila de la plantilla, por eso se busca también en TEXTO_MOTIVO.
const TEXTO_RECHAZO: Record<string, string> = {
  CUENTA_CON_CONECTOR: "La cuenta usa un conector: sus envíos y etiquetas llegan por el conector, no desde la consola.",
  SOBRANTE_YA_CAPTURADO: "Ese sobrante ya tiene un envío creado.",
  SOBRANTE_EN_ACTA: "El sobrante ya está en un acta: crea el envío con «Nuevo envío».",
  SOBRANTE_NO_ENCONTRADO: "No encontramos ese sobrante en la relación.",
  SIN_BULTOS_POR_ETIQUETAR: "No hay bultos por etiquetar: todos traen el código de la cuenta.",
  BULTO_CON_CODIGO_PROPIO: "Ese bulto trae el código de la cuenta: etiquétalo a pedido.",
  BULTO_NO_ENCONTRADO: "El bulto no pertenece a este envío.",
  ETIQUETA_CRC_NO_DISPONIBLE: "La etiqueta de servicio propio aún no está habilitada.",
  DEMASIADAS_ETIQUETAS: "Son demasiadas etiquetas para un solo PDF: imprime por envío.",
  CAPTURA_CON_PENDIENTES: "La relación de captura tiene envíos por recibir: recíbelos leyendo su etiqueta antes de cerrarla.",
  OPERADOR_RESPONSABLE_REQUERIDO: "Falta configurar el operador responsable de LUCG. Avisa a soporte.",
};

/** Texto de un rechazo de la API por su código estable (`title`); sin código conocido, el `detail` o el texto por defecto. */
export function textoRechazo(e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi) {
    const texto = TEXTO_RECHAZO[e.message] ?? TEXTO_MOTIVO[e.message];
    if (texto) return texto;
  }
  return textoFallo(e, porDefecto);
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
