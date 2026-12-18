// Etiquetas imprimibles de la ruta de prueba (D-14, D-17): 12 bultos en Code128 + 1 etiqueta LUCG de prueba en QR.
// Uso: node scripts/etiquetas-prueba.cjs <salida.pdf>. Etiquetas de 10x5 cm, una por página. Sin datos reales.
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { chromium } = require('@playwright/test');

// pnpm no eleva zxing-wasm a la raíz: se resuelve desde @lucg/driver y el wasm se lee del disco (nunca de jsDelivr).
const requerir = createRequire(path.join(__dirname, '../apps/driver/package.json'));
const { setZXingModuleOverrides, writeBarcodeToImageFile } = requerir('zxing-wasm/writer');
setZXingModuleOverrides({
  locateFile: (archivo) => requerir.resolve('zxing-wasm/writer/' + archivo),
  wasmBinary: fs.readFileSync(requerir.resolve('zxing-wasm/writer/zxing_writer.wasm')),
});

// Modo pantalla (compuerta H3 de 3.5, D-12): node scripts/etiquetas-prueba.cjs --html <salida.html> <grupo>=<código>...
// Escribe un HTML con los códigos en Code128 agrupados por <grupo> (p. ej. «Teléfono A · E1»), para escanearlos desde la
// pantalla del portátil. Solo códigos sintéticos; sin Chromium.
if (process.argv[2] === '--html') {
  const [archivo, ...pares] = process.argv.slice(3);
  const codigos = pares.map((p) => ({ grupo: p.slice(0, p.lastIndexOf('=')), texto: p.slice(p.lastIndexOf('=') + 1) }));
  if (!archivo || !codigos.length || codigos.some((c) => !c.grupo || !c.texto)) {
    console.error('uso: node scripts/etiquetas-prueba.cjs --html <salida.html> <grupo>=<código>...');
    process.exit(2);
  }
  const escapar = (s) => s.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
  (async () => {
    const trozos = [];
    for (const c of codigos) {
      const png = await imagen({ texto: c.texto, formato: 'Code128' });
      trozos.push(
        `<section><h2>${escapar(c.grupo)}</h2><img alt="" src="data:image/png;base64,${png}"><p>${escapar(c.texto)}</p></section>`,
      );
    }
    const css =
      'body{font-family:-apple-system,"Helvetica Neue",Arial,sans-serif;margin:24px;background:#fff}' +
      'section{margin:0 0 48px;padding:16px;border:1px solid #ccc;break-inside:avoid}' +
      'h2{margin:0 0 12px;font-size:20px}img{width:480px;image-rendering:pixelated}p{font-size:18px;font-weight:600}';
    const html = `<!doctype html><html lang="es"><meta charset="utf-8"><title>Códigos de la compuerta</title><style>${css}</style><body><h1>Códigos para escanear desde la pantalla</h1><p>Sube el brillo y acerca el teléfono. Sin datos reales.</p>${trozos.join('')}</body></html>`;
    fs.writeFileSync(archivo, html, { mode: 0o600 });
  })().catch((e) => {
    console.error(`etiquetas: ${e.message}`);
    process.exitCode = 1;
  });
  return;
}

const [salida] = process.argv.slice(2);
if (!salida) {
  console.error('uso: node scripts/etiquetas-prueba.cjs <salida.pdf>');
  process.exit(2);
}

const pad = (n) => String(n).padStart(2, '0');
const bultos = [];
for (let n = 1; n <= 10; n++) bultos.push(`LUCG-PRUEBA-${pad(n)}-1`);
bultos.push('LUCG-PRUEBA-03-2', 'LUCG-PRUEBA-07-2');
const etiquetas = [...bultos.map((t) => ({ texto: t, formato: 'Code128' })), { texto: 'LUCG-PRUEBA-ETIQUETA', formato: 'QRCode' }];

async function imagen({ texto, formato }) {
  const r = await writeBarcodeToImageFile(texto, { format: formato, scale: formato === 'QRCode' ? 6 : 4, withQuietZones: true });
  if (r.error) throw new Error(`zxing: ${r.error}`);
  return Buffer.from(await r.image.arrayBuffer()).toString('base64');
}

const CSS = `
  @page { size: 10cm 5cm; margin: 0; }
  body { margin: 0; font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; }
  .etiqueta { width: 10cm; height: 5cm; box-sizing: border-box; padding: 0.4cm; display: flex; flex-direction: column;
    align-items: center; justify-content: center; page-break-after: always; break-after: page; overflow: hidden; }
  .etiqueta img { max-width: 9cm; max-height: 3cm; image-rendering: pixelated; }
  .etiqueta .t { margin-top: 0.2cm; font-size: 14pt; font-weight: 600; letter-spacing: 0.5px; }
  .etiqueta .p { font-size: 8pt; color: #555; }
`;

(async () => {
  let navegador;
  try {
    const trozos = [];
    for (const e of etiquetas) {
      trozos.push(
        `<section class="etiqueta"><img alt="" src="data:image/png;base64,${await imagen(e)}"><div class="t">${e.texto}</div><div class="p">LUCG LOGISTICS · prueba de campo 0.3 · sin datos reales</div></section>`,
      );
    }
    const html = `<!doctype html><html lang="es"><meta charset="utf-8"><style>${CSS}</style><body>${trozos.join('')}</body></html>`;
    navegador = await chromium.launch();
    const page = await navegador.newPage();
    await page.setContent(html, { waitUntil: 'load' });
    await page.pdf({ path: salida, width: '10cm', height: '5cm', printBackground: true, preferCSSPageSize: true });
  } catch (e) {
    console.error(`etiquetas: ${e.message}`);
    process.exitCode = 1;
  } finally {
    if (navegador) await navegador.close();
  }
})();
