import type { components } from "@lucg/api-client";
import type { AccionPqr, CanalPqr, ClasePqr, EstadoPqr, FiltrosPqr, MotivoReclamo, MovimientoPqr, RelacionPqr } from "./consultas";
import { ErrorApi } from "./errores";
import { fechaCorta, pesosExactos } from "./formato";

// Textos de las PQR (4.3; UI-SPEC, superficies 5 a 7 y «Copywriting Contract»). Solo presentación de los códigos
// estables de la API (reglas 5 y 8): plazos, días hábiles y acciones permitidas vienen de la API. Los mapas van tipados
// con las uniones del cliente: un código nuevo rompe el tipo.

type Nivel = NonNullable<components["schemas"]["PlazoPqrOut"]["nivel"]>;
export type ResultadoPlazoPqr = NonNullable<components["schemas"]["PlazoPqrOut"]["resultado"]>;
export type FiltroEstadoPqr = NonNullable<FiltrosPqr["estado"]>;
export type FiltroPlazoPqr = NonNullable<FiltrosPqr["plazo"]>;

/** La clase con el detalle que acompaña a cada opción al registrar. */
export const CLASE_PQR: Record<ClasePqr, { texto: string; detalle: string }> = {
  PETICION: { texto: "Petición", detalle: "Pide información o una gestión sobre el servicio" },
  QUEJA: { texto: "Queja", detalle: "No está conforme con la atención" },
  RECLAMO: { texto: "Reclamo", detalle: "Algo falló en el servicio. Necesita el envío" },
  CONSULTA_DATOS: { texto: "Consulta de datos personales", detalle: "Quiere saber qué datos suyos tenemos" },
  RECLAMO_DATOS: { texto: "Reclamo de datos personales", detalle: "Pide corregir, actualizar o eliminar sus datos" },
};

export const MOTIVO_RECLAMO: Record<MotivoReclamo, string> = {
  PERDIDA: "Pérdida",
  DANO: "Daño",
  OTRO: "Otro motivo",
};

export const RELACION_PQR: Record<RelacionPqr, string> = {
  DESTINATARIO: "Destinatario",
  REMITENTE: "Remitente",
  CUENTA: "Cuenta",
  OTRA: "Otra persona",
};

export const CANAL_PQR: Record<CanalPqr, string> = {
  TELEFONO: "Teléfono",
  WHATSAPP: "WhatsApp",
  CORREO: "Correo",
  PERSONA: "En persona",
  CUENTA: "Por la cuenta",
};

/** Estado de la PQR (documento, no envío): nombre y color del punto; el texto va siempre en `ink`. */
export const ESTADO_PQR: Record<EstadoPqr, { texto: string; punto: string }> = {
  ABIERTA: { texto: "Abierta", punto: "bg-estado-info" },
  REABIERTA: { texto: "Reabierta", punto: "bg-estado-alerta" },
  CERRADA: { texto: "Cerrada", punto: "bg-estado-ok" },
};

export const RESULTADO_PLAZO_PQR: Record<ResultadoPlazoPqr, string> = {
  A_TIEMPO: "Respondida a tiempo",
  FUERA_DE_PLAZO: "Respondida fuera del plazo",
};

export const FILTRO_ESTADO_PQR: Record<FiltroEstadoPqr, string> = {
  sin_cerrar: "Sin cerrar",
  cerradas: "Cerradas",
  todas: "Todas",
};

export const FILTRO_PLAZO_PQR: Record<FiltroPlazoPqr, string> = {
  por_vencer_o_vencidas: "Por vencer o vencidas",
  vencidas: "Vencidas",
};

export const TIPO_MOVIMIENTO_PQR: Record<MovimientoPqr["tipo"], string> = {
  REGISTRO: "Registro",
  NOTA: "Nota",
  RESPONSABLE: "Cambio de responsable",
  CORRECCION: "Corrección",
  RESPUESTA: "Respuesta",
  REAPERTURA: "Reapertura",
  SINIESTRO: "Siniestro declarado",
};

/** Botón de cada acción que ofrece la API. */
export const ACCION_PQR: Record<AccionPqr, string> = {
  NOTA: "Agregar nota",
  RESPONSABLE: "Cambiar",
  CORREGIR: "Corregir datos",
  RESPONDER: "Registrar respuesta",
  REABRIR: "Reabrir PQR",
  SINIESTRO: "Declarar siniestro",
};

/** Cambio de un dato en el historial: «Responsable: Ana → Luis». */
export const textoCambio = (etiqueta: string, antes: string, despues: string) => `${etiqueta}: ${antes} → ${despues}`;

// --- Plazo ----------------------------------------------------------------------------------------------------

