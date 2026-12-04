// Fixtures sintéticos para e2e (plan 00.3-08). Desde la raíz: node e2e/fixtures/generar-fixtures.mjs
// Genera codigo128.png, qr.png, codigo128.y4m (cámara falsa de Chromium) y foto-exif6.jpg (JPEG con EXIF Orientation=6).
// Sin dependencias nuevas: zxing-wasm viene de @lucg/driver (pnpm no lo eleva a la raíz) y Playwright de la raíz.
import { createRequire } from "node:module";
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const requerir = createRequire(new URL("../../apps/driver/package.json", import.meta.url));
const { setZXingModuleOverrides: ajustarEscritor, writeBarcodeToImageFile } = requerir("zxing-wasm/writer");
const { setZXingModuleOverrides: ajustarLector, readBarcodesFromImageData } = requerir("zxing-wasm/reader");
// El wasm se lee del disco (wasmBinary: en Node el fetch de rutas locales no existe), nunca de jsDelivr.
ajustarEscritor({ locateFile: (archivo) => requerir.resolve("zxing-wasm/writer/" + archivo), wasmBinary: readFileSync(requerir.resolve("zxing-wasm/writer/zxing_writer.wasm")) });
ajustarLector({ locateFile: (archivo) => requerir.resolve("zxing-wasm/reader/" + archivo), wasmBinary: readFileSync(requerir.resolve("zxing-wasm/reader/zxing_reader.wasm")) });

const aqui = (nombre) => fileURLToPath(new URL(nombre, import.meta.url));
const ANCHO = 640;
const ALTO = 480;

async function codigo(texto, formato, escala) {
  const r = await writeBarcodeToImageFile(texto, { format: formato, scale: escala, withQuietZones: true });
  if (r.error) throw new Error(`zxing writer: ${r.error}`);
  return Buffer.from(await r.image.arrayBuffer());
}

const png128 = await codigo("LUCG-PRUEBA-01-1", "Code128", 3);
const pngQr = await codigo("LUCG-PRUEBA-02-1", "QRCode", 6);
writeFileSync(aqui("codigo128.png"), png128);
writeFileSync(aqui("qr.png"), pngQr);

