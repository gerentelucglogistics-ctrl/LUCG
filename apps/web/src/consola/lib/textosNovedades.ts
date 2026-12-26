import type { DecisionNovedad } from "./consultas";
import { ErrorApi, textoError } from "./errores";
import { fechaCorta } from "./formato";

// Textos de la lista «Novedades» y de la prueba de la novedad (3.4, D-02, D-06, D-08, D-15). Solo presentación de los
// códigos estables de la API (reglas 5 y 8): agotado, ventana, intentos y si la decisión procede los decide la API.

export const TEXTOS_NOVEDADES = {
  titulo: "Novedades",
  descripcion:
    "Envíos con novedad, reprogramados o devueltos a bodega, con sus intentos de entrega. Decide aquí los que agotaron sus intentos.",
  etiquetaTabla: "Novedades",
  queCargar: "las novedades",
  vacioTitulo: "No hay novedades.",
  vacioInstruccion: "Las novedades del repartidor aparecen aquí cuando suben.",
  vacioFiltrosTitulo: "Ninguna novedad coincide",
  vacioFiltrosInstruccion: "Cambia o limpia los filtros.",
  filtroEstado: "Estado",
  filtroCuenta: "Cuenta",
  todas: "Todas",
  filtroIntentos: "Intentos",
  /** `agotados=si` y `agotados=no` en la URL; sin él, todos. */
  opcionesIntentos: { todos: "Todos", si: "Agotados", no: "Con intentos" },
  filtroSinDecidir: "Solo sin decidir",
  limpiar: "Limpiar filtros",
  insigniaAgotado: "Intentos agotados",
  sinCausa: "Sin causa",
  vacio: "—",
  columnas: {
    guia: "Guía",
    cuenta: "Cuenta",
    causa: "Causa",
    intentos: "Intentos",
    ventana: "Ventana",
    fechaAcordada: "Fecha acordada",
    repartidor: "Repartidor",
    estado: "Estado",
    acciones: "Acciones",
  },
  acciones: {
    REINTENTAR: "Reintentar",
    INTENTO_EXTRA: "Autorizar intento extra",
    REPROGRAMAR: "Reprogramar",
  } satisfies Record<DecisionNovedad, string>,
  exito: {
    REINTENTAR: (guia: string) => `El envío ${guia} quedó disponible para asignar.`,
    INTENTO_EXTRA: (guia: string) => `Intento extra autorizado para el envío ${guia}.`,
    REPROGRAMAR: (guia: string) => `El envío ${guia} quedó reprogramado.`,
  } satisfies Record<DecisionNovedad, (guia: string) => string>,
  dialogos: {
    reintentarDescripcion: (guia: string) =>
      `El envío ${guia} vuelve a quedar disponible para asignarlo a una hoja de ruta.`,
    extraDescripcion: (guia: string) =>
      `El envío ${guia} agotó sus intentos. Con el intento extra se puede asignar de nuevo a una hoja de ruta.`,
    reprogramarDescripcion: (guia: string) => `Fecha acordada con el destinatario para el envío ${guia}.`,
    motivo: "Motivo",
    motivoAyuda: "Queda en la historia del envío. Máximo 500 caracteres.",
    motivoFalta: "Escribe el motivo del intento extra.",
    fecha: "Fecha acordada",
    fechaAyuda: "Entre hoy y los próximos 7 días.",
    /** `reprogramar_hasta` null (D-15, ADR-034 §11): no queda día posible; decide el coordinador. */
    sinFechaPosible: "No queda fecha dentro de la ventana; autoriza un intento extra o devuelve.",
  },
  sinRed: "Las decisiones sobre novedades necesitan conexión.",
  falloGenerico: "No pudimos registrar la decisión. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** Filtro de estado de la lista: los mismos códigos que acepta `GET /novedades?estado=`. */
export const ESTADOS_NOVEDAD = ["CON_NOVEDAD", "REPROGRAMADO", "DEVUELTO_BODEGA"] as const;

/** `Vence el 19 dic 2026`: la fecha la calcula la API. */
export function textoVentana(vence: string): string {
  return `Vence el ${fechaCorta(vence)}`;
}

/** Rechazos de `POST /novedades/decisiones` por su código estable (`title`). */
const TEXTO_ERROR: Record<string, string> = {
  INTENTOS_AGOTADOS: "El envío agotó sus intentos: autoriza un intento extra antes de reintentar o reprogramar.",
  NO_REINTENTABLE: "El envío sigue con el repartidor: se decide cuando vuelva a bodega.",
  SIN_NOVEDAD: "El envío ya no tiene una novedad que decidir. Revisa la lista.",
  FECHA_ACORDADA_INVALIDA: "La fecha acordada debe estar entre hoy y los próximos 7 días.",
  FECHA_FUERA_DE_VENTANA: "La fecha acordada queda fuera de la ventana de intentos del envío. Elige una fecha más cercana.",
  NO_AGOTADO: "El envío todavía tiene intentos: el intento extra solo se autoriza cuando los agota. Revisa la lista.",
  ENVIO_NO_ENCONTRADO: "No encontramos ese envío.",
  POR_DEVOLVER: "El envío está por devolver: cancela la devolución antes de decidir.",
  IDEMPOTENCY_KEY_REUTILIZADA:
    "Un intento anterior con otros datos pudo quedar guardado. Cierra el diálogo y revisa la lista antes de repetirlo.",
};

/** Último día de la ventana que manda la API con FECHA_FUERA_DE_VENTANA (`extra.ventana_vence`, YYYY-MM-DD), si lo trae. */
export function ventanaDelRechazo(e: unknown): string | undefined {
  if (!(e instanceof ErrorApi) || e.message !== "FECHA_FUERA_DE_VENTANA") return undefined;
  const vence = e.extra?.ventana_vence;
  return typeof vence === "string" && /^\d{4}-\d{2}-\d{2}$/.test(vence) ? vence : undefined;
}

/** Texto de un rechazo de una decisión; sin código conocido, el `detail` de la API o `porDefecto`. */
export function textoErrorNovedades(e: unknown, porDefecto: string = TEXTOS_NOVEDADES.falloGenerico): string {
  const vence = ventanaDelRechazo(e);
  if (vence) return `La fecha acordada queda fuera de la ventana de intentos, que vence el ${fechaCorta(vence)}. Elige una fecha hasta ese día.`;
  if (e instanceof ErrorApi && TEXTO_ERROR[e.message]) return TEXTO_ERROR[e.message]!;
  return textoError(e, porDefecto);
}

/** `1 de 3`: los dos números los cuenta la API. */
export function textoIntentos(usados: number, maximo: number): string {
  return `${usados} de ${maximo}`;
}

/** Fotos de la novedad que el teléfono aún no sube. */
export function textoFotosPendientes(n: number): string {
  return n === 1 ? "Falta 1 foto por subir" : `Faltan ${n} fotos por subir`;
}

/**
 * Nombre de la causa: el que da la API (catálogo vigente, regla 8); si no lo dio, el código tal cual. La consola no
 * guarda copia del catálogo (regla 5, WR-06 de la revisión de 3.4).
 */
export function textoCausa(codigo: string, nombre?: string | null): string {
  return nombre ?? codigo;
}
