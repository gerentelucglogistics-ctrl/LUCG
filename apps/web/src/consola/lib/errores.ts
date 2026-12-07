/**
 * Error de la API: el estado, el título del problema y, si la API lo trae como texto, su `detail` (mensaje
 * pensado para la persona, p. ej. «filtre por fechas»); nunca el cuerpo completo ni el token (T-01.5-14).
 */
export class ErrorApi extends Error {
  readonly status: number;
  readonly detalle?: string;

  constructor(status: number, title: string, detalle?: string) {
    super(title);
    this.name = "ErrorApi";
    this.status = status;
    this.detalle = detalle;
  }
}

/** Un 4xx no se arregla reintentando: el cliente no repite esas consultas. */
export function esError4xx(e: unknown): boolean {
  return e instanceof ErrorApi && e.status >= 400 && e.status < 500;
}

/** Convierte la respuesta de openapi-fetch en un ErrorApi sin copiar el cuerpo. */
export function errorDe(respuesta: Response | undefined, error: unknown): ErrorApi {
  const title =
    typeof error === "object" && error !== null && "title" in error && typeof error.title === "string"
      ? error.title
      : "ERROR_API";
  const detalle =
    typeof error === "object" && error !== null && "detail" in error && typeof error.detail === "string"
      ? error.detail
      : undefined;
  return new ErrorApi(respuesta?.status ?? 0, title, detalle);
}
