import type { components } from "@lucg/api-client";
import { ErrorApi, textoError } from "./errores";
import { fechaCorta, fechaHora } from "./formato";

// Textos del reporte diario (4.2; UI-SPEC, superficies 4 y 5). Solo presentación de los códigos estables de la API (reglas
// 5 y 8): estados, cifras y qué se puede reenviar vienen de la API. Los mapas van tipados con los códigos de la API: un
// código nuevo rompe el tipo; uno que llegue sin estar (API más nueva) da un texto genérico.

type Esquemas = components["schemas"];
export type EstadoReporte = Esquemas["ReporteFilaOut"]["estado"];
export type EstadoReconteo = Esquemas["ReporteFilaOut"]["reconteo"];
export type SituacionDiferencia = Esquemas["Situacion"];
export type TotalReporte = Esquemas["Total"];
export type CorreoReporte = Esquemas["CorreoReporteOut"];

/** Nombre y color del punto de un estado de documento; el texto va siempre en `ink`. */
type Estado = { texto: string; punto: string };
const ESTADO_DESCONOCIDO: Estado = { texto: "Estado desconocido", punto: "bg-muted" };

const movimientos = (n: number) => (n === 1 ? "1 movimiento registrado" : `${n} movimientos registrados`);
const correos = (n: number) => (n === 1 ? "1 correo" : `${n} correos`);

export const ESTADO_REPORTE: Record<EstadoReporte, Estado> = {
  PENDIENTE: { texto: "Pendiente de envío", punto: "bg-estado-info" },
  ENVIADO: { texto: "Enviado", punto: "bg-estado-ok" },
  FALLIDO: { texto: "No se pudo enviar", punto: "bg-estado-error" },
  SIN_CONTENIDO: { texto: "No se envió: sin movimientos ni pendientes", punto: "bg-muted" },
};

export function estadoReporte(codigo: EstadoReporte): Estado {
  return ESTADO_REPORTE[codigo] ?? ESTADO_DESCONOCIDO;
}

const ESTADO_RECONTEO: Record<EstadoReconteo, (diferencias: number) => Estado> = {
  PENDIENTE: () => ({ texto: "Reconteo pendiente", punto: "bg-muted" }),
  COINCIDE: () => ({ texto: "Coincide", punto: "bg-estado-ok" }),
  CON_DIFERENCIAS: (n) => ({ texto: `Con diferencias (${n})`, punto: "bg-estado-error" }),
};

export function estadoReconteo(codigo: EstadoReconteo, diferencias: number): Estado {
  return ESTADO_RECONTEO[codigo]?.(diferencias) ?? ESTADO_DESCONOCIDO;
}

/** Opciones del filtro de la lista: el reconteo sin el número de diferencias. */
export const FILTRO_RECONTEO: Record<EstadoReconteo, string> = {
  PENDIENTE: "Pendiente",
  COINCIDE: "Coincide",
  CON_DIFERENCIAS: "Con diferencias",
};

const SITUACION: Record<SituacionDiferencia, string> = {
  SOLO_REPORTE: "Solo en el reporte",
  SOLO_RECONTEO: "Solo en el reconteo",
  NO_DERIVABLE: "No se pudo leer su historia",
};

export function textoSituacion(situacion: SituacionDiferencia): string {
  return SITUACION[situacion] ?? "Diferencia sin clasificar";
}

const TOTAL: Record<TotalReporte, string> = {
  RECIBIDOS: "Recibidos",
  ENTREGADOS: "Entregados",
  CON_NOVEDAD: "Con novedad",
  DEVUELTOS: "Devueltos",
  PENDIENTES: "Pendientes",
};

/** El total en que difiere; `null` (historia ilegible, ADR-036) se muestra como «—». */
export function textoTotal(total: TotalReporte | null): string {
  return (total && TOTAL[total]) ?? "—";
}

export const TEXTOS_REPORTES = {
  titulo: "Reporte diario",
  descripcion: "Lo que recibió cada cuenta por correo. Sale cada día hacia las 7:00 y cubre el día anterior.",
  faltaTelefono: "Falta el teléfono de coordinación de LUCG. Los reportes salen sin él.",
  filtroCuenta: "Cuenta",
  filtroEstado: "Estado",
  filtroReconteo: "Reconteo",
  limpiar: "Limpiar filtros",
  cuentaSinReportes: "Cuenta sin reportes",
  etiquetaTabla: "Reportes diarios",
  queCargar: "los reportes diarios",
  columnas: {
    dia: "Día",
    cuenta: "Cuenta",
    estado: "Estado",
    reconteo: "Reconteo",
    entregados: "Entregados",
    conNovedad: "Con novedad",
    pendientes: "Pendientes",
    enviado: "Enviado el",
  },
  datosIncompletos: "Datos incompletos",
  vacioTitulo: "Aún no hay reportes diarios",
  vacioInstruccion:
    "Actívalo en el contrato de la cuenta. El primero sale a la mañana siguiente del primer día de vigencia.",
  irACuentas: "Ir a cuentas",
  vacioFiltrosTitulo: "Ningún reporte coincide",
  vacioFiltrosInstruccion: "Cambia o limpia los filtros.",
} as const;

