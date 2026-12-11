import type { RespuestaBlob } from "./descargar";
import { errorDe } from "./errores";

// La pestaña nueva lee el blob después de abrirse (el visor de PDF lo pide al cargar): un segundo, como en las
// descargas, puede dejarla en blanco. Un minuto basta para que lo cargue y no deja la URL viva toda la sesión.
export const LIBERAR_PDF_MS = 60_000;

/**
 * Abre en una pestaña nueva el PDF de una petición `api.POST(..., { parseAs: "blob" })` para que la persona lo imprima
 * con el visor del navegador (D-09). La API decide qué bultos van y qué datos lleva; aquí solo se muestra. Sin datos
 * lanza `ErrorApi` con el código de la API. La URL se libera después y no lleva nombre de archivo con datos.
 */
export async function imprimirPdf(pedido: Promise<RespuestaBlob>): Promise<void> {
  const r = await pedido;
  if (!r.data) throw errorDe(r.response, r.error);
  const url = URL.createObjectURL(r.data);
  try {
    window.open(url, "_blank", "noopener");
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), LIBERAR_PDF_MS);
  }
}
