import type { components } from "@lucg/api-client";
import { ErrorApi, textoError } from "./errores";
import { fechaHora } from "./formato";
import { POR_CONFIRMAR } from "./textos";

// Textos de las devoluciones (4.1; UI-SPEC). Solo presentación de los códigos estables de la API (reglas 5 y 8): qué
// entra, qué bloquea el cierre y todas las cifras vienen de la API. Los mapas van tipados con los códigos de la API:
// un código nuevo rompe el tipo.

type Esquemas = components["schemas"];
export type EstadoLote = Esquemas["LoteFilaOut"]["estado"];
export type ResultadoConsulta = Esquemas["CodigoConsultadoOut"]["resultado"];
export type ResultadoMarca = Esquemas["MarcaOut"]["resultado"];
export type ResultadoLecturaLote = Esquemas["LecturaLoteDevolucionOut"]["resultado"];
export type RazonCierre = Esquemas["RazonCierreOut"]["codigo"];
/**
 * Un bulto de `extra.bultos` (LOTE_CAMBIO y BULTOS_CAMBIARON). Es la forma de `BultoImpedimentoOut` de la API, escrita a
 * mano: va en el `extra` de un error y el OpenAPI no la publica.
 */
export type BultoImpedimento = { bulto_id: string; guia: string; codigo_mostrado: string; razon: RazonImpedimento };
export type RazonImpedimento = "CAMBIO" | "POR_ESCANEAR";
export type MarcaBulto = Esquemas["BultoLoteOut"]["marcas"][number];
export type ModalidadSalida = Esquemas["SalidaLoteIn"]["modalidad"];
export type EstadoCorreo = Esquemas["CorreoLoteOut"]["estado"];

/** La página de un lote; conserva la cuenta de trabajo (`conCuenta`). */
export const rutaLoteDevolucion = (id: string, conCuenta: string) => `/consola/bodega/devoluciones/lotes/${id}${conCuenta}`;

const envios = (n: number) => (n === 1 ? "1 envío" : `${n} envíos`);
const bultos = (n: number) => (n === 1 ? "1 bulto" : `${n} bultos`);

/** Estado del lote (no del envío): nombre y color del punto; el texto va siempre en `ink`. */
export const ESTADO_LOTE: Record<EstadoLote, { texto: string; punto: string }> = {
  ABIERTO: { texto: "Abierto", punto: "bg-estado-info" },
  CERRADO: { texto: "Cerrado, sin salida", punto: "bg-estado-alerta" },
  LISTO_PARA_RECOGER: { texto: "Listo para recoger", punto: "bg-estado-alerta" },
  CON_SALIDA: { texto: "Con salida, sin recibo", punto: "bg-estado-info" },
  CON_DIFERENCIAS: { texto: "Con diferencias", punto: "bg-estado-error" },
  RECIBIDO: { texto: "Recibido", punto: "bg-estado-ok" },
  SIN_RECIBO: { texto: "Terminado sin recibo", punto: "bg-muted" },
  ANULADO: { texto: "Anulado", punto: "bg-muted" },
};

/** Tope de los motivos que se escriben; es el de la API, que lo vuelve a exigir. */
export const MAX_MOTIVO = 500;

// --- «Devolver» y «Cancelar devolución» -------------------------------------------------------------------

