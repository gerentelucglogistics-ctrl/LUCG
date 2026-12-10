// Fotos de daños y sobrantes de la recepción (D-08, D-09): JPEG ≤ 300 KB y lado mayor ≤ 1600 px (skill pwa-offline).
// Se recodifican en canvas, lo que descarta EXIF y ubicación en Chromium; WebKit puede añadir un segmento Exif al
// codificar y se retira aquí (T-2.3-65, mismo criterio que apps/driver/src/cola/fotos.ts, sin marca de agua).
const MAX_BYTES = 300 * 1024;
const LADO_MAX = 1600;
const CALIDADES = [0.8, 0.7, 0.6, 0.5];

/** Quita los segmentos APP1 Exif de un JPEG; la orientación ya está aplicada a los píxeles. */
export function quitarExif(jpeg: ArrayBuffer): ArrayBuffer {
  const b = new Uint8Array(jpeg);
  if (b[0] !== 0xff || b[1] !== 0xd8) return jpeg;
  const partes: Uint8Array[] = [b.subarray(0, 2)];
  let i = 2;
  while (i + 4 <= b.length && b[i] === 0xff) {
    const marcador = b[i + 1];
    if (marcador === 0xda) break; // inicio de los datos de imagen: el resto se copia tal cual
    const fin = i + 2 + ((b[i + 2] << 8) | b[i + 3]);
    const esExif = marcador === 0xe1 && b[i + 4] === 0x45 && b[i + 5] === 0x78 && b[i + 6] === 0x69 && b[i + 7] === 0x66;
    if (!esExif) partes.push(b.subarray(i, fin));
    i = fin;
  }
  partes.push(b.subarray(i));
  const salida = new Uint8Array(partes.reduce((n, p) => n + p.length, 0));
  let o = 0;
  for (const p of partes) {
    salida.set(p, o);
    o += p.length;
  }
  return salida.buffer;
}

function aJpeg(c: HTMLCanvasElement, calidad: number): Promise<Blob> {
  return new Promise((ok, mal) => c.toBlob((b) => (b ? ok(b) : mal(new Error("FOTO_NO_CODIFICADA"))), "image/jpeg", calidad));
}

/** Foto de la cámara o de un archivo → JPEG sin metadatos listo para `useSubirFoto`. */
export async function comprimirFoto(archivo: Blob): Promise<Blob> {
  const bmp = await createImageBitmap(archivo); // aplica la orientación EXIF
  const escala = Math.min(1, LADO_MAX / Math.max(bmp.width, bmp.height));
  const c = document.createElement("canvas");
  c.width = Math.round(bmp.width * escala);
  c.height = Math.round(bmp.height * escala);
  try {
    const ctx = c.getContext("2d");
    if (!ctx) throw new Error("FOTO_SIN_CANVAS");
    ctx.drawImage(bmp, 0, 0, c.width, c.height);
    bmp.close();
    for (const q of CALIDADES) {
      const blob = await aJpeg(c, q);
      if (blob.size <= MAX_BYTES) return new Blob([quitarExif(await blob.arrayBuffer())], { type: "image/jpeg" });
    }
    throw new Error("FOTO_MUY_GRANDE");
  } finally {
    c.width = 0;
    c.height = 0;
  }
}
