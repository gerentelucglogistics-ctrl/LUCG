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
