// Compresión de fotos en el teléfono (D-12): JPEG ≤300 KB, lado mayor ≤1600 px, marca de agua con guía y hora.
// Se recodifica en canvas, así que el JPEG resultante no conserva EXIF (T-00.3-28). Solo image/jpeg:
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
      if (blob.size <= MAX_BYTES) return await blob.arrayBuffer();
    }
    throw new Error("FOTO_MUY_GRANDE");
  } finally {
    c.width = 0;
    c.height = 0;
  }
}