const habilesTexto = (n: number) => (n === 1 ? "1 día hábil" : `${n} días hábiles`);

/** Con los días hábiles de la API: negativos si venció. En 0, «error» es vencida (venció el viernes y hoy es sábado). */
export function textoPlazoPqr(habiles: number, nivel: Nivel): string {
  if (habiles < 0) return `venció hace ${habilesTexto(-habiles)}`;
  if (habiles === 0) return nivel === "error" ? "venció hace menos de 1 día hábil" : "vence hoy";
  return `${habiles === 1 ? "queda" : "quedan"} ${habilesTexto(habiles)}`;
}

export const textoLimitePqr = (venceEn: string) => `Límite: ${fechaCorta(venceEn)}`;
/** `textoNivel` de `SemaforoPlazo` para una PQR en `error`. */
export const NIVEL_VENCIDA = "Vencida";

export const textoPqrSinCerrar = (n: number) => `${n} PQR sin cerrar`;

// --- Lista ----------------------------------------------------------------------------------------------------

export const TEXTOS_PQR = {
  titulo: "PQR",
  descripcion: "Peticiones, quejas, reclamos y solicitudes sobre datos personales, con su plazo legal.",
  registrar: "Registrar PQR",
  numero: (n: number) => `PQR N.º ${n}`,
  filtroEstado: "Estado",
  filtroPlazo: "Plazo",
  filtroClase: "Clase",
  filtroCuenta: "Cuenta",
  todos: "Todos",
  todas: "Todas",
  sinCuenta: "Sin cuenta",
  limpiarFiltros: "Limpiar filtros",
  soloDeUnEnvio: "Solo las PQR de un envío.",
  verTodas: "Ver todas",
  columnaNumero: "Número",
  columnaClase: "Clase",
  columnaEnvio: "Envío",
  columnaCuenta: "Cuenta",
  columnaRecibida: "Recibida",
  columnaPlazo: "Plazo de respuesta",
  columnaResponsable: "Responsable",
  columnaEstado: "Estado",
  respondeAliado: "Responde el aliado",
  vacio: { titulo: "No hay PQR sin cerrar", instruccion: "Cuando llegue una, regístrala con «Registrar PQR»." },
  vacioFiltros: { titulo: "Ninguna PQR coincide", instruccion: "Cambia o limpia los filtros." },
  falloRegistrar: "No pudimos registrar la PQR. Revisa la conexión e inténtalo de nuevo.",
} as const;

// --- Registrar (superficie 6) ---------------------------------------------------------------------------------

export const TEXTOS_NUEVA_PQR = {
  titulo: "Registrar PQR",
  seccionQue: "Qué presenta",
  clase: "Clase",
  quePaso: "Qué pasó",
  valorDeclarado: "Valor declarado",
  ayudaValorDeclarado: "El que declaró quien reclama. Déjalo vacío si no lo dijo.",
  descripcion: "Qué pide o qué pasó",
  ayudaDescripcion: "No escribas números de documento ni datos que no hagan falta.",
  seccionEnvio: "Envío",
  envioOpcional: "Envío (opcional)",
  guiaOReferencia: "Guía o referencia",
  buscar: "Buscar",
  nombreBuscar: "Buscar envío",
  quitar: "Quitar",
  nombreQuitar: (guia: string) => `Quitar el envío ${guia}`,
  elegir: "Elegir",
  nombreElegir: (guia: string) => `Elegir el envío ${guia}`,
  envioNoEncontrado: "No encontramos un envío con esa referencia. Revisa que esté completa.",
  falloBuscar: "No pudimos buscar el envío. Revisa la conexión y toca «Buscar» de nuevo.",
  avisoAliado: (cuenta: string) => `Este envío es de ${cuenta}. Responde el aliado; LUCG le entrega la información.`,
  avisoYaTiene: (n: number) => `Este envío ya tiene la PQR N.º ${n} sin cerrar.`,
  cuenta: "Cuenta",
  ningunaCuenta: "No es de ninguna cuenta",
  seccionQuien: "Quién la presenta",
  nombre: "Nombre",
  quienEs: "Quién es",
  telefono: "Teléfono",
  correo: "Correo",
  ayudaContacto: "Es para responderle.",
  seccionCuando: "Cuándo llegó",
  fecha: "Fecha en que se recibió",
  ayudaFecha: "El plazo legal corre desde este día, no desde hoy.",
  canal: "Canal",
  responsable: "Responsable",
  elige: "Elige…",
  volver: "Volver",
  registrar: "Registrar PQR",
  exito: (n: number, venceEn: string) => `PQR N.º ${n} registrada. Se responde hasta el ${fechaCorta(venceEn)}.`,
} as const;

