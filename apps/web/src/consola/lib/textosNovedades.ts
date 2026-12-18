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
  filtroAgotados: "Solo agotados",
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
  ENVIO_NO_ENCONTRADO: "No encontramos ese envío.",
  IDEMPOTENCY_KEY_REUTILIZADA:
    "Un intento anterior con otros datos pudo quedar guardado. Cierra el diálogo y revisa la lista antes de repetirlo.",
};

/** Texto de un rechazo de una decisión; sin código conocido, el `detail` de la API o `porDefecto`. */
export function textoErrorNovedades(e: unknown, porDefecto: string = TEXTOS_NOVEDADES.falloGenerico): string {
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
 * Nombre de respaldo de las causas del catálogo (`app.causas_novedad`, 0005) para quien no ve la prueba: el evento solo
 * trae el código y la consola no tiene ruta del catálogo. Cuando la API da `causa_nombre`, ese gana (regla 8).
 */
const CAUSA_RESPALDO: Record<string, string> = {
  AUSENTE: "Destinatario ausente",
  NO_CONTACTABLE: "No contactable",
  RECHAZADO: "Rechazado",
  DIRECCION_INCORRECTA: "Dirección incorrecta",
  ZONA_RIESGO: "Zona peligrosa",
  CLIMA: "Condiciones naturales",
  DANO: "Bulto dañado",
  REPROGRAMADO_DESTINATARIO: "Reprogramado por el destinatario",
  OTRO: "Otras novedades",
};

/** Nombre de la causa: el de la API si lo dio, si no el de respaldo, si no el código tal cual. */
export function textoCausa(codigo: string, nombre?: string | null): string {
  return nombre ?? CAUSA_RESPALDO[codigo] ?? codigo;
}
