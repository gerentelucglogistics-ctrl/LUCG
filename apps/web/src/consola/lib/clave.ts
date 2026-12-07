/** Hex de SHA-256 sobre bytes. */
async function sha256Hex(bytes: BufferSource): Promise<string> {
  const resumen = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(resumen), (b) => b.toString(16).padStart(2, "0")).join("");
}

/** FileReader existe en todos los navegadores y en jsdom (donde Blob.arrayBuffer no está). */
function leerBytes(archivo: Blob): Promise<ArrayBuffer> {
  return new Promise((resolver, rechazar) => {
    const lector = new FileReader();
    lector.onload = () => resolver(lector.result as ArrayBuffer);
    lector.onerror = () => rechazar(lector.error);
    lector.readAsArrayBuffer(archivo);
  });
}

/**
 * Idempotency-Key de la carga: sha256(hex(sha256(archivo)) + "\n" + cuenta). Es la misma convención de
 * scripts/importar-dev.sh (`(sha256 <archivo; printf cuenta) | sha256`, donde `cut` agrega el salto de línea al hex):
 * el mismo archivo y la misma cuenta dan la misma clave desde la consola y desde el CLI (regla 4).
 * Nunca es aleatoria: reenviar el mismo archivo recupera una importación atascada.
 */
export async function claveImportacion(archivo: File, cuentaId: string): Promise<string> {
  const hash = await sha256Hex(await leerBytes(archivo));
  return sha256Hex(new TextEncoder().encode(`${hash}\n${cuentaId}`));
}