export const FALTAS_PQR = {
  clase: "Elige la clase.",
  quePaso: "Elige qué pasó.",
  valor: "Escribe el valor en pesos, solo números.",
  descripcion: "Escribe qué pide o qué pasó.",
  envio: "Busca y elige el envío del reclamo.",
  cuenta: "Elige la cuenta o «No es de ninguna cuenta».",
  nombre: "Escribe el nombre.",
  quienEs: "Elige quién es.",
  contacto: "Escribe un teléfono o un correo.",
  fecha: "Elige la fecha en que se recibió.",
  canal: "Elige el canal.",
  fechaFutura: "La fecha no puede ser posterior a hoy.",
  nota: "Escribe la nota.",
  respuesta: "Escribe la respuesta.",
  fechaRespuesta: "Elige la fecha de la respuesta.",
  respuestaAntesDeRecibida: (fecha: string) =>
    `La respuesta no puede ser anterior al ${fechaCorta(fecha)}, cuando se recibió la PQR.`,
  respuestaAntesDelRecurso: (fecha: string) =>
    `La respuesta no puede ser anterior al ${fechaCorta(fecha)}, cuando la persona recurrió.`,
  fechaRecurso: "Elige la fecha en que recurrió.",
  recursoAntesDeRespuesta: (fecha: string) =>
    `La fecha no puede ser anterior al ${fechaCorta(fecha)}, cuando se respondió.`,
  quePide: "Escribe qué pide.",
  /** Motivo de una corrección o de un siniestro. */
  motivoCorto: "Escribe al menos 10 caracteres.",
  bultos: "Marca al menos un bulto.",
} as const;

// --- Detalle y diálogos (superficie 7) ------------------------------------------------------------------------

