// HTML (cuerpo ya renderizado) → PDF A4 con Playwright.
// Uso: node scripts/acta-pdf.cjs <cuerpo.html> <salida.pdf> [titulo]
// El HTML se escribe junto a sus imágenes y se abre por file:// para que las <img> relativas carguen.
const fs = require('node:fs');
const path = require('node:path');
const { chromium } = require('@playwright/test');

const [entrada, salida, titulo = 'LUCG LOGISTICS · Acta de dominio · fase 0.2'] = process.argv.slice(2);
if (!entrada || !salida) {
  console.error('uso: node scripts/acta-pdf.cjs <cuerpo.html> <salida.pdf> [titulo]');
  process.exit(2);
}

const CSS = `
  body { font-family: -apple-system, "Helvetica Neue", Arial, sans-serif; font-size: 11pt; line-height: 1.45; color: #111; }
  header.acta { font-size: 9pt; color: #555; border-bottom: 1px solid #999; padding-bottom: 4px; margin-bottom: 16px; }
  table { border-collapse: collapse; width: 100%; margin: 8px 0 14px; }
  th, td { border: 1px solid #888; padding: 4px 6px; text-align: left; vertical-align: top; }
  tr { page-break-inside: avoid; }
  th { background: #eee; }
  h1, h2, h3 { page-break-after: avoid; }
  code { font-size: 9.5pt; }
  img { max-width: 100%; page-break-inside: avoid; }
`;

(async () => {
  let navegador;
  try {
    const cuerpo = fs.readFileSync(entrada, 'utf8');
    const html = `<!doctype html><html lang="es"><meta charset="utf-8"><style>${CSS}</style><body><header class="acta">${titulo}</header>${cuerpo}</body></html>`;
    navegador = await chromium.launch();
    const page = await navegador.newPage();
    if (fs.existsSync(entrada)) {
      // Se escribe junto al cuerpo (mismas rutas relativas) y se carga desde disco.
      const completo = path.join(path.dirname(path.resolve(entrada)), '.acta-completa.html');
      fs.writeFileSync(completo, html);
      try {
        await page.goto('file://' + completo, { waitUntil: 'load' });
      } finally {
        fs.rmSync(completo, { force: true });
      }
    } else {
      await page.setContent(html, { waitUntil: 'load' });
    }
    await page.pdf({
      path: salida,
      format: 'A4',
      printBackground: true,
      margin: { top: '2cm', right: '2cm', bottom: '2cm', left: '2cm' },
    });
  } catch (e) {
    console.error(`acta: ${e.message}`);
    process.exitCode = 1;
  } finally {
    if (navegador) await navegador.close();
  }
})();
