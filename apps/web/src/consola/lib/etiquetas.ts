import type { components } from "@lucg/api-client";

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

/** Control de calidad o marca de un envío: las marcas transversales («Entrega urgente», «PQR») ya vienen como texto. */
export function textoControl(control: string): string {
  return TEXTO_CONTROL[control] ?? control;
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
const TEXTO_MOTIVO_FILA: Record<string, string> = {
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

type CodigoVerificacion = components["schemas"]["ItemVerificacionOut"]["codigo"];

/** Texto de cada ítem de la verificación previa del cierre (ocho códigos estables, plan 05): `[cumplido, pendiente]`. */
const TEXTO_VERIFICACION: Record<CodigoVerificacion, { cumplido: string; pendiente: (conteo: number) => string }> = {
  IMPORTACIONES_EN_CURSO: {
    cumplido: "No hay importaciones en curso.",
    pendiente: (n) => (n === 1 ? "Hay 1 importación en curso o atascada." : `Hay ${n} importaciones en curso o atascadas.`),
  },
  DAS_PENDIENTES: {
    cumplido: "Todos los DA tienen equivalencia resuelta.",
    pendiente: (n) => (n === 1 ? "1 DA sin equivalencia resuelta." : `${n} DA sin equivalencia resuelta.`),
  },
  MES_NO_TERMINADO: {
    cumplido: "El mes ya terminó.",
    pendiente: () => "El mes aún no termina. El reporte es un borrador.",
  },
  PERIODO_ANTERIOR_ABIERTO: {
    cumplido: "No hay periodos anteriores abiertos.",
    pendiente: () => "Hay un periodo anterior abierto. Ciérralo primero.",
  },
  ENTREGAS_SIN_TARIFA: {
    cumplido: "Todas las entregas liquidables tienen tarifa.",
    pendiente: (n) => (n === 1 ? "1 entrega sin tarifa." : `${n} entregas sin tarifa.`),
  },
  REPARTIDORES_SIN_DOCUMENTO: {
    cumplido: "Todos los repartidores tienen documento.",
    pendiente: (n) => (n === 1 ? "1 repartidor sin documento." : `${n} repartidores sin documento.`),
  },
  MULTA_POR_CONFIRMAR: {
    cumplido: "La multa por retraso está confirmada.",
    pendiente: () => "La multa por retraso está por confirmar: gerencia.",
  },
  ENTREGAS_SIN_DA: {
    cumplido: "Todas las entregas tienen DA.",
    pendiente: (n) => (n === 1 ? "1 entrega sin DA." : `${n} entregas sin DA.`),
  },
};

/** Un código desconocido se muestra tal cual. */
export function textoVerificacion(codigo: string, cumplido: boolean, conteo: number): string {
  const t = TEXTO_VERIFICACION[codigo as CodigoVerificacion];
  if (!t) return codigo;
  return cumplido ? t.cumplido : t.pendiente(conteo);
}

const TEXTO_CLASE_REPARTIDOR: Record<string, string> = {
  LIQUIDABLE: "Liquidable",
  NO_LIQUIDABLE: "No liquidable",
  PENDIENTE: "Pendiente",
};

export function textoClaseRepartidor(clase: string): string {
  return TEXTO_CLASE_REPARTIDOR[clase] ?? clase;
}

const TEXTO_CONCEPTO_CARGO: Record<string, string> = {
  PAGO_ENTREGA: "Pago por entrega",
};

export function textoConceptoCargo(concepto: string): string {
  return TEXTO_CONCEPTO_CARGO[concepto] ?? concepto;
}

// Administración de 2.1: cuentas, contratos, usuarios y documentos. Los códigos vienen de la API; un código sin texto se muestra tal cual.
const TEXTO_TIPO_CUENTA: Record<string, string> = {
  ALIADO: "Aliado",
  DIRECTO: "Directo",
  OCASIONAL: "Ocasional",
  TIENDA: "Tienda",
};

export function textoTipoCuenta(tipo: string): string {
  return TEXTO_TIPO_CUENTA[tipo] ?? tipo;
}

const TEXTO_ESTADO_CUENTA: Record<string, string> = { ACTIVA: "Activa", INACTIVA: "Inactiva" };

export function textoEstadoCuenta(estado: string): string {
  return TEXTO_ESTADO_CUENTA[estado] ?? estado;
}

/** Siete roles del catálogo `roles` (docs/dominio/catalogos.md). */
const TEXTO_ROL: Record<string, string> = {
  superadministrador: "Superadministrador",
  coordinador: "Coordinador",
  bodega: "Bodega",
  repartidor: "Repartidor",
  administrador: "Administrador de cuenta",
  operador: "Operador",
  consulta: "Consulta",
};

export function textoRol(rol: string): string {
  return TEXTO_ROL[rol] ?? rol;
}

const TEXTO_VINCULACION: Record<string, string> = { POR_ENTREGA: "Por entrega", NOMINA: "Nómina", MIXTO: "Mixto" };

export function textoVinculacion(vinculacion: string): string {
  return TEXTO_VINCULACION[vinculacion] ?? vinculacion;
}

const TEXTO_ESTADO_CONTRATO: Record<string, string> = { VIGENTE: "Vigente", PROGRAMADO: "Programado", CERRADO: "Cerrado" };

export function textoEstadoContrato(estado: string): string {
  return TEXTO_ESTADO_CONTRATO[estado] ?? estado;
}

const TEXTO_MODALIDAD: Record<string, string> = { SUBCONTRATISTA: "Subcontratista", SERVICIO_PROPIO: "Servicio propio" };

export function textoModalidad(modalidad: string): string {
  return TEXTO_MODALIDAD[modalidad] ?? modalidad;
}

/** Documentos que se llevan por repartidor (catálogo `tipos_documento_repartidor`); no es el documento de identidad. */
const TEXTO_DOCUMENTO_REPARTIDOR: Record<string, string> = {
  LICENCIA: "Licencia de conducción",
  CONTRATO: "Contrato",
  PILA: "Planilla PILA",
  ARL: "Afiliación a ARL",
};

export function textoDocumentoRepartidor(tipo: string): string {
  return TEXTO_DOCUMENTO_REPARTIDOR[tipo] ?? tipo;
}

const TEXTO_ESTADO_DOCUMENTO: Record<string, string> = {
  VIGENTE: "Vigente",
  POR_VENCER: "Por vencer",
  VENCIDO: "Vencido",
  SIN_FECHA: "Sin fecha de vencimiento",
  SIN_DOCUMENTOS: "Sin documentos",
};

export function textoEstadoDocumento(estado: string): string {
  return TEXTO_ESTADO_DOCUMENTO[estado] ?? estado;
}
