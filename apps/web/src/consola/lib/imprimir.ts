import type { RespuestaBlob } from "./descargar";
import { errorDe } from "./errores";

// La pestaña nueva lee el blob después de abrirse (el visor de PDF lo pide al cargar): un segundo, como en las
// descargas, puede dejarla en blanco. Un minuto basta para que lo cargue y no deja la URL viva toda la sesión.
export const LIBERAR_PDF_MS = 60_000;

/**
 * Abre la pestaña del PDF en el clic, todavía dentro del gesto del usuario: después de esperar a la API el navegador
 * la bloquea (Safari siempre, Chrome si la API tarda). Sin `noopener` para poder detectar el bloqueo y llevarle el PDF
 * después; se corta `opener` a mano para que la pestaña no alcance la consola. `null` si el navegador no la abrió.
 */
export function abrirVentanaPdf(): Window | null {
  const ventana = window.open("", "_blank") ?? null;
  if (ventana) ventana.opener = null;
  return ventana;
}

/**
 * Lleva a la pestaña abierta en el clic el PDF de una petición `api.POST(..., { parseAs: "blob" })` para que la
 * persona lo imprima con el visor del navegador (D-09). La API decide qué bultos van y qué datos lleva; aquí solo se
 * muestra. Sin datos cierra la pestaña y lanza `ErrorApi` con el código de la API. Si el navegador bloqueó la pestaña
 * devuelve la URL del blob para que la pantalla ofrezca «Abrir PDF» (y la libere ella); si no, `null`.
 */
export async function imprimirPdf(pedido: Promise<RespuestaBlob>, ventana: Window | null): Promise<string | null> {
  const r = await pedido;
  if (!r.data) {
    ventana?.close();
    throw errorDe(r.response, r.error);
  }
  const url = URL.createObjectURL(r.data);
  if (!ventana) return url;
  try {
    ventana.location.href = url;
  } finally {
    setTimeout(() => URL.revokeObjectURL(url), LIBERAR_PDF_MS);
  }
  return null;
}
