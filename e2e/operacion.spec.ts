import fs from "node:fs";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import { crearCuenta, escribir, hoyBogota, nuevaCorrida } from "./recepcion-datos";

// Tablero «Operación», su lista de pendientes, el contador del menú y los indicadores (R53; D-06 a D-15; plan 04.3-30).
// local y dev: cada corrida crea una cuenta DIRECTO cuyo plazo vence al recibir (0 horas), con un envío recibido en
// bodega y otro solo registrado, así las cifras filtradas por ella no dependen de otras pruebas. Sin capturas, trazas ni
// video: la sesión no debe quedar en los reportes (T-4.3-61).

const api = process.env.BASE_URL_API;
const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
/** Contra dev, las consultas de todas las cuentas tardan más que la espera por defecto. */
const LENTO = { timeout: 15_000 };

test.use({ screenshot: "off", trace: "off", video: "off" });
test.setTimeout(120_000);

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

/** La página ya debe tener la sesión. */
async function prepararCuenta(page: Page) {
  const base = nuevaCorrida(false);
  const nombre = `E2E Operación ${base.prefijo.replace("E2E-REC-", "")}`;
  const id = await crearCuenta(page, { ...base, nombreCuenta: nombre }, { plazo_dias: 0, plazo_corte: "horas" });
  for (const [n, cajaAqui] of [true, false].entries()) {
    await escribir(page, "POST", "/api/v1/capturas", {
      cuenta_id: id,
      caja_aqui: cajaAqui,
      bultos: 1,
      referencia: `${base.prefijo}-OPE-${n + 1}`,
      destinatario: `Destinatario Prueba ${n + 1}`,
      telefono: "3000000001",
      direccion: "Calle 1 # 1-1",
      municipio: "Apartadó",
    });
  }
  return { id, nombre };
}

const principal = (page: Page) => page.getByRole("main");
const encabezado = (page: Page, nombre: string) => principal(page).getByRole("heading", { level: 1, name: nombre, exact: true });
/** El total que escribe la paginación: «1–50 de 72». */
const paginacion = (page: Page) => page.getByRole("navigation", { name: "Paginación" });

/** Elige la cuenta en el filtro de la pantalla (no en el selector del marco). */
async function filtrarPorCuenta(page: Page, nombre: string, id: string) {
  await principal(page).getByRole("combobox", { name: "Cuenta", exact: true }).click();
  await page.getByRole("option", { name: nombre, exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`cuenta_id=${id}`));
}

/** La cifra de una tarjeta, leída de su nombre accesible («Vencidos, 1, 1 sin asignar»), y el total de la lista que abre. */
async function abrirTarjeta(page: Page, etiqueta: string) {
  const tarjeta = principal(page).getByRole("link", { name: new RegExp(`^${etiqueta}, \\d+`) });
  await expect(tarjeta).toBeVisible(LENTO);
  const cifra = Number((await tarjeta.getAttribute("aria-label"))!.split(", ")[1]);
  await tarjeta.click();
  await expect(encabezado(page, "Pendientes")).toBeVisible();
  return cifra;
}

test("cada tarjeta del tablero tiene la cifra de la lista que abre", async ({ page }) => {
  await page.goto("/consola");
  const c = await prepararCuenta(page);
  await page.goto("/consola/operacion");
  await filtrarPorCuenta(page, c.nombre, c.id);
  await expect(principal(page).getByText(`${c.nombre}. Las cifras cuentan envíos, no bultos.`)).toBeVisible(LENTO);

  // Con plazo de 0 horas, el envío recibido ya está vencido; el que solo se registró no tiene plazo.
  for (const etiqueta of ["Vencidos", "En bodega"]) {
    const cifra = await abrirTarjeta(page, etiqueta);
    expect(cifra, etiqueta).toBe(1);
    await expect(page).toHaveURL(new RegExp(`cuenta_id=${c.id}`));
    await expect(paginacion(page)).toContainText(`de ${cifra}`, LENTO);
    await page.goBack();
    await expect(encabezado(page, "Operación")).toBeVisible();
  }

  await principal(page).getByRole("link", { name: "1 sin plazo", exact: true }).click();
  await expect(paginacion(page)).toContainText("de 1", LENTO);
});

test("el contador del menú es el total de «Por atender»", async ({ page }) => {
  await page.goto("/consola");
  await prepararCuenta(page);
  const enlace = page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: /^Pendientes/ });

  // El contador es de todas las cuentas y otras pruebas lo mueven: las tres lecturas se toman juntas y se repiten.
  await expect(async () => {
    await page.goto("/consola/operacion/pendientes");
    const total = paginacion(page).getByText(/ de \d+$/);
    const insignia = enlace.locator('span[aria-hidden="true"]');
    await expect(total).toBeVisible(LENTO);
    await expect(insignia).toBeVisible(LENTO);
    const enLista = Number((await total.innerText()).split(" de ")[1]);
    const enMenu = Number(await insignia.innerText());
    const { por_atender } = await apiConSesion<{ por_atender: number }>(page, "GET", "/api/v1/operacion/contador");
    expect({ enMenu, enLista }).toEqual({ enMenu: por_atender, enLista: por_atender });
  }).toPass({ timeout: 60_000 });
});

test("«Indicadores» dice cómo se calcula y descarga el Excel del rango", async ({ page }) => {
  await page.goto("/consola");
  const c = await prepararCuenta(page);
  await page.goto("/consola/operacion");
  await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: "Indicadores", exact: true }).click();
  await expect(principal(page).getByRole("heading", { name: "Cómo se calcula", exact: true })).toBeVisible();

  // El plazo de la cuenta venció hoy: el rango de hoy la trae en «Cumplimiento de plazo».
  const hoy = hoyBogota();
  await principal(page).getByLabel("Desde", { exact: true }).fill(hoy);
  await principal(page).getByLabel("Hasta", { exact: true }).fill(hoy);
  await filtrarPorCuenta(page, c.nombre, c.id);
  await page.getByRole("tab", { name: "Por cuenta", exact: true }).click();
  const fila = principal(page).getByRole("row").filter({ has: page.getByRole("cell", { name: c.nombre, exact: true }) });
  await expect(fila).toContainText("0 de 1, 0 %", LENTO);

  const respuesta = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/v1/operacion/indicadores/excel");
  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Descargar Excel", exact: true }).click();
  const excel = await respuesta;
  expect(excel.status()).toBe(200);
  expect(excel.headers()["content-type"]).toBe(MIME_XLSX);
  const archivo = await descarga;
  expect(archivo.suggestedFilename()).toBe(`indicadores-${hoy}-a-${hoy}.xlsx`);
  expect(fs.readFileSync(await archivo.path()).subarray(0, 2).toString("latin1")).toBe("PK");
});