export const TEXTOS_DETALLE_PQR = {
  volverALista: "Volver a PQR",
  seccionSolicitud: "Solicitud",
  quePide: "Qué pide",
  quienPresenta: "Quién la presenta",
  contacto: "Contacto",
  canal: "Canal",
  recibida: "Recibida",
  registrada: "Registrada",
  registradaPor: "Registrada por",
  responsable: "Responsable",
  cambiarResponsable: "Cambiar responsable",
  cuenta: "Cuenta",
  motivoReclamo: "Qué pasó",
  valorDeclarado: "Valor declarado",
  noDeclarado: "No lo declaró",
  seccionEnvio: "Envío",
  guia: "Guía",
  estadoEnvio: "Estado",
  seccionInvestigacion: "Investigación",
  nota: "Nota",
  ayudaNota: "Una nota no se edita ni se borra.",
  notaSoloLectura: "La PQR ya no admite notas. Copia el texto si lo necesitas.",
  seccionRespuestas: "Respuestas",
  aTiempo: "A tiempo",
  fueraDePlazo: "Fuera del plazo",
  verAdjunto: "Ver adjunto",
  falloAdjunto: "No pudimos abrir el adjunto. Inténtalo de nuevo.",
  seccionHistorial: "Historial",
  motivo: "Motivo",
  bultos: "Bultos",
  noEncontrada: "No encontramos esa PQR.",
  falloNota: "No pudimos registrar la nota. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const TEXTOS_RESPUESTA_PQR = {
  titulo: "Registrar respuesta",
  cuerpo: "La plataforma no envía nada: registra lo que ya se respondió. La PQR queda cerrada.",
  cuerpoAliado: "Registra lo que respondió el aliado o lo que LUCG le entregó.",
  respuesta: "Respuesta",
  fecha: "Fecha de la respuesta",
  canal: "Canal",
  adjunto: "Adjunto (opcional)",
  confirmar: "Registrar y cerrar",
  exito: "Respuesta registrada. La PQR quedó cerrada.",
  fallo: "No pudimos registrar la respuesta. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const TEXTOS_REAPERTURA_PQR = {
  titulo: "Reabrir PQR",
  cuerpo: "La persona no está conforme con la respuesta. Corre un plazo nuevo desde la fecha en que recurrió.",
  fecha: "Fecha en que recurrió",
  quePide: "Qué pide",
  confirmar: "Reabrir PQR",
  exito: (venceEn: string) => `PQR reabierta. Se responde hasta el ${fechaCorta(venceEn)}.`,
  fallo: "No pudimos reabrir la PQR. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const TEXTOS_RESPONSABLE_PQR = {
  titulo: "Cambiar responsable",
  responsable: "Responsable",
  confirmar: "Cambiar responsable",
  exito: (nombre: string) => `${nombre} quedó como responsable.`,
  fallo: "No pudimos cambiar el responsable. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const TEXTOS_CORRECCION_PQR = {
  titulo: "Corregir datos",
  cuerpo: "Cambiar la clase o la fecha recalcula el plazo. Lo anterior queda en el historial.",
  /** En una REABIERTA la fecha que se corrige es la del recurso (`TEXTOS_REAPERTURA_PQR.fecha`). */
  fecha: "Fecha en que se recibió",
  motivo: "Motivo",
  confirmar: "Guardar corrección",
  exito: (venceEn: string) => `Datos corregidos. Se responde hasta el ${fechaCorta(venceEn)}.`,
  fallo: "No pudimos guardar la corrección. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** El motivo lleva la etiqueta y las reglas de `TEXTOS_SINIESTRO` (4.1); aquí, lo propio de la PQR. */
export const TEXTOS_SINIESTRO_PQR = {
  titulo: "Declarar siniestro",
  cuerpo: "Los bultos marcados quedan siniestrados. Solo se cambia con una corrección.",
  /** Un campo por bulto marcado, con su código. */
  valorCobrado: (codigo: string) => `Valor cobrado por la cuenta (${codigo})`,
  ayudaValorDeclarado: (valor: string) => `Valor declarado: ${pesosExactos(valor)}. No es el valor cobrado.`,
  /** El motivo es el `soporte` del evento, que no se corrige ni se borra (ADR-037 §5). */
  ayudaMotivo:
    "Escribe al menos 10 caracteres. No pongas nombres ni contactos de quien reclama: este texto no se puede cambiar ni borrar.",
  ayudaSinCobro: "Si la cuenta aún no lo ha cobrado, deja la investigación abierta y decláralo después.",
  volver: "Volver",
  confirmar: "Declarar siniestro",
  noAdmite: (estado: string) => `El envío está ${estado}: ya no admite un siniestro.`,
  exito: "Siniestro declarado. La PQR sigue sin cerrar hasta registrar la respuesta.",
  fallo: "No pudimos declarar el siniestro. Revisa la conexión e inténtalo de nuevo.",
} as const;

// --- Rechazos de la API ---------------------------------------------------------------------------------------

const ARCHIVO_INVALIDO = "El archivo no es válido. Sube una foto o un PDF.";

/** `apps/api/app/modules/pqr/errores.py`, los del adjunto y la clave repetida. */
export const TEXTO_ERROR: Record<string, string> = {
  PQR_NO_ENCONTRADA: TEXTOS_DETALLE_PQR.noEncontrada,
  PQR_CAMBIADA: "Otra persona cambió esta PQR. Revisa cómo quedó antes de seguir.",
  PQR_CERRADA: "La PQR ya está cerrada. Revisa cómo quedó.",
  PQR_NO_CERRADA: "La PQR no está cerrada: no hay nada que reabrir.",
  SINIESTRO_NO_ADMITIDO: "No se puede declarar el siniestro: la PQR o el bulto ya no lo admiten. Revisa cómo quedó.",
  PQR_CON_SINIESTRO:
    "Esta PQR tiene un siniestro declarado: no puede cambiar de envío ni dejar de ser un reclamo por pérdida o daño.",
  ADJUNTO_NO_ENCONTRADO: "No encontramos ese adjunto.",
  RECLAMO_SIN_ENVIO: FALTAS_PQR.envio,
  ENVIO_INVALIDO: "El envío elegido no existe. Quítalo y búscalo de nuevo.",
  CUENTA_INVALIDA: "La cuenta elegida no existe. Elígela de nuevo.",
  RESPONSABLE_INVALIDO: "Esa persona no puede ser responsable de una PQR. Elige otra.",
  FECHA_FUTURA: FALTAS_PQR.fechaFutura,
  FECHA_ANTERIOR: "La fecha es anterior a la permitida.",
  FILTRO_CONTRADICTORIO: "Elige una cuenta o «Sin cuenta», no las dos.",
  ARCHIVO_NO_ENCONTRADO: "Sube el archivo antes de guardar.",
  ARCHIVO_INVALIDO,
  ARCHIVO_DEMASIADO_GRANDE: "El archivo supera el máximo: 512 KB para una foto y 5 MB para un PDF.",
  IDEMPOTENCY_KEY_REUTILIZADA: "Un intento anterior con otros datos pudo quedar guardado. Revisa la PQR antes de repetirlo.",
};

/** Texto de un rechazo por su código estable; un código desconocido o un fallo de red dan el genérico de la acción. */
export function textoErrorPqr(e: unknown, porDefecto: string): string {
  if (!(e instanceof ErrorApi)) return porDefecto;
  if (e.status === 403) return "Tu usuario no puede hacer esta acción.";
  return TEXTO_ERROR[e.message] ?? porDefecto;
}
