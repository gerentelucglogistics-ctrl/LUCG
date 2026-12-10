// Rótulos imprimibles del simulacro H2 (fase 2.3, D-15): un Code128 por bulto, 10x5 cm, una etiqueta por página.
// Uso: node scripts/etiquetas-simulacro.cjs <rotulos.txt> <salida.pdf>. Cada línea de rotulos.txt es `codigo;referencia`
// (referencia vacía en el rótulo que no está en la relación). Sin datos personales: solo código y referencia sintéticos.
const fs = require('node:fs');
const path = require('node:path');
const { createRequire } = require('node:module');
const { chromium } = require('@playwright/test');

// Igual que etiquetas-prueba.cjs: zxing-wasm se resuelve desde @lucg/driver y el wasm se lee del disco.
const requerir = createRequire(path.join(__dirname, '../apps/driver/package.json'));
const { setZXingModuleOverrides, writeBarcodeToImageFile } = requerir('zxing-wasm/writer');
setZXingModuleOverrides({
  locateFile: (archivo) => requerir.resolve('zxing-wasm/writer/' + archivo),
  wasmBinary: fs.readFileSync(requerir.resolve('zxing-wasm/writer/zxing_writer.wasm')),
});

const [entrada, salida] = process.argv.slice(2);
if (!entrada || !salida) {
  console.error('uso: node scripts/etiquetas-simulacro.cjs <rotulos.txt> <salida.pdf>');
  process.exit(2);
}

// Code128 acepta ASCII imprimible; se rechaza cualquier otra cosa para que el rótulo diga exactamente lo que se lee.
const CODIGO = /^[\x21-\x7e]{1,60}$/;
const escapar = (t) => t.replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);

function leerRotulos() {
  const rotulos = fs
    .readFileSync(entrada, 'utf8')
    .split(/\r?\n/)
    .filter((l) => l.trim() !== '')
    .map((l, i) => {
      const [codigo = '', referencia = ''] = l.split(';').map((c) => c.trim());
      if (!CODIGO.test(codigo)) throw new Error(`línea ${i + 1}: código inválido`);
      return { codigo, referencia };
    });
  if (rotulos.length === 0) throw new Error('el archivo no tiene rótulos');
  return rotulos;
}

async function imagen(texto) {
  const r = await writeBarcodeToImageFile(texto, { format: 'Code128', scale: 4, withQuietZones: true });
  if (r.error) throw new Error(`zxing: ${r.error}`);
  return Buffer.from(await r.image.arrayBuffer()).toString('base64');
}

const CSS = `
  @page { size: 10cm 5cm; margin: 0; }
  body { margin: 0; font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; }
  .etiqueta { width: 10cm; height: 5cm; box-sizing: border-box; padding: 0.4cm; display: flex; flex-direction: column;
    align-items: center; justify-content: center; page-break-after: always; break-after: page; overflow: hidden; }
  .etiqueta img { max-width: 9cm; max-height: 2.8cm; image-rendering: pixelated; }
  .etiqueta .t { margin-top: 0.2cm; font-size: 14pt; font-weight: 600; letter-spacing: 0.5px; }
  .etiqueta .r { font-size: 10pt; }
  .etiqueta .p { font-size: 8pt; color: #555; }
`;

(async () => {
  let navegador;
  try {
    const trozos = [];
    for (const { codigo, referencia } of leerRotulos()) {
      const ref = referencia ? `Ref. ${escapar(referencia)}` : '&nbsp;';
      trozos.push(
        `<section class="etiqueta"><img alt="" src="data:image/png;base64,${await imagen(codigo)}"><div class="t">${escapar(codigo)}</div><div class="r">${ref}</div><div class="p">LUCG LOGISTICS · simulacro H2 · sin datos reales</div></section>`,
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
