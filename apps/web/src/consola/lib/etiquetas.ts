// Solo presentación (regla 5): traducen códigos que ya vienen de la API. Un código sin texto se muestra tal cual.
const TEXTO_MARCA: Record<string, string> = {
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
  return TEXTO_MARCA[marca] ?? marca;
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