const SIN_CONTENIDO = "Ese día no hubo movimientos ni quedaron pendientes. No se envió correo.";
const SIN_DESTINATARIOS = "La cuenta no tiene a quién enviarle el correo.";
// Las dos pantallas de la fase descargan y comprueban huella.
export const HUELLA_NO_COINCIDE = "El documento no coincide con su huella. Avisa a soporte.";
export const FALLO_DESCARGA = "No pudimos descargar el archivo. Inténtalo de nuevo.";

export const TEXTOS_DETALLE_REPORTE = {
  volver: "Volver al reporte diario",
  /** `dia` es la fecha de calendario `AAAA-MM-DD`. */
  titulo: (dia: string) => `Reporte diario · ${fechaCorta(dia)}`,
  queCargar: "el reporte",
  noEncontrado: "No encontramos ese reporte.",
  descargar: "Descargar Excel",
  pestanaBloqueada: "El navegador no abrió la pestaña del Excel.",
  abrirExcel: "Abrir Excel",
  reenviar: "Reenviar correo",
  cifras: {
    recibidos: "Recibidos",
    entregados: "Entregados",
    con_novedad: "Con novedad",
    devueltos: "Devueltos",
    pendientes: "Pendientes",
    vencidos: "Vencidos",
  },
  /** La parte en cero no sale; con las dos en cero, texto vacío. */
  registradosDespues: (registrados: number, correcciones: number) =>
    [
      registrados > 0 ? `${movimientos(registrados)} después` : "",
      correcciones > 0 ? (correcciones === 1 ? "1 corrección" : `${correcciones} correcciones`) : "",
    ]
      .filter(Boolean)
      .join(" · "),
  reconteoTitulo: "Reconteo",
  coincide: "El reconteo desde los eventos coincide con el reporte.",
  conDiferencias: (n: number) =>
    `El reconteo encontró ${n === 1 ? "1 diferencia" : `${n} diferencias`}. El reporte enviado no cambia.`,
  reconteoPendiente: "El reconteo aún no ha terminado.",
  tablaDiferencias: "Diferencias del reconteo",
  columnas: { guia: "Guía", total: "Total", situacion: "Situación" },
  correoTitulo: "Correo",
  agregarCorreos: "Agregar correos en la ficha de la cuenta",
  quedoFijo: (emitidoEn: string) =>
    `El reporte quedó fijo el ${fechaHora(emitidoEn)}. No cambia aunque se registre algo después.`,
  sinContenido: SIN_CONTENIDO,
  huellaNoCoincide: HUELLA_NO_COINCIDE,
  volverDialogo: "Volver",
  confirmarReenvio: (dia: string, cuenta: string) =>
    `El mismo reporte del ${fechaCorta(dia)} sale otra vez a los correos actuales de ${cuenta}.`,
  reenvioEnCurso: "Reenvío en curso. El estado se actualiza cuando salga el correo.",
  falloReenvio: "No pudimos reenviar el correo. Revisa la conexión e inténtalo de nuevo.",
  falloDescarga: FALLO_DESCARGA,
} as const;

/**
 * La línea de un envío del correo. `todos` son los envíos del reporte: un reenvío que falla dice cuándo salió el
 * primero. `error` marca las que van en un aviso de error.
 */
export function textoCorreo(correo: CorreoReporte, todos: readonly CorreoReporte[]): { texto: string; error: boolean } {
  const linea = (texto: string, error = false) => ({ texto, error });
  if (correo.estado === "PENDIENTE") {
    return linea(correo.es_reenvio ? "El reenvío está pendiente de envío." : "El correo está pendiente de envío.");
  }
  if (correo.estado === "ENVIADA") {
    const cuando = correo.enviada_en ? ` el ${fechaHora(correo.enviada_en)}` : "";
    return linea(`${correo.es_reenvio ? "Reenviado" : "Enviado"}${cuando} a ${correos(correo.destinatarios)}.`);
  }
  // Las horas vienen en UTC y con el mismo formato: el orden de texto es el cronológico.
  const primero = todos.flatMap((c) => (c.estado === "ENVIADA" && c.enviada_en ? [c.enviada_en] : [])).sort()[0];
  if (correo.es_reenvio && primero) {
    return linea(`No se pudo reenviar el correo. El envío del ${fechaHora(primero)} sí salió.`, true);
  }
  if (correo.sin_destinatarios) return linea(SIN_DESTINATARIOS, true);
  return linea("No se pudo enviar el correo. El servicio de correo no respondió después de varios intentos.", true);
}

/** `apps/api/app/modules/reportes/errores.py` más los rechazos de otros módulos que llegan por estas rutas. */
const TEXTO_ERROR: Record<string, string> = {
  REPORTE_NO_ENCONTRADO: TEXTOS_DETALLE_REPORTE.noEncontrado,
  REPORTE_SIN_CONTENIDO: SIN_CONTENIDO,
  EXCEL_EN_PROCESO: "El Excel del reporte todavía se está generando. Inténtalo en unos segundos.",
  SIN_DESTINATARIOS,
  INTEGRIDAD_REPORTE: HUELLA_NO_COINCIDE,
};

/** Texto de un rechazo por su código estable; sin código conocido, el `detail` de la API o `porDefecto`. */
export function textoRechazo(mapa: Record<string, string>, e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi) {
    if (e.status === 403) return "Tu usuario no puede hacer esta acción.";
    const texto = mapa[e.message];
    if (texto) return texto;
  }
  return textoError(e, porDefecto);
}

export function textoErrorReporte(e: unknown, porDefecto: string): string {
  return textoRechazo(TEXTO_ERROR, e, porDefecto);
}
