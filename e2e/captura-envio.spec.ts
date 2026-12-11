import type { Locator, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import { crearCuenta, csvRelacion, hoyBogota, nuevaCorrida, type Corrida } from "./recepcion-datos";

// Captura rápida, etiqueta LUCG e impresión de punta a punta (R30; plan 02.4-11). local y dev (e2e-dev): cada prueba crea
// por API una cuenta DIRECTO nueva sin conector (la de `recepcion.spec.ts`, con operador responsable: la impresión lo
// exige) y usa datos sintéticos con el sufijo de la corrida. Sin capturas, trazas ni video: la sesión no debe quedar en
// los reportes; los títulos no llevan datos personales.

const api = process.env.BASE_URL_API;
const GUIA = /LUCG\d{9}/;

test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

type Resolucion = { resultado: string; nivel: string; candidatos: { guia_lucg: string; estado_operativo: string }[] };

/** Teléfono móvil sintético de 10 dígitos armado con la hora de la corrida (sin literales). */
const telefonoSintetico = () => `300${String(Date.now() % 10_000_000).padStart(7, "0")}`;

/** Selector de la pantalla (dentro de `<main>`: el marco tiene su propio selector «Cuenta»). */
async function elegir(page: Page, etiqueta: string, opcion: string) {
  await page.getByRole("main").getByLabel(etiqueta, { exact: true }).click();
  await page.getByRole("option", { name: opcion, exact: true }).click();
}

/** Los obligatorios de la captura (D-04) con datos de prueba; `ambito` es la pantalla o el diálogo del sobrante. */
async function llenarCaptura(ambito: Page | Locator, c: Corrida, bultos: string, etiquetaBultos = "Bultos") {
  await ambito.getByLabel(etiquetaBultos, { exact: true }).fill(bultos);
  await ambito.getByLabel("Destinatario", { exact: true }).fill(`Destinatario Captura ${c.prefijo}`);
  await ambito.getByLabel("Teléfono", { exact: true }).fill(telefonoSintetico());
  await ambito.getByLabel("Dirección", { exact: true }).fill("Calle 10 # 10-10");
  await ambito.getByLabel("Municipio", { exact: true }).fill("Apartadó");
  await ambito.getByLabel("Referencia de la cuenta (opcional)", { exact: true }).fill(`${c.prefijo}-CAP`);
}

/** «Nuevo envío» con la caja aquí (D-03) para una cuenta nueva; devuelve la guía LUCG que muestra el resultado. */
async function capturarEnMostrador(page: Page): Promise<{ c: Corrida; guia: string; resultado: Locator }> {
  const c = nuevaCorrida(false);
  await page.goto("/consola");
  await crearCuenta(page, c);
  await page.getByRole("link", { name: "Nuevo envío" }).click();
  await expect(page.getByRole("heading", { name: "Nuevo envío" })).toBeVisible();
  await elegir(page, "Cuenta", c.nombreCuenta);
  await llenarCaptura(page, c, "1");
  await expect(page.getByRole("checkbox", { name: "La caja está aquí" })).toBeChecked();
  await page.getByRole("button", { name: "Crear envío", exact: true }).click();

  const resultado = page.getByTestId("resultado-captura");
  await expect(resultado.getByText(/^Envío creado: guía LUCG LUCG\d{9}$/)).toBeVisible({ timeout: 30_000 });
  const guia = (await resultado.getByText(/^Envío creado:/).textContent())!.match(GUIA)![0];
  return { c, guia, resultado };
}

test("«Nuevo envío» con la caja aquí deja el envío recibido y muestra su código de etiqueta", async ({ page }) => {
  const { guia, resultado } = await capturarEnMostrador(page);
  await expect(resultado.getByText("Recibido en bodega.")).toBeVisible();
  await expect(resultado.getByText(`Bulto 1 de 1 · ${guia}-01`)).toBeVisible();

  // La etiqueta resuelve al envío (nivel `etiqueta`, D-07) y el bulto ya no está en GUIA_CREADA.
  const r = await apiConSesion<Resolucion>(page, "GET", `/api/v1/envios/resolver?ref=${encodeURIComponent(`${guia}-01`)}`);
  expect(r).toMatchObject({ resultado: "ENCONTRADO", nivel: "etiqueta" });
  expect(r.candidatos.map((x) => x.guia_lucg)).toEqual([guia]);
  expect(r.candidatos[0]!.estado_operativo).not.toBe("GUIA_CREADA");
});

test("«Imprimir etiquetas» recibe un PDF sin caché", async ({ page }) => {
  const { resultado } = await capturarEnMostrador(page);
  const respuesta = page.waitForResponse((r) => r.url().endsWith("/api/v1/etiquetas") && r.request().method() === "POST");
  await resultado.getByRole("button", { name: "Imprimir etiquetas" }).click();
  const r = await respuesta;
  expect(r.status()).toBe(200);
  expect(r.headers()["content-type"]).toMatch(/^application\/pdf/);
  expect(r.headers()["cache-control"]).toBe("no-store");
  expect((await r.body()).subarray(0, 5).toString("latin1")).toBe("%PDF-");
  await expect(resultado.getByRole("alert")).toHaveCount(0);
});

test("un sobrante de la recepción se convierte en envío con guía LUCG", async ({ page }) => {
  test.setTimeout(180_000);
  const c = nuevaCorrida(false);
  await page.goto("/consola");
  await crearCuenta(page, c);

  // Relación subida por la consola; el worker la deja abierta.
  await page.goto("/consola/relaciones");
  await expect(page.getByRole("heading", { name: "Relaciones de llegada" })).toBeVisible();
  await elegir(page, "Cuenta de la relación", c.nombreCuenta);
  await page.getByLabel("Fecha anunciada de llegada").fill(hoyBogota());
  await page.locator('input[type="file"]').setInputFiles({ name: `${c.prefijo}.csv`, mimeType: "text/csv", buffer: csvRelacion(c) });
  await expect(page.getByTestId("archivo-nombre")).toHaveText(`${c.prefijo}.csv`);
  await page.getByRole("button", { name: "Subir relación", exact: true }).click();
  await expect(page).toHaveURL(/\/consola\/relaciones\/[0-9a-f-]{36}/);
  await expect(page.getByText(/Estado:\s*Abierta/)).toBeVisible({ timeout: 60_000 });

  // Recepción: un código ajeno a la relación abre el diálogo del sobrante.
  await page.getByRole("link", { name: "Iniciar recepción" }).click();
  await expect(page.getByRole("heading", { name: `Recepción de ${c.nombreCuenta}` })).toBeVisible();
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(c.sobrante);
  await page.keyboard.press("Enter");
  const sobrante = page.getByRole("dialog", { name: "Registrar sobrante" });
  await expect(sobrante.getByLabel("Código leído")).toHaveValue(c.sobrante);
  await sobrante.getByRole("button", { name: "Registrar sobrante" }).click();
  await expect(sobrante).toBeHidden();

  // «Crear envío» desde la lista de la sesión, con 1 bulto presente (D-02).
  const lista = page.locator("section").filter({ has: page.getByRole("heading", { name: "Sobrantes de la sesión" }) });
  await lista.getByRole("button", { name: `Crear envío de ${c.sobrante}` }).click();
  const dialogo = page.getByRole("dialog", { name: "Crear envío del sobrante" });
  await llenarCaptura(dialogo, c, "1", "Bultos presentes");
  await dialogo.getByRole("button", { name: "Crear envío", exact: true }).click();
  const creado = dialogo.getByText(/^Envío creado: guía LUCG LUCG\d{9}$/);
  await expect(creado).toBeVisible({ timeout: 30_000 });
  const guia = (await creado.textContent())!.match(GUIA)![0];
  await expect(dialogo.getByText(`Bulto 1 de 1 · ${guia}-01`)).toBeVisible();
  await dialogo.getByRole("button", { name: "Listo" }).click();
  await expect(dialogo).toBeHidden();

  // El sobrante queda con su guía y sin «Crear envío».
  await expect(lista.getByText(`Guía ${guia}`)).toBeVisible();
  await expect(lista.getByRole("button", { name: `Crear envío de ${c.sobrante}` })).toHaveCount(0);
});
