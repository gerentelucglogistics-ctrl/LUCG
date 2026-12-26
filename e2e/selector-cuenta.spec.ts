import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test, tokenDePagina } from "./consola";
import { escribir, hoyBogota } from "./recepcion-datos";

// Selector de cuenta del encabezado y sección IMILE según el conector (fase 3.5.1, SC1..SC4; D-03..D-11), sobre la API
// real en local y dev. Necesita una cuenta que use el conector (E2E_CUENTA_IMILE o la primera de la lista que lo use) y
// la aliada sin conector de la siembra; si falta (local), la crea. Sin capturas, trazas ni video: la sesión no debe
// quedar en los reportes (T-3.5.1-20). No corre en `preview`: exige la API que ya manda `usa_conector`.

const api = process.env.BASE_URL_API;
const ALIADA_SIN_CONECTOR = "ZZ E2E Aliada sin conector";
const LISTA = "/api/v1/cuentas?tipo=ALIADO&estado=ACTIVA";
const SIN_CONECTOR = "Esta cuenta no usa el conector IMILE";

type Cuenta = { id: string; nombre: string; contrato_vigente: boolean; usa_conector: boolean };

test.use({ screenshot: "off", trace: "off", video: "off" });
test.describe.configure({ mode: "serial" });

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

/** Contrato de subcontratista con el operador sintético de los demás e2e (sembrar-cuentas-e2e.sh). */
const contrato = () => ({
  vigente_desde: hoyBogota(),
  modalidad_legal: "SUBCONTRATISTA",
  operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
});

const listar = (page: Page) => apiConSesion<Cuenta[]>(page, "GET", LISTA);

/** Deja la página con sesión (para llamar a la API) y devuelve la cuenta con conector y la aliada sin él. */
async function preparar(page: Page) {
  await page.goto("/consola/diagnostico");
  await expect(page.getByTestId("api-version")).not.toBeEmpty();
  let cuentas = await listar(page);
  if (!cuentas.some((c) => c.nombre === ALIADA_SIN_CONECTOR)) {
    await escribir(page, "POST", "/api/v1/cuentas", { tipo: "ALIADO", nombre: ALIADA_SIN_CONECTOR, contrato_inicial: contrato() });
    cuentas = await listar(page);
  }
  const sinConector = cuentas.find((c) => c.nombre === ALIADA_SIN_CONECTOR);
  expect(sinConector?.usa_conector, "la aliada sin conector no está o la API dice que lo usa").toBe(false);
  const fija = process.env.E2E_CUENTA_IMILE;
  const imile = fija ? cuentas.find((c) => c.id === fija) : cuentas.find((c) => c.usa_conector === true);
  expect(imile?.usa_conector, "no hay una cuenta aliada activa que use el conector").toBe(true);
  return { imile: imile!, sinConector: sinConector!, primera: cuentas[0]! };
}

const menu = (page: Page) => page.getByRole("navigation", { name: "Principal" });
const enlaceDelMenu = (page: Page, nombre: string) => menu(page).getByRole("link", { name: nombre, exact: true });

/** Elige la cuenta en el selector del encabezado (algunas pantallas tienen otro campo «Cuenta» en `<main>`). */
async function elegirEnEncabezado(page: Page, c: Cuenta) {
  await page.getByRole("banner").getByRole("combobox", { name: "Cuenta", exact: true }).click();
  const texto = c.contrato_vigente ? c.nombre : `${c.nombre} (sin contrato vigente)`;
  await page.getByRole("option", { name: texto, exact: true }).click();
}

/** La URL termina en esa ruta de la consola con `?cuenta=` de esa cuenta. */
const enRuta = (page: Page, ruta: string, c: Cuenta) =>
  expect(page).toHaveURL(new RegExp(`/consola/${ruta}\\?cuenta=${c.id}$`));

test("/consola sin ?cuenta= elige la primera cuenta de la lista de la API (SC4)", async ({ page }) => {
  const { primera } = await preparar(page);
  await page.goto("/consola");
  await enRuta(page, "operacion", primera);
});

