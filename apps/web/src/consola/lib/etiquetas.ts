// Solo presentación (regla 5): traducen códigos que ya vienen de la API. Un código sin texto se muestra tal cual.
/** Los 8 controles de calidad IMILE (códigos estables, regla 8; skill imile-conector). */
export const TEXTO_CONTROL: Record<string, string> = {
  WEB_SIN_APP: "Entrega desde la web, sin la app",
  SIN_COORDENADAS: "Sin coordenadas",
  MISMO_PUNTO: "Mismo punto de entrega",
  RAFAGA: "Entregas en ráfaga",
  RECEPTOR_OTROS_SIN_NOMBRE: "Receptor sin nombre",
  FUERA_HORARIO: "Fuera de horario",
  OFFLINE_TARDIO: "Registro tardío",
  MUNICIPIO_DISTINTO: "Municipio distinto",
};

/** Las marcas transversales («Entrega urgente», «PQR») ya vienen como texto; las de control, como código. */
export function textoMarca(marca: string): string {
  return TEXTO_CONTROL[marca] ?? marca;
}

// Nombres de los tipos de evento (docs/dominio/transiciones.md); los términos son los del glosario.
const TEXTO_EVENTO: Record<string, string> = {
  ENVIO_CREADO: "Envío creado",
  RELACION_IMPORTADA: "Relación de llegada importada",
  RECEPCION_ESCANEO: "Recibido en bodega",
  RECEPCION_CERRADA: "Recepción cerrada",
  DIFERENCIA_RECEPCION: "Diferencia en la recepción",
  CLASIFICADO: "En clasificación",
  BLOQUEADO: "Bloqueado en bodega",
  DESBLOQUEADO: "Desbloqueado",
  ASIGNADO: "Asignado",
  DESASIGNADO: "Desasignado",
  CUSTODIA_REPARTIDOR: "En custodia del repartidor",
  RUTA_INICIADA: "Ruta iniciada",
  INTENTO_EXITOSO: "Intento exitoso",
  INTENTO_PARCIAL: "Intento parcial",
  INTENTO_FALLIDO: "Intento fallido",
  NOVEDAD_DECISION: "Decisión sobre la novedad",
  REPROGRAMADO: "Reprogramado",
  TRANSFERENCIA: "Transferencia de custodia",
  RETORNO_BODEGA: "Devuelto a bodega",
  FALTANTE: "Faltante",
  LOTE_DEVOLUCION: "Lote de devolución",
  DEVUELTO: "Devuelto al remitente",
  ENTREGA_TRANSPORTADOR_TERCERO: "Entregado a transportador tercero",
  SINIESTRO: "Siniestro",
  ANULADO: "Anulado",
  RECAUDO_COBRADO: "Recaudo cobrado",
  RECAUDO_LEGALIZADO: "Recaudo legalizado",
  RECAUDO_GIRADO: "Recaudo girado",
  CARGO_GENERADO: "Cargo generado",
  IMILE_LLEGADA: "Llegada importada de IMILE",
  IMILE_ENTREGA: "Entrega importada de IMILE",
  CORRECCION: "Corrección",
};

export function textoEvento(tipo: string): string {
  return TEXTO_EVENTO[tipo] ?? tipo;
}

// Motivos de fila del reporte de importación: la API manda texto sin valores de celdas; solo se traducen los códigos.
export const TEXTO_MOTIVO_FILA: Record<string, string> = {
  ERROR_INESPERADO: "Error inesperado al procesar la fila",
};

export function textoMotivoFila(motivo: string | null): string {
  if (motivo === null) return "—";
  return TEXTO_MOTIVO_FILA[motivo] ?? motivo;
}

export const TEXTO_RESULTADO_FILA: Record<string, string> = {
  creada: "Creada",
  aplicada: "Aplicada",
  repetida: "Repetida",
  conflicto: "Conflicto",
  error: "Con error",
};

export const TEXTO_TIPO_ARCHIVO: Record<string, string> = {
  LLEGADA: "Archivo de llegada",
  ENTREGAS: "Archivo de entregas",
};

export const TEXTO_ESTADO_IMPORTACION: Record<string, string> = {
  PENDIENTE: "En cola",
  PROCESANDO: "Procesando",
  COMPLETADA: "Completada",
  COMPLETADA_CON_ERRORES: "Completada con errores",
  FALLIDA: "Fallida",
};

export function textoTipoArchivo(tipo: string): string {
  return TEXTO_TIPO_ARCHIVO[tipo] ?? tipo;
}
export function textoEstadoImportacion(estado: string): string {
  return TEXTO_ESTADO_IMPORTACION[estado] ?? estado;
}

export function textoControl(control: string): string {
  return TEXTO_CONTROL[control] ?? control;
}

/** Mismo mínimo que el motivo de `DialogoConfirmacion` (la API acepta 1..500; la consola pide más para dejar rastro). */
export const MIN_MOTIVO = 10;

/** Tipos de documento de repartidores (docs/legal/pago-repartidores.md); el código es estable. */
export const TEXTO_TIPO_DOCUMENTO: Record<string, string> = {
  CC: "Cédula de ciudadanía",
  CE: "Cédula de extranjería",
  PPT: "Permiso por protección temporal",
  PEP: "Permiso especial de permanencia",
  PA: "Pasaporte",
  NIT: "NIT",
};

export function textoTipoDocumento(tipo: string): string {
  return TEXTO_TIPO_DOCUMENTO[tipo] ?? tipo;
}

export const TEXTO_ESTADO_EQUIVALENCIA: Record<string, string> = {
  PENDIENTE: "Pendientes",
  CONFIRMADA: "Confirmadas",
  NO_LIQUIDABLE: "No liquidables",
};
