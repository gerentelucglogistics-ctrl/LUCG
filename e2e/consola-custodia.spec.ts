import { expect } from "./bypass";
import { haySesion, testConSesion as test, tokenDePagina } from "./consola";

// Cadena de custodia por bulto en la consola de dev (fase 2.2, D-20, R13). Solo lectura: no pulsa ningún botón de
// escritura ni llama a la API con otro método que GET. El envío sintético E2E-CUSTODIA-2-2 lo registra
// `just custodia-dev sembrar ...` (plan 13) con el servicio de eventos; si aún no existe en el ambiente, se salta.
// Sin capturas, trazas ni video (la consola muestra nombres de repartidores) y sin aserciones sobre nombres: solo el
// nombre del tipo de custodia.

const REFERENCIA = "E2E-CUSTODIA-2-2";
const BULTOS = [`${REFERENCIA}-1`, `${REFERENCIA}-2`];
const api = process.env.BASE_URL_API;

test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  test.skip(!api, "falta BASE_URL_API");
});

type Resolucion = { resultado: "ENCONTRADO" | "AMBIGUO"; candidatos: { envio_id: string }[] };

test("la consola muestra la cadena de custodia de los dos bultos del envío sintético", async ({ page }) => {
  await page.goto("/consola");
  // Resolver por GET con la sesión de la página; el token nunca se imprime.
  const r = await page.request.get(`${api}/api/v1/envios/resolver?ref=${encodeURIComponent(REFERENCIA)}`, {
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}` },
  });
  // 404 = aún no existe (se salta); cualquier otro error de la API falla la prueba.
  if (r.status() !== 404) expect(r.ok(), `resolver: HTTP ${r.status()}`).toBe(true);
  const resolucion = r.ok() ? ((await r.json()) as Resolucion) : null;
  test.skip(
    resolucion?.resultado !== "ENCONTRADO",
    "el envío sintético no existe (o no es único); correr `just custodia-dev sembrar ...` (plan 13)",
  );
  const envioId = resolucion!.candidatos[0]!.envio_id;

  await page.goto(`/consola/envios/${envioId}`);
  const cadena = page.getByTestId("cadena-custodia");
  await expect(cadena).toBeVisible();
  const bultos = cadena.getByTestId("cadena-bulto");
  await expect(bultos).toHaveCount(2);
  for (const [i, codigo] of BULTOS.entries()) {
    await expect(bultos.nth(i).getByRole("heading", { level: 3 })).toHaveText(`Bulto ${codigo}`);
  }
  // Bulto 1: remitente, bodega y repartidor; bulto 2: remitente y bodega.
  expect(await cadena.getByTestId("tramo-custodia").count()).toBeGreaterThanOrEqual(5);

  // Cada tramo empieza con el nombre del tipo de custodia; el último de cada bulto está vigente.
  const ultimoTramo = async (bulto: number, tipo: RegExp) => {
    const tramo = bultos.nth(bulto).getByTestId("tramo-custodia").last();
    await expect(tramo).toHaveText(tipo);
    await expect(tramo).toContainText("vigente");
  };
  await ultimoTramo(0, /^Repartidor\b/);
  await ultimoTramo(1, /^Bodega\b/);
});
