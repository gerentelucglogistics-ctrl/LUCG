/**
 * Error de la API: el estado, el título del problema y, si la API lo trae como texto, su `detail` (mensaje
 * pensado para la persona, p. ej. «filtre por fechas»); nunca el cuerpo completo ni el token (T-01.5-14).
 */
export class ErrorApi extends Error {
  readonly status: number;
  readonly detalle?: string;
  /** `extra` estructurado de la API (solo códigos y conteos, p. ej. los bloqueos del cierre); sin interpretar. */
  readonly extra?: Record<string, unknown>;
  /** Mensaje por campo (`reglas.intentos_max` → texto): de un 422 de validación o del `extra.campo` de un error de dominio. */
  readonly campos: Readonly<Record<string, string>>;

  constructor(
    status: number,
    title: string,
    detalle?: string,
    extra?: Record<string, unknown>,
    campos: Record<string, string> = {},
  ) {
    super(title);
    this.name = "ErrorApi";
    this.status = status;
    this.detalle = detalle;
    this.extra = extra;
    this.campos = campos;
  }
}

/** Un 4xx no se arregla reintentando: el cliente no repite esas consultas. */
export function esError4xx(e: unknown): boolean {
  return e instanceof ErrorApi && e.status >= 400 && e.status < 500;
}

/** `loc` de Pydantic sin el prefijo `body`/`query` y con puntos: `["body","reglas","intentos_max"]` → `reglas.intentos_max`. */
function campoDeLoc(loc: unknown): string | undefined {
  if (!Array.isArray(loc)) return undefined;
  const partes = loc.filter((p) => p !== "body" && p !== "query").map(String);
  return partes.length > 0 ? partes.join(".") : undefined;
}

/** Solo `campo → mensaje`: nada más del cuerpo se conserva (T-2.1-62). */
function camposDe(error: unknown, detalle: string | undefined, extra: Record<string, unknown> | undefined): Record<string, string> {
  const campos: Record<string, string> = {};
  if (typeof error === "object" && error !== null && "detail" in error && Array.isArray(error.detail)) {
    for (const item of error.detail) {
      if (typeof item !== "object" || item === null) continue;
      const campo = campoDeLoc((item as { loc?: unknown }).loc);
      const msg = (item as { msg?: unknown }).msg;
      if (campo !== undefined && typeof msg === "string" && !(campo in campos)) campos[campo] = msg;
    }
  } else if (typeof extra?.campo === "string" && detalle !== undefined) {
    campos[extra.campo] = detalle;
  }
  return campos;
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
  return new ErrorApi(respuesta?.status ?? 0, title, detalle, extra, camposDe(error, detalle, extra));
}

/** Falla al preparar la foto en el navegador (no de red ni de la API): se muestra tal cual. */
export const FALLO_FOTO = "No pudimos preparar la foto. Toma otra o elige un archivo JPEG.";

/**
 * Texto de un fallo de escritura con foto: la foto que no se pudo preparar, el `detail` de la API (409, 422) o
 * `porDefecto`. Igual que `textoFallo` de `textos.ts`, sin importarlo para no crear un ciclo entre módulos.
 */
export function textoError(e: unknown, porDefecto: string): string {
  if (e instanceof Error && e.message === FALLO_FOTO) return FALLO_FOTO;
  return e instanceof ErrorApi && e.detalle ? e.detalle : porDefecto;
}

type Respuesta<T> = { data?: T; error?: unknown; response: Response };

/** Los datos de una respuesta de openapi-fetch (no lanza en 4xx/5xx): sin datos lanza `ErrorApi` con lo que dijo la API. */
export function datos<T>(r: Respuesta<T>): T {
  if (!r.data) throw errorDe(r.response, r.error);
  return r.data;
}
