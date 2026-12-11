import { errorDe } from "./errores";

export type RespuestaBlob = { data?: Blob; error?: unknown; response: Response };

// Solo letras, números, punto, guion y guion bajo: el nombre lo da la API, pero el archivo se nombra en el navegador.
const NOMBRE_SEGURO = /^[\w.-]+$/;

const LIBERAR_URL_MS = 1000;

function nombreDe(cabecera: string | null): string | undefined {
  const nombre = cabecera?.match(/filename="?([^";]+)"?/)?.[1];
  return nombre && NOMBRE_SEGURO.test(nombre) ? nombre : undefined;
}

/**
 * Descarga el blob de una petición `api.GET(..., { parseAs: "blob" })`: crea un enlace temporal, lo adjunta al documento
 * (Firefox ignora el clic de un enlace suelto) y libera la URL un poco después, cuando el navegador ya empezó a leerla.
 * Sin datos lanza `ErrorApi` (con el `detail` de la API en un 422); el nombre sale de `Content-Disposition`.
 */
export async function descargar(pedido: Promise<RespuestaBlob>, nombreFijo: string): Promise<void> {
  const r = await pedido;
  if (!r.data) throw errorDe(r.response, r.error);
  const url = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = url;
  a.download = nombreDe(r.response.headers.get("Content-Disposition")) ?? nombreFijo;
  document.body.append(a);
  try {
    a.click();
  } finally {
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), LIBERAR_URL_MS);
  }
}