test("elegir la aliada sin conector quita la sección IMILE y ?cuenta= se conserva (SC2, SC4, D-04)", async ({ page }) => {
  const { imile, sinConector } = await preparar(page);
  await page.goto(`/consola/imile?cuenta=${imile.id}`);
  await expect(enlaceDelMenu(page, "Tablero IMILE")).toBeVisible();

  await elegirEnEncabezado(page, sinConector);
  await enRuta(page, "imile", sinConector);
  await expect(page.getByText(SIN_CONECTOR)).toBeVisible();
  await expect(enlaceDelMenu(page, "Liquidación")).toBeVisible();
  await expect(enlaceDelMenu(page, "Tablero IMILE")).toHaveCount(0);
  await expect(enlaceDelMenu(page, "Equivalencias")).toHaveCount(0);

  await page.getByRole("main").getByRole("link", { name: "Ir a Envíos" }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Buscar envío" })).toBeVisible();
  await enRuta(page, "envios", sinConector);
  await enlaceDelMenu(page, "Relaciones").click();
  await expect(page.getByRole("heading", { level: 1, name: "Relaciones de llegada" })).toBeVisible();
  await enRuta(page, "relaciones", sinConector);

  await elegirEnEncabezado(page, imile);
  await enRuta(page, "relaciones", imile);
  await expect(enlaceDelMenu(page, "Tablero IMILE")).toBeVisible();
  await expect(enlaceDelMenu(page, "Equivalencias")).toBeVisible();
});

test("un enlace pegado a una ruta IMILE muestra el estado y no pide datos del conector (D-08)", async ({ page }) => {
  const { sinConector } = await preparar(page);
  const pedidas: string[] = [];
  page.on("request", (r) => {
    const { pathname } = new URL(r.url());
    if (pathname.startsWith("/api/v1/")) pedidas.push(pathname);
  });
  await page.goto(`/consola/imile/hallazgos?cuenta=${sinConector.id}`);
  await expect(page.getByText(SIN_CONECTOR)).toBeVisible();
  await page.waitForLoadState("networkidle");
  // La lista de cuentas demuestra que las peticiones a la API sí se están registrando.
  expect(pedidas).toContain("/api/v1/cuentas");
  expect(pedidas.filter((p) => /^\/api\/v1\/(calidad|seguimiento|importaciones|equivalencias|cierres)(\/|$)/.test(p))).toEqual([]);
});

test("la API rechaza con 409 los endpoints IMILE de la aliada sin conector (SC3)", async ({ page }) => {
  const { imile, sinConector } = await preparar(page);
  const token = await tokenDePagina(page);
  const pedir = (ruta: string, c: Cuenta) =>
    page.request.fetch(`${api}/api/v1/${ruta}?cuenta_id=${c.id}`, { headers: { Authorization: `Bearer ${token}` } });

  for (const ruta of ["seguimiento/resumen", "seguimiento/vencimientos", "importaciones"]) {
    const r = await pedir(ruta, sinConector);
    expect(r.status(), ruta).toBe(409);
    expect(((await r.json()) as { title?: string }).title, ruta).toBe("CUENTA_SIN_CONECTOR");
  }
  expect((await pedir("seguimiento/resumen", imile)).status()).toBe(200);
});

// Con `operacion.ver` la primera pantalla no depende de la cuenta (D-06 de 4.3); la de bodega, que sigue en «Buscar
// envío», se prueba en `Marco.test.tsx`.
test("/consola abre «Operación» con cualquier cuenta, use o no el conector", async ({ page }) => {
  const { imile, sinConector } = await preparar(page);
  for (const cuenta of [sinConector, imile]) {
    await page.goto(`/consola?cuenta=${cuenta.id}`);
    await enRuta(page, "operacion", cuenta);
    await expect(page.getByRole("heading", { level: 1, name: "Operación", exact: true })).toBeVisible();
  }
});

test("una aliada creada en Administración aparece en el encabezado sin recargar (SC1)", async ({ page }) => {
  const { imile } = await preparar(page);
  // El prefijo ZZ la deja al final de la lista: nunca es la cuenta por defecto de otro worker (P5).
  const nombre = `ZZ E2E Nueva ${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`.toUpperCase();
  await page.goto(`/consola/cuentas?cuenta=${imile.id}`);
  await expect(page.getByRole("heading", { level: 1, name: "Cuentas" })).toBeVisible();
  await page.evaluate(() => {
    (window as { sinRecarga?: boolean }).sinRecarga = true;
  });
  try {
    await page.getByRole("button", { name: "Nueva cuenta", exact: true }).click();
    const dialogo = page.getByRole("dialog");
    await dialogo.getByRole("radio", { name: "Aliado", exact: true }).check();
    await dialogo.getByLabel("Nombre", { exact: true }).fill(nombre);
    await dialogo.getByRole("checkbox", { name: "Crear con contrato inicial" }).check();
    await dialogo.getByLabel("Vigente desde", { exact: true }).fill(hoyBogota());
    await dialogo.getByRole("combobox", { name: "Modalidad legal" }).click();
    await page.getByRole("option", { name: "Subcontratista", exact: true }).click();
    await dialogo.getByLabel("Razón social del operador", { exact: true }).fill(contrato().operador_responsable.razon_social);
    await dialogo.getByLabel("NIT del operador", { exact: true }).fill(contrato().operador_responsable.nit);
    await dialogo.getByRole("button", { name: "Crear cuenta", exact: true }).click();
    await expect(page.getByText("Cuenta creada.")).toBeVisible();

    await page.getByRole("banner").getByRole("combobox", { name: "Cuenta", exact: true }).click();
    await expect(page.getByRole("option", { name: nombre, exact: true })).toBeVisible();
    await page.keyboard.press("Escape");
    expect(await page.evaluate(() => (window as { sinRecarga?: boolean }).sinRecarga)).toBe(true);
  } finally {
    for (const c of (await listar(page)).filter((x) => x.nombre === nombre)) {
      await escribir(page, "POST", `/api/v1/cuentas/${c.id}/desactivar`, { motivo: "Limpieza del e2e del selector de cuenta" });
    }
  }
});
