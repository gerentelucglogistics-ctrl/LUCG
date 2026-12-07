/** Error de la API: solo el estado y el título del problema; nunca el cuerpo ni el token (T-01.5-14). */
export class ErrorApi extends Error {
  readonly status: number;

  constructor(status: number, title: string) {
    super(title);
    this.name = "ErrorApi";
    this.status = status;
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
  return new ErrorApi(respuesta?.status ?? 0, title);
}
