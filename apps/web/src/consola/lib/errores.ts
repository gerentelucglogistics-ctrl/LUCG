/**
 * Error de la API: el estado, el título del problema y, si la API lo trae como texto, su `detail` (mensaje
 * pensado para la persona, p. ej. «filtre por fechas»); nunca el cuerpo completo ni el token (T-01.5-14).
 */
export class ErrorApi extends Error {
  readonly status: number;
  readonly detalle?: string;
  /** `extra` estructurado de la API (solo códigos y conteos, p. ej. los bloqueos del cierre); sin interpretar. */
  readonly extra?: Record<string, unknown>;

  constructor(status: number, title: string, detalle?: string, extra?: Record<string, unknown>) {
    super(title);
    this.name = "ErrorApi";
    this.status = status;
    this.detalle = detalle;
    this.extra = extra;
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
  const extra =
    typeof error === "object" && error !== null && "extra" in error && typeof error.extra === "object" && error.extra !== null
      ? (error.extra as Record<string, unknown>)
      : undefined;
  return new ErrorApi(respuesta?.status ?? 0, title, detalle, extra);
}

type Respuesta<T> = { data?: T; error?: unknown; response: Response };

/** Los datos de una respuesta de openapi-fetch (no lanza en 4xx/5xx): sin datos lanza `ErrorApi` con lo que dijo la API. */
export function datos<T>(r: Respuesta<T>): T {
  if (!r.data) throw errorDe(r.response, r.error);
  return r.data;
}