export const TEXTOS_DEVOLVER = {
  boton: "Devolver",
  nombreBoton: (guia: string) => `Devolver ${guia}`,
  marcaPorDevolver: "Por devolver",
  titulo: "Devolver envío",
  descripcion: (guia: string, cuenta: string) =>
    `El envío ${guia} queda por devolver a ${cuenta}. Bodega lo agrega a un lote de devolución.`,
  /** `entran` y `total` salen de la propuesta de la API (D-03). */
  alcance: (entran: number, total: number) =>
    entran === total
      ? total === 1
        ? "Se devuelve el único bulto del envío."
        : `Se devuelven los ${total} bultos del envío.`
      : `Se ${entran === 1 ? "devuelve" : "devuelven"} ${entran} de ${total} bultos: los que están en bodega.`,
  motivo: "Motivo",
  ayudaMotivoDerivado: "Sale del último intento fallido.",
  observacion: "Observación",
  faltaMotivo: "Elige el motivo de la devolución.",
  faltaObservacion: "Este motivo exige una observación.",
  cargaFallida: "No pudimos cargar la propuesta. Revisa la conexión y toca «Reintentar».",
  volver: "Volver",
  confirmar: "Devolver envío",
  exito: (guia: string) => `El envío ${guia} quedó por devolver.`,
  fallo: "No pudimos devolver el envío. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const TEXTOS_CANCELAR = {
  titulo: "Cancelar devolución",
  nombreBoton: (guia: string) => `Cancelar devolución ${guia}`,
  cuerpo: (guia: string, lote?: number | null) =>
    `El envío ${guia} deja de estar por devolver y vuelve a su situación anterior.${lote == null ? "" : ` Se quita del lote N.º ${lote}.`}`,
  confirmar: "Cancelar devolución",
  volver: "Volver",
  exito: (guia: string) => `La devolución del envío ${guia} se canceló.`,
  fallo: "No pudimos cancelar la devolución. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** Tarjeta «Devolución» del detalle del envío y sus líneas de evento. */
export const TEXTOS_TARJETA = {
  titulo: "Devolución",
  motivo: "Motivo",
  observacion: "Observación",
  decididoPor: "Decidido por",
  decididoEl: "Decidido el",
  lote: "Lote",
  salida: "Salida",
  recibido: "Recibido por la cuenta",
  enlaceLote: (numero: number) => `Lote N.º ${numero}`,
  eventoLote: (numero: number, motivo: string) => `Lote N.º ${numero} · Motivo: ${motivo}`,
  eventoDevuelto: (numero: number, recibio: string) => `Lote N.º ${numero} · Recibió ${recibio}`,
} as const;

// --- Pantalla «Devoluciones» ------------------------------------------------------------------------------

export const TEXTOS_DEVOLUCIONES = {
  titulo: "Devoluciones",
  descripcion: "Envíos que vuelven a su cuenta: se marcan, se arman en un lote y se confirma el recibo.",
  abrirLote: "Abrir lote",
  pestanas: { porDevolver: "Por devolver", lotes: "Lotes", marcar: "Marcar envíos" },
  filtroCuenta: "Cuenta",
  filtroMotivo: "Motivo",
  /** Filtra por un motivo que la lista no trae: ya nadie lo tiene, o no se pudieron cargar. */
  motivoDelFiltro: "Motivo del filtro",
  filtroEstado: "Estado",
  limpiar: "Limpiar filtros",
  porDevolver: {
    etiquetaTabla: "Envíos por devolver",
    queCargar: "los envíos por devolver",
    columnas: {
      guia: "Guía",
      referencia: "Referencia",
      cuenta: "Cuenta",
      bultos: "Bultos",
      motivo: "Motivo",
      decidido: "Decidido",
      estado: "Estado",
      lote: "Lote",
      acciones: "Acciones",
    },
    vacioTitulo: "No hay envíos por devolver",
    vacioInstruccion: "Márcalos desde Novedades, Retenidos, el detalle del envío o la pestaña «Marcar envíos».",
    vacioInstruccionBodega: "Aparecen aquí cuando el coordinador los marca.",
    vacioFiltrosTitulo: "Ningún envío coincide",
  },
  lotes: {
    etiquetaTabla: "Lotes de devolución",
    queCargar: "los lotes",
    columnas: {
      numero: "Número",
      cuenta: "Cuenta",
      referencia: "Referencia de devolución",
      estado: "Estado",
      bultos: "Bultos",
      cerrado: "Cerrado",
      salida: "Salida",
      diferencias: "Diferencias",
    },
    vacioTitulo: "Aún no hay lotes de devolución",
    vacioInstruccion: "Abre un lote cuando haya envíos por devolver.",
    vacioFiltrosTitulo: "Ningún lote coincide",
  },
  vacioFiltrosInstruccion: "Cambia o limpia los filtros.",
} as const;

export const TEXTOS_ABRIR_LOTE = {
  titulo: "Abrir lote de devolución",
  descripcion: "Un lote es de una sola cuenta.",
  cuenta: "Cuenta",
  opcionCuenta: (nombre: string, porDevolver: number) => `${nombre} · ${envios(porDevolver)}`,
  referencia: "Referencia de devolución del aliado (opcional)",
  cargandoCuentas: "Cargando cuentas…",
  sinCuentas: "Ninguna cuenta tiene envíos por devolver.",
  irAlAbierto: "Ir al lote abierto",
  volver: "Volver",
  confirmar: "Abrir lote",
  fallo: "No pudimos abrir el lote. Revisa la conexión e inténtalo de nuevo.",
} as const;

// --- «Marcar envíos» --------------------------------------------------------------------------------------

export const TEXTOS_MARCAR = {
  campo: "Guía o código del bulto",
  ayudaCampo: "Escanea cada envío o escribe la guía y pulsa Enter.",
  agregar: "Agregar",
  camara: "Usar cámara",
  cerrarCamara: "Cerrar cámara",
  pegar: "Pegar lista",
  campoPegar: "Guías",
  ayudaPegar: "Una por línea, o separadas por coma, punto y coma o tabulación.",
  agregarPegadas: "Agregar a la lista",
  etiquetaTabla: "Lista por marcar",
  columnas: {
    codigo: "Código leído",
    guia: "Guía",
    cuenta: "Cuenta",
    bultos: "Bultos",
    motivo: "Motivo",
    resultado: "Resultado",
  },
  quitar: "Quitar",
  consultando: "Consultando…",
  sinConsultar: "Sin consultar",
  resumen: (pueden: number, noPueden: number) =>
    `${pueden === 1 ? "1 envío se puede" : `${pueden} envíos se pueden`} devolver · ${noPueden} no`,
  motivo: "Motivo para los envíos sin intento fallido",
  observacion: "Observación",
  marcar: "Marcar para devolver",
  confirmacion: (n: number) =>
    `${n === 1 ? "1 envío queda" : `${n} envíos quedan`} por devolver. Los que no se pueden devolver no cambian.`,
  exito: (n: number) => (n === 1 ? "1 envío quedó por devolver." : `${n} envíos quedaron por devolver.`),
  sinGuardar: "La lista no se guarda hasta que la marques.",
  vacioTitulo: "Aún no hay envíos en la lista",
  vacioInstruccion: "Escanea la primera guía o pega una lista.",
  fallo: "No pudimos marcar los envíos. Revisa la conexión e inténtalo de nuevo.",
  falloConsulta: "No pudimos consultar las guías. Revisa la conexión e inténtalo de nuevo.",
  motivosFallidos: "No pudimos cargar los motivos. Revisa la conexión y toca «Reintentar».",
} as const;

const RESULTADO_CONSULTA: Record<ResultadoConsulta, (c: Esquemas["CodigoConsultadoOut"]) => string> = {
  SE_PUEDE: () => "Se puede devolver",
  YA_POR_DEVOLVER: () => "Ya está por devolver",
  EN_DEVOLUCION: (c) => (c.lote_numero == null ? "Ya está en un lote de devolución" : `Ya está en el lote N.º ${c.lote_numero}`),
  NO_DEVOLVIBLE: (c) => `No se puede devolver: ${c.estado_nombre ?? "su estado no lo permite"}`,
  AMBIGUO: () => "Coincide con varios envíos: usa la guía LUCG",
  NO_ENCONTRADO: () => "No encontramos un envío con ese código",
};

export function textoResultadoConsulta(consultado: Esquemas["CodigoConsultadoOut"]): string {
  return RESULTADO_CONSULTA[consultado.resultado](consultado);
}

/** Resultado por envío del marcado: los que no se marcaron siguen en la lista con su razón. */
export function textoResultadoMarca(marca: Esquemas["MarcaOut"]): string {
  if (marca.resultado === "MARCADO") return "Quedó por devolver";
  return textoResultadoConsulta({ ...marca, codigo: marca.guia ?? "", resultado: marca.resultado });
}

// --- Lote abierto -----------------------------------------------------------------------------------------

export const TEXTOS_LOTE = {
  volver: "Volver a las devoluciones",
  titulo: (numero: number) => `Lote de devolución N.º ${numero}`,
  editarReferencia: "Editar referencia",
  agregarReferencia: "Agregar referencia",
  referencia: "Referencia de devolución del aliado",
  guardar: "Guardar",
  cifras: { enLote: "Bultos en el lote", porEscanear: "Por escanear", incompletos: "Envíos incompletos" },
  campo: "Código del bulto",
  ayudaCampo: "Escanea cada bulto que entra al lote o escribe el código y pulsa Enter.",
  leer: "Leer",
  camara: "Usar cámara",
  cerrarCamara: "Cerrar cámara",
  queCargar: { lote: "el lote", faltan: "lo que falta por escanear", bultos: "los bultos del lote" },
  reintentar: "Reintentar",
  cambiaron: (n: number) => `Cambiaron desde que se escanearon (${n})`,
  faltanTitulo: "Falta por escanear",
  faltan: (n: number) => `Falta por escanear (${n})`,
  enElLoteTitulo: "En el lote",
  enElLote: (n: number) => `En el lote (${n})`,
  avance: (enLote: number, total: number) => `${enLote} de ${bultos(total)}`,
  columnas: {
    guia: "Guía",
    referencia: "Referencia",
    avance: "Avance",
    motivo: "Motivo",
    bulto: "Bulto",
    agregado: "Agregado",
    acciones: "Acciones",
  },
  cambiaronTitulo: "Cambiaron desde que se escanearon",
  razonCambio: (estado: string) => `${TEXTO_RAZON_IMPEDIMENTO.CAMBIO}: ${estado}`,
  quitar: "Quitar",
  nombreQuitar: (codigo: string) => `Quitar ${codigo}`,
  quitado: (codigo: string) => `Bulto ${codigo} quitado del lote.`,
  vacioTitulo: "El lote está vacío",
  vacioInstruccion: "Escanea el primer bulto.",
  nadaPorEscanear: "No falta nada por escanear",
  cerrar: "Cerrar lote y emitir acta",
  anular: "Anular lote",
  seguirEscaneando: "Seguir escaneando",
  cerrarLote: "Cerrar lote",
  /** Cifras del detalle del lote: `avance.en_lote`, `envios` y `envios_para_otro_lote`. */
  confirmacionCierre: (b: number, e: number, fuera: number) =>
    `${bultos(b)} de ${envios(e)} pasan a devolución y se emite el acta. Después de cerrar no se agrega ni se quita nada.` +
    (fuera > 0 ? ` ${fuera === 1 ? "1 envío por devolver queda" : `${fuera} envíos por devolver quedan`} para otro lote.` : ""),
  cerrado: (numero: number) => `Lote cerrado. Se emitió el acta de devolución N.º ${numero}.`,
  anularCuerpo: "El lote se anula y no se emite acta. Sus envíos siguen por devolver.",
  volverDialogo: "Volver",
  cerradoPorOtro: "El lote ya se cerró. La última lectura no se registró.",
  anuladoPorOtro: "El lote se anuló. La última lectura no se registró.",
  /** Mientras la ficha se refresca no se sabe si se cerró o se anuló. */
  yaNoAbierto: "El lote ya no está abierto. La última lectura no se registró.",
  noEncontrado: "No encontramos ese lote.",
  irALotes: "Lotes",
  sinRed: "Armar el lote necesita conexión. Las lecturas no se guardan sin red: espera a que vuelva.",
  falloLectura: "No pudimos registrar la lectura. Revisa la conexión y toca «Reintentar».",
  falloCierre: "No pudimos cerrar el lote. Revisa la conexión e inténtalo de nuevo.",
  falloAnular: "No pudimos anular el lote. Revisa la conexión e inténtalo de nuevo.",
  falloQuitar: "No pudimos quitar el bulto. Revisa la conexión e inténtalo de nuevo.",
  falloReferencia: "No pudimos guardar la referencia. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** Resultado de una lectura al armar el lote: borde de la tarjeta y texto. Solo AGREGADO suena como acierto. */
export const BORDE_RESULTADO_LOTE: Record<ResultadoLecturaLote, string> = {
  AGREGADO: "border-l-estado-ok",
  YA_EN_LOTE: "border-l-estado-info",
  OTRA_CUENTA: "border-l-estado-error",
  NO_POR_DEVOLVER: "border-l-estado-error",
  NO_DEVOLVIBLE: "border-l-estado-error",
  AMBIGUO: "border-l-estado-alerta",
  LEER_CODIGO_BULTO: "border-l-estado-alerta",
  NO_ENCONTRADO: "border-l-estado-error",
};

type LecturaLote = Pick<Esquemas["LecturaLoteDevolucionOut"], "resultado" | "cuenta" | "estado_nombre">;

const RESULTADO_LOTE: Record<ResultadoLecturaLote, (l: LecturaLote) => string> = {
  AGREGADO: () => "Bulto agregado al lote",
  YA_EN_LOTE: () => "El bulto ya está en este lote.",
  OTRA_CUENTA: (l) => `Es de otra cuenta (${l.cuenta ?? "sin nombre"}): no va en este lote.`,
  NO_POR_DEVOLVER: () => "El envío no está por devolver. El coordinador debe marcarlo primero.",
  NO_DEVOLVIBLE: (l) => `El bulto no se puede devolver en su estado actual: ${l.estado_nombre ?? "sin estado"}.`,
  AMBIGUO: () => "El código corresponde a varios bultos: lee el rótulo de la caja.",
  LEER_CODIGO_BULTO: () => "El envío tiene varios bultos: lee el código de cada bulto.",
  NO_ENCONTRADO: () => "No encontramos ningún bulto con ese código.",
};

export function textoResultadoLote(lectura: LecturaLote): string {
  return RESULTADO_LOTE[lectura.resultado](lectura);
}

const RAZON_CIERRE: Record<RazonCierre, (n: number) => string> = {
  VACIO: () => "El lote está vacío: escanea al menos un bulto.",
  INCOMPLETOS: (n) =>
    `Hay ${n === 1 ? "1 envío incompleto" : `${n} envíos incompletos`}. Escanea los bultos que faltan o quita del lote los demás bultos de ${n === 1 ? "ese envío" : "esos envíos"}.`,
  CAMBIARON: (n) =>
    n === 1 ? "1 bulto cambió desde que se escaneó. Quítalo del lote." : `${n} bultos cambiaron desde que se escanearon. Quítalos del lote.`,
};

/** Razón bajo el botón de cierre; qué bloquea lo decide la API. */
export function textoRazonCierre({ codigo, cantidad }: Esquemas["RazonCierreOut"]): string {
  return RAZON_CIERRE[codigo](cantidad);
}

/** Por qué un bulto impidió el cierre o el recibo. «Quitar» solo resuelve CAMBIO. */
export const TEXTO_RAZON_IMPEDIMENTO: Record<RazonImpedimento, string> = {
  CAMBIO: "Ya no puede ir en el lote",
  POR_ESCANEAR: "Falta escanearlo",
};

// --- Lote cerrado, acta, salida y correo ------------------------------------------------------------------

export const TEXTOS_CERRADO = {
  registrarSalida: "Registrar salida",
  confirmarRecibo: "Confirmar recibo",
  confirmarAparecido: "Confirmar lo que apareció",
  faltaConfirmar: "Falta que el coordinador confirme el recibo.",
  verPdf: "Ver acta en PDF",
  pdfEnProceso: "El PDF se está generando. Se habilita en unos segundos.",
  excel: "Descargar Excel",
  nombreExcel: (numero: number) => `devolucion-${numero}.xlsx`,
  sinPendientes: "Ningún bulto quedó por recibir: revisa su situación abajo.",
  anulado: (cuando: string, motivo: string) => `Anulado el ${fechaHora(cuando)}: ${motivo}`,
  entregadosPorImile: (guias: string) => `IMILE lo reportó entregado: ${guias}. El acta no cambia.`,
  avisoDiferencias: (n: number) =>
    n === 1
      ? "1 bulto no llegó con el recibo. Confirma si aparece o declara el siniestro."
      : `${n} bultos no llegaron con el recibo. Confirma los que aparezcan o declara el siniestro.`,
  diferenciasTitulo: "Diferencias",
  diferencias: (n: number) => `Diferencias (${n})`,
  acta: (numero: number) => `Acta de devolución N.º ${numero}`,
  actaSinCambios: "El acta no cambió desde que se emitió.",
  huellaNoCoincide: "El acta no coincide con su huella. Avisa a soporte.",
  cerradaEl: "Cerrada el",
  cerradaPor: "Cerrada por",
  envios: "Envíos",
  bultos: "Bultos",
  salida: "Salida",
  modalidad: "Modalidad",
  transportador: "Transportador",
  placa: "Placa",
  guiaTransportador: "Guía del transportador",
  hora: "Hora",
  listoEl: "Listo para recoger desde",
  registradaPor: "Registrada por",
  correo: "Correo a la cuenta",
  recibos: "Recibos",
  sinRecibos: "Aún no se ha confirmado el recibo.",
  recibio: "Recibió",
  fecha: "Fecha",
  verActaFirmada: "Ver acta firmada",
  bultosDelLote: "Bultos del lote",
  notaSituacion: "La situación se actualiza; el acta no cambia.",
  columnas: {
    guia: "Guía",
    referencia: "Referencia",
    bulto: "Bulto",
    motivo: "Motivo",
    situacion: "Situación",
    desde: "Desde",
    acciones: "Acciones",
  },
  falloPdf: "No pudimos abrir el acta. Revisa la conexión e inténtalo de nuevo.",
  falloExcel: "No pudimos descargar el Excel. Revisa la conexión e inténtalo de nuevo.",
  falloActaFirmada: "No pudimos abrir el acta firmada. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const MARCA_BULTO: Record<MarcaBulto, string> = {
  DIFERENCIA: "Diferencia",
  ENTREGADO_POR_IMILE: "IMILE lo reportó entregado",
};

export const MODALIDAD_SALIDA: Record<ModalidadSalida, { texto: string; detalle: string; confirmar: string }> = {
  LUCG_ENVIA: { texto: "LUCG lo envía", detalle: "Sale con un transportador.", confirmar: "Registrar salida" },
  CUENTA_RECOGE: {
    texto: "La cuenta lo recoge en bodega",
    detalle: "Le avisamos por correo que está listo.",
    confirmar: "Dejar listo para recoger",
  },
};

export const TEXTOS_SALIDA = {
  titulo: "Registrar salida",
  modalidad: "Cómo vuelve a la cuenta",
  transportador: "Transportador",
  placa: "Placa",
  guiaTransportador: "Guía del transportador",
  hora: "Hora de salida (hora de Bogotá)",
  custodia: "Los bultos siguen en custodia de bodega hasta que se confirme el recibo.",
  volver: "Volver",
  fallo: "No pudimos registrar la salida. Revisa la conexión e inténtalo de nuevo.",
  loteCambio: "El lote cambió y la salida no se registró. Cierra esta ventana, actualiza la página y vuelve a intentarlo.",
} as const;

export const TEXTOS_CORREO = {
  sinCorreo: "Aún no se ha enviado el correo a la cuenta.",
  fallido: "No se pudo enviar el correo.",
  sinDestinatarios: "La cuenta no tiene correos de notificación.",
  agregarCorreos: "Agregar correos en la ficha de la cuenta",
  sinRespuesta: "El servicio de correo no respondió después de varios intentos.",
  reenviar: "Reenviar",
  reenviando: "Reenvío en curso. El estado se actualiza al salir el correo.",
  falloReenviar: "No pudimos reenviar. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** Línea del correo según su estado; FALLIDA se completa con `codigo_error` y `sin_correos` de la API. */
export const TEXTO_ESTADO_CORREO: Record<EstadoCorreo, (enviadaEn: string | null) => string> = {
  PENDIENTE: () => "El correo a la cuenta está pendiente de envío.",
  ENVIADA: (enviadaEn) => `Correo enviado a la cuenta${enviadaEn ? ` el ${fechaHora(enviadaEn)}` : ""}.`,
  FALLIDA: () => TEXTOS_CORREO.fallido,
};

// --- Recibo, diferencias y siniestro ----------------------------------------------------------------------

export const TEXTOS_RECIBO = {
  volver: "Volver al lote",
  titulo: "Confirmar recibo",
  subtitulo: (numero: number, cuenta: string) => `Lote N.º ${numero} · ${cuenta}`,
  actaFirmada: "Acta firmada",
  textoCarga: "Arrastra aquí la foto o el PDF del acta firmada, o selecciónalo",
  cambiarArchivo: "Cambiar archivo",
  quienRecibio: "Quién recibió",
  ayudaQuienRecibio: "Nombre de la persona que firmó el acta.",
  fecha: "Fecha de recibo",
  bultosRecibidos: "Bultos recibidos",
  columnaRecibido: "Recibido",
  casilla: (codigo: string) => `Recibido ${codigo}`,
  conteo: (r: number, t: number) => `${r} de ${bultos(t)} recibidos`,
  marcarTodos: "Marcar todos",
  desmarcarTodos: "Desmarcar todos",
  quedanDiferencia: (f: number) =>
    f === 1 ? "1 bulto queda como diferencia y sigue en devolución." : `${f} bultos quedan como diferencia y siguen en devolución.`,
  sinMarcados: "Marca al menos un bulto recibido. Si no llegó ninguno, declara el siniestro de cada bulto desde el lote.",
  confirmar: "Confirmar recibo",
  revisar: "Revisar bultos",
  confirmacion: (r: number, f: number) =>
    `${r === 1 ? "1 bulto queda devuelto" : `${r} bultos quedan devueltos`} al remitente.` +
    (f > 0 ? ` ${f === 1 ? "1 sigue" : `${f} siguen`} en devolución como diferencia.` : "") +
    " Después solo se cambia con una corrección.",
  exito: (r: number, t: number) => `Recibo confirmado: ${r} de ${bultos(t)}.`,
  vacio: "No hay bultos por confirmar",
  faltaArchivo: "Adjunta la foto o el PDF del acta firmada.",
  faltaNombre: "Escribe quién recibió.",
  faltaFecha: "Elige la fecha de recibo.",
  archivoInvalido: "El archivo no es válido. Sube una foto o un PDF del acta firmada.",
  fallo: "No pudimos confirmar el recibo. Revisa la conexión e inténtalo de nuevo.",
} as const;

export const TEXTOS_SINIESTRO = {
  accion: "Declarar siniestro",
  nombreAccion: (codigo: string) => `Declarar siniestro ${codigo}`,
  titulo: "Declarar siniestro",
  cuerpoDiferencia: (codigo: string) =>
    `El bulto ${codigo} queda siniestrado y sale de las diferencias del lote. Solo se cambia con una corrección.`,
  /** Lote con salida y sin ningún recibo. */
  cuerpoSinRecibo: (codigo: string) =>
    `El bulto ${codigo} queda siniestrado y ya no se espera en el recibo. Solo se cambia con una corrección.`,
  valor: "Valor cobrado por la cuenta",
  valorInvalido: "Escribe el valor en pesos, solo números.",
  motivo: "Motivo",
  ayudaMotivo: (minimo: number) => `Escribe al menos ${minimo} caracteres.`,
  confirmar: "Declarar siniestro",
  volver: "Volver",
  fallo: "No pudimos declarar el siniestro. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** Grupo «vencidos en devolución» del tablero y del cierre de mes (D-16). */
export const TEXTOS_VENCIDOS_DEVOLUCION = {
  pestana: "Vencidos en devolución",
  tarjeta: "Vencidos en devolución",
  tarjetaCorte: "Vencidos en devolución al corte",
  detalleMulta: "Incluye los envíos en devolución",
  nota: `La multa sigue corriendo hasta que la cuenta recibe la devolución (${POR_CONFIRMAR}).`,
  columnaLote: "Lote",
  vacioTitulo: "No hay envíos vencidos en devolución",
  vacioInstruccion: "Aparecen aquí cuando un envío vencido entra a un lote cerrado.",
} as const;

// --- Rechazos de la API -----------------------------------------------------------------------------------

/** `apps/api/app/modules/devoluciones/errores.py` más los rechazos de otros módulos que llegan por estas rutas. */
const TEXTO_ERROR: Record<string, string> = {
  YA_POR_DEVOLVER: "El envío ya está por devolver. Actualiza la página.",
  NO_DEVOLVIBLE: "El envío no tiene bultos que se puedan devolver.",
  NO_POR_DEVOLVER: "El envío ya no está por devolver: se canceló la devolución o su lote se cerró. Actualiza la página.",
  MOTIVO_REQUERIDO: TEXTOS_DEVOLVER.faltaMotivo,
  MOTIVO_INVALIDO: "El motivo no es válido para este envío. Actualiza la página y elígelo de nuevo.",
  OBSERVACION_REQUERIDA: TEXTOS_DEVOLVER.faltaObservacion,
  LOTE_NO_ENCONTRADO: TEXTOS_LOTE.noEncontrado,
  LOTE_YA_ABIERTO: "Ya hay un lote abierto de esta cuenta.",
  LOTE_NO_ABIERTO: "El lote ya no está abierto. Actualiza la página.",
  LOTE_OCUPADO: "Otra persona está trabajando en este lote. Espera unos segundos y vuelve a intentarlo.",
  LOTE_LLENO: "El lote ya tiene el máximo de bultos. Si algún envío quedó incompleto, quita sus bultos. Después ciérralo y abre otro.",
  LOTE_VACIO: RAZON_CIERRE.VACIO(0),
  LOTE_CAMBIO: "El lote cambió y no se cerró. Quita los bultos marcados y vuelve a cerrar.",
  INTEGRIDAD_LOTE: TEXTOS_CERRADO.huellaNoCoincide,
  LOTE_SIN_ACTA: "El lote no tiene acta.",
  PDF_EN_PROCESO: TEXTOS_CERRADO.pdfEnProceso,
  LOTE_TERMINADO: "El lote ya terminó y no se modifica. Actualiza la página.",
  CUENTA_SIN_DEVOLUCIONES: "La cuenta no tiene envíos por devolver.",
  BULTO_NO_ESTA_EN_LOTE: "El bulto ya no está en este lote. Actualiza la página.",
  SALIDA_NO_PERMITIDA: "No se puede registrar la salida de este lote. Actualiza la página.",
  HORA_SALIDA_INVALIDA: "La hora de salida no es válida: no puede ser anterior al cierre del lote (o a cuando quedó listo para recoger) ni estar en el futuro.",
  LOTE_SIN_SALIDA: "El lote todavía no tiene correo para la cuenta.",
  ARCHIVO_INVALIDO: TEXTOS_RECIBO.archivoInvalido,
  ARCHIVO_DEMASIADO_GRANDE: "El archivo supera el máximo: 512 KB para una foto y 5 MB para un PDF.",
  ACTA_FIRMADA_NO_ENCONTRADA: "Sube el acta firmada antes de confirmar el recibo.",
  FECHA_RECIBO_INVALIDA: "La fecha del recibo no es válida: no puede ser anterior a la salida del lote ni estar en el futuro.",
  RECIBO_NO_PERMITIDO: "No se puede confirmar el recibo de este lote. Actualiza la página.",
  BULTOS_CAMBIARON: "Algunos bultos cambiaron y el recibo no se registró. Revisa la lista.",
  RECIBO_NO_ENCONTRADO: "No encontramos ese recibo.",
  SINIESTRO_NO_PERMITIDO: "El bulto ya no está pendiente en este lote. Actualiza la página.",
  NOTIFICACION_YA_ENVIADA: "El correo ya se envió. Actualiza la página.",
  SIN_DESTINATARIOS: `${TEXTOS_CORREO.sinDestinatarios} Agrégalos en su ficha.`,
  CUENTA_NO_ENCONTRADA: "No encontramos esa cuenta.",
  ENVIO_NO_ENCONTRADO: "No encontramos ese envío.",
  IDEMPOTENCY_KEY_REUTILIZADA:
    "Un intento anterior con otros datos pudo quedar guardado. Revisa la lista antes de repetirlo.",
};

/** Con algún bulto sin escanear, quitar no es la única salida. */
const LOTE_CAMBIO_POR_ESCANEAR =
  "El lote cambió y no se cerró. Escanea los bultos que faltan o quita del lote los demás bultos de esos envíos, quita los que cambiaron y vuelve a cerrar.";

/** Bultos de `extra.bultos` (LOTE_CAMBIO y BULTOS_CAMBIARON); vacío si el rechazo no los trae. */
export function bultosDelRechazo(e: unknown): BultoImpedimento[] {
  const lista = e instanceof ErrorApi ? e.extra?.bultos : undefined;
  return Array.isArray(lista) ? (lista as BultoImpedimento[]) : [];
}

/** El lote abierto de LOTE_YA_ABIERTO, para el enlace «Ir al lote abierto». */
export function loteAbiertoDelRechazo(e: unknown): { id: string; numero: number } | undefined {
  if (!(e instanceof ErrorApi) || e.message !== "LOTE_YA_ABIERTO") return undefined;
  const { lote_id: id, numero } = e.extra ?? {};
  return typeof id === "string" && typeof numero === "number" ? { id, numero } : undefined;
}

/**
 * Texto de un rechazo por su código estable; sin código conocido, lo que dijo la validación de la API (p. ej. un tope),
 * su `detail` o `porDefecto`.
 */
export function textoErrorDevolucion(e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi) {
    if (e.status === 403) return "Tu usuario no puede hacer esta acción.";
    const tope = e.extra?.tope;
    if (e.message === "LOTE_LLENO" && typeof tope === "number") {
      return `El lote ya tiene ${tope} bultos, que es el máximo. Si algún envío quedó incompleto, quita sus bultos. Después ciérralo y abre otro.`;
    }
    if (e.message === "LOTE_CAMBIO" && bultosDelRechazo(e).some((b) => b.razon === "POR_ESCANEAR")) {
      return LOTE_CAMBIO_POR_ESCANEAR;
    }
    const texto = TEXTO_ERROR[e.message] ?? Object.values(e.campos)[0];
    if (texto) return texto;
  }
  return textoError(e, porDefecto);
}
