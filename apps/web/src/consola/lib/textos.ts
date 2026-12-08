import { ErrorApi } from "./errores";

// Textos y clases que repiten varias pantallas de la consola (solo presentación, regla 5).
export const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
export const SIN_ACCIONES = "Las acciones no están disponibles sin conexión.";
export const SIN_DESCARGA = "La descarga no está disponible sin conexión.";
export const POR_CONFIRMAR = "por confirmar: gerencia";
/** Valor del selector que significa «sin filtro». */
export const TODOS = "todos";
export const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/** Los errores de la API (409, 422) traen su `detail` pensado para la persona; sin él se usa `porDefecto`. */
export function textoFallo(e: unknown, porDefecto: string): string {
  return e instanceof ErrorApi && e.detalle ? e.detalle : porDefecto;
}

const FALLO_USUARIO: Record<string, string> = {
  CORREO_NO_ENVIADO: "No se pudo enviar el correo de invitación. Revisa la configuración de correo e inténtalo de nuevo.",
  INVITACION_NO_CONFIGURADA: "La invitación por correo aún no está configurada. Avisa a soporte.",
  USUARIO_NO_INVITABLE: "Ese correo no se puede invitar.",
  FICHA_REPARTIDOR_OCUPADA: "Esa ficha de repartidor ya tiene un usuario. Elige otra o crea una ficha nueva.",
  ULTIMO_SUPERADMINISTRADOR: "Debe quedar al menos un superadministrador activo.",
};

/** Texto de un fallo al invitar o cambiar un usuario: el código estable de la API (`title`) decide el mensaje; nunca se repite el correo. */
export function textoFalloUsuario(e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi && FALLO_USUARIO[e.message]) return FALLO_USUARIO[e.message]!;
  return textoFallo(e, porDefecto);
}