const navegador = await chromium.launch();
try {
  const page = await navegador.newPage();

  // (b) cuadro 640x480 con el código centrado sobre blanco -> RGBA
  const rgba = await page.evaluate(
    async ([b64, w, h]) => {
      const img = new Image();
      img.src = "data:image/png;base64," + b64;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = w;
      c.height = h;
      const ctx = c.getContext("2d");
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, w, h);
      const esc = Math.min((w * 0.8) / img.width, (h * 0.8) / img.height);
      const dw = Math.round(img.width * esc);
      const dh = Math.round(img.height * esc);
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(img, Math.round((w - dw) / 2), Math.round((h - dh) / 2), dw, dh);
      return Array.from(ctx.getImageData(0, 0, w, h).data);
    },
    [png128.toString("base64"), ANCHO, ALTO],
  );
  const datos = Uint8ClampedArray.from(rgba);

  // Comprobación: el cuadro decodifica a la guía esperada.
  const lectura = await readBarcodesFromImageData({ data: datos, width: ANCHO, height: ALTO, colorSpace: "srgb" }, { formats: ["Code128"] });
  if (lectura[0]?.text !== "LUCG-PRUEBA-01-1") throw new Error("codigo128 no decodifica: " + JSON.stringify(lectura.map((x) => x.text)));
  console.log("codigo128 decodifica:", lectura[0].text);

  // RGBA -> I420 (BT.601, rango completo "420jpeg")
  const Y = Buffer.alloc(ANCHO * ALTO);
  const U = Buffer.alloc((ANCHO / 2) * (ALTO / 2));
  const V = Buffer.alloc((ANCHO / 2) * (ALTO / 2));
  const acota = (x) => Math.max(0, Math.min(255, Math.round(x)));
  for (let y = 0; y < ALTO; y++) {
    for (let x = 0; x < ANCHO; x++) {
      const i = (y * ANCHO + x) * 4;
      const [r, g, b] = [datos[i], datos[i + 1], datos[i + 2]];
      Y[y * ANCHO + x] = acota(0.299 * r + 0.587 * g + 0.114 * b);
    }
  }
  for (let y = 0; y < ALTO / 2; y++) {
    for (let x = 0; x < ANCHO / 2; x++) {
      let r = 0, g = 0, b = 0;
      for (const [dy, dx] of [[0, 0], [0, 1], [1, 0], [1, 1]]) {
        const i = ((y * 2 + dy) * ANCHO + (x * 2 + dx)) * 4;
        r += datos[i]; g += datos[i + 1]; b += datos[i + 2];
      }
      r /= 4; g /= 4; b /= 4;
      U[y * (ANCHO / 2) + x] = acota(128 - 0.168736 * r - 0.331264 * g + 0.5 * b);
      V[y * (ANCHO / 2) + x] = acota(128 + 0.5 * r - 0.418688 * g - 0.081312 * b);
    }
  }
  const partes = [Buffer.from(`YUV4MPEG2 W${ANCHO} H${ALTO} F15:1 Ip A1:1 C420jpeg\n`)];
  for (let n = 0; n < 5; n++) partes.push(Buffer.from("FRAME\n"), Y, U, V);
  writeFileSync(aqui("codigo128.y4m"), Buffer.concat(partes));

  // (c) JPEG apaisado 2400x1600 de formas geométricas (sin personas ni texto) + APP1 Exif con Orientation=6
  const jpegB64 = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 2400;
    c.height = 1600;
    const ctx = c.getContext("2d");
    let semilla = 12345;
    const azar = () => ((semilla = (semilla * 1664525 + 1013904223) >>> 0) / 4294967296);
    ctx.fillStyle = "#e8edf5";
    ctx.fillRect(0, 0, 2400, 1600);
    for (let i = 0; i < 2500; i++) {
      ctx.fillStyle = `hsl(${Math.round(azar() * 360)} ${40 + Math.round(azar() * 50)}% ${25 + Math.round(azar() * 55)}%)`;
      const x = azar() * 2400, y = azar() * 1600, t = 10 + azar() * 160;
      ctx.beginPath();
      if (azar() < 0.5) ctx.rect(x, y, t, t * (0.4 + azar()));
      else ctx.arc(x, y, t / 2, 0, Math.PI * 2);
      ctx.fill();
    }
    const px = ctx.getImageData(0, 0, 2400, 1600);
    for (let i = 0; i < px.data.length; i += 4) {
      const r = (azar() - 0.5) * 24;
      px.data[i] += r; px.data[i + 1] += r; px.data[i + 2] += r;
    }
    ctx.putImageData(px, 0, 0);
    return c.toDataURL("image/jpeg", 0.7).split(",")[1];
  });
  const jpeg = Buffer.from(jpegB64, "base64");
  const tiff = Buffer.concat([
    Buffer.from("MM\0*\0\0\0\x08", "latin1"), // cabecera TIFF big-endian, IFD0 en el desplazamiento 8
    Buffer.from([0x00, 0x01]), // una entrada
    Buffer.from([0x01, 0x12, 0x00, 0x03, 0x00, 0x00, 0x00, 0x01, 0x00, 0x06, 0x00, 0x00]), // Orientation (SHORT) = 6
    Buffer.from([0x00, 0x00, 0x00, 0x00]), // sin más IFD
  ]);
  const cuerpo = Buffer.concat([Buffer.from("Exif\0\0", "latin1"), tiff]);
  const app1 = Buffer.concat([Buffer.from([0xff, 0xe1, (cuerpo.length + 2) >> 8, (cuerpo.length + 2) & 0xff]), cuerpo]);
  if (jpeg[0] !== 0xff || jpeg[1] !== 0xd8) throw new Error("JPEG sin SOI");
  const conExif = Buffer.concat([jpeg.subarray(0, 2), app1, jpeg.subarray(2)]);
  writeFileSync(aqui("foto-exif6.jpg"), conExif);
  console.log("foto-exif6.jpg bytes:", conExif.length);
} finally {
  await navegador.close();
}
