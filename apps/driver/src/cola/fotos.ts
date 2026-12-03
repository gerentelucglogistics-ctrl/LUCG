// Compresión de fotos en el teléfono (D-12): JPEG ≤300 KB, lado mayor ≤1600 px, marca de agua con guía y hora.
// Se recodifica en canvas y se retira cualquier segmento Exif que el navegador agregue (WebKit; T-00.3-28). Solo image/jpeg:
// Safari no codifica WebP en toBlob y el PNG rompería el límite.
const MAX_BYTES = 307200;
const LADO_MAX = 1600;
const CALIDADES = [0.8, 0.7, 0.6, 0.5];

const formato = new Intl.DateTimeFormat("es-CO", {
  timeZone: "America/Bogota",
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

/** `${envio_ref} · d MMM yyyy, HH:mm` en America/Bogota. */
export function textoMarca(envio_ref: string, fecha: Date): string {
  const p = Object.fromEntries(formato.formatToParts(fecha).map((x) => [x.type, x.value]));
  const mes = String(p.month).replace(".", "");
  return `${envio_ref} · ${p.day} ${mes} ${p.year}, ${p.hour}:${p.minute}`;
}

/**
 * Quita los segmentos APP1 Exif de un JPEG. Chromium no los escribe al recodificar en canvas, pero WebKit sí
 * (T-00.3-28, D-12): la foto no debe llevar metadatos. La orientación ya está aplicada a los píxeles.
 */
export function quitarExif(jpeg: ArrayBuffer): ArrayBuffer {
  const b = new Uint8Array(jpeg);
  if (b[0] !== 0xff || b[1] !== 0xd8) return jpeg;
  const partes: Uint8Array[] = [b.subarray(0, 2)];
  let i = 2;
  while (i + 4 <= b.length && b[i] === 0xff) {
    const marcador = b[i + 1];
    if (marcador === 0xda) break; // inicio de datos de imagen: el resto se copia tal cual
    const largo = (b[i + 2] << 8) | b[i + 3];
    const fin = i + 2 + largo;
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

export async function comprimir(archivo: Blob, marca: string): Promise<ArrayBuffer> {
  const bmp = await createImageBitmap(archivo); // imageOrientation por defecto "from-image": aplica EXIF
  const escala = Math.min(1, LADO_MAX / Math.max(bmp.width, bmp.height));
  const w = Math.round(bmp.width * escala);
  const h = Math.round(bmp.height * escala);
  const c = document.createElement("canvas");
  c.width = w;
  c.height = h;
  try {
    const ctx = c.getContext("2d");
    if (!ctx) throw new Error("FOTO_SIN_CANVAS");
    ctx.drawImage(bmp, 0, 0, w, h);
    bmp.close();
    const franja = Math.max(24, Math.round(h * 0.05));
    ctx.fillStyle = "rgb(11 23 51 / 0.6)";
    ctx.fillRect(0, h - franja, w, franja);
    ctx.fillStyle = "#fff";
    ctx.font = `${Math.round(franja * 0.55)}px sans-serif`;
    ctx.textBaseline = "middle";
    ctx.fillText(marca, Math.round(franja * 0.4), h - franja / 2, w - franja * 0.8);
    for (const q of CALIDADES) {
      const blob = await aJpeg(c, q);
      if (blob.size <= MAX_BYTES) return quitarExif(await blob.arrayBuffer());
    }
    throw new Error("FOTO_MUY_GRANDE");
  } finally {
    c.width = 0;
    c.height = 0;
  }
}
