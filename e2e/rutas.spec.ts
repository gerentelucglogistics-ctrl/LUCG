import type { Locator, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import {
  credencialesRepartidor,
  fechaBogota,
  limpiarRutas,
  placaSintetica,
  prepararRutas,
  vehiculoPorPlaca,
  type Rutas,
} from "./rutas-datos";
import { ARCHIVO_SESION } from "./sesion";

// Vehículos, hoja de ruta y asignación por escaneo en la consola (R34, R40; plan 03.1-17). local y dev (e2e-dev). Por
// API: una cuenta DIRECTO nueva con un envío de 2 bultos clasificados y la ficha del repartidor A de e2e. Por la consola:
// un vehículo apto y uno con SOAT vencido, la hoja de A en hoy + 7 (nunca hoy: la usa driver-hoja) rechazada con el de
// SOAT vencido (D-15) y creada —o abierta, si ya existía— con el apto (D-05), la asignación de los 2 bultos con el
// lector, una desasignación y la relación de vehículos. Repetible el mismo día: ninguna aserción depende de que la hoja
// esté vacía. Datos sintéticos; sin capturas, trazas ni video; los títulos no llevan datos personales.

const api = process.env.BASE_URL_API;
const repartidorA = credencialesRepartidor("");

test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
  test.skip(!repartidorA, "faltan E2E_USER_REPARTIDOR/E2E_PASS_REPARTIDOR (repartidor A de e2e)");
});

type Catalogos = { tipos: { codigo: string; nombre: string }[]; categorias: { codigo: string; nombre: string }[] };
type EnvioBultos = { bultos: { codigo: string; estado: string }[] };

/** Elige una opción de un Selector (Radix) por su etiqueta. */
async function elegir(page: Page, dentro: Locator, etiqueta: string, opcion: string | RegExp) {
  await dentro.getByLabel(etiqueta, { exact: true }).click();
  await page.getByRole("option", { name: opcion, exact: typeof opcion === "string" }).click();
}

/**
 * Crea un vehículo por la consola (MOTO, licencia A2, conductor A sin «por defecto»). Ante «placa duplicada» prueba
 * otra placa, hasta 3 veces. Devuelve la placa creada.
 */
async function crearVehiculoEnConsola(page: Page, d: Rutas, soatVence: string): Promise<string> {
  const catalogos = await apiConSesion<Catalogos>(page, "GET", "/api/v1/vehiculos/catalogos");
  const tipo = catalogos.tipos.find((t) => t.codigo === "MOTO")!.nombre;
  const categoria = catalogos.categorias.find((c) => c.codigo === "A2")!.nombre;
  await page.getByRole("button", { name: "Nuevo vehículo", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Nuevo vehículo" });
  await elegir(page, dialogo, "Tipo de vehículo", tipo);
  await elegir(page, dialogo, "Categoría de licencia requerida", categoria);
  await dialogo.getByLabel("Capacidad en bultos", { exact: true }).fill("30");
  await dialogo.getByLabel("Vencimiento del SOAT", { exact: true }).fill(soatVence);
  await dialogo.getByLabel("Vencimiento de la revisión técnico-mecánica", { exact: true }).fill(fechaBogota(730));
  await elegir(page, dialogo, "Agregar conductor", d.repartidores[0]!.nombre);
  await dialogo.getByRole("button", { name: "Agregar", exact: true }).click();
  for (let intento = 1; ; intento++) {
    const placa = placaSintetica();
    await dialogo.getByLabel("Placa", { exact: true }).fill(placa);
    await dialogo.getByRole("button", { name: "Guardar", exact: true }).click();
    const creado = page.getByText("Vehículo creado.");
    const duplicada = dialogo.getByLabel("Placa", { exact: true }).and(page.locator('[aria-invalid="true"]'));
    await expect(creado.or(duplicada)).toBeVisible();
    if (await creado.isVisible()) {
      const id = await vehiculoPorPlaca(page, placa);
      expect(id, "el vehículo creado aparece en la lista").toBeTruthy();
      d.c.vehiculos.push(id!);
      return placa;
    }
    if (intento >= 3) throw new Error("placa duplicada tres veces seguidas");
  }
}

/** Lector de código de barras en modo teclado: escribe el código y envía Enter en el campo enfocado. */
async function leerConLector(page: Page, codigo: string) {
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

test.describe.serial("rutas: vehículos, hoja y asignación por escaneo", () => {
  let d: Rutas;
  let placaApta: string;
  let placaVencida: string;
  let hojaUrl: string;
  const fecha = fechaBogota(7);

  test.afterAll(async ({ browser }) => {
    if (!d) return;
    // El storageState del setup lleva la sesión y, en dev, la cookie de bypass de Vercel.
    const contexto = await browser.newContext({ storageState: ARCHIVO_SESION, baseURL: test.info().project.use.baseURL });
    const page = await contexto.newPage();
    await page.goto("/consola");
    await limpiarRutas(page, d);
    await contexto.close();
  });

  test("vehículos: uno apto y uno con SOAT vencido", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/consola");
    d = await prepararRutas(page, [repartidorA!]);

    await page.getByRole("link", { name: "Vehículos", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Vehículos", exact: true })).toBeVisible();
    placaApta = await crearVehiculoEnConsola(page, d, fechaBogota(730));
    placaVencida = await crearVehiculoEnConsola(page, d, fechaBogota(-1));

    const fila = page.getByRole("table", { name: "Vehículos" }).getByRole("row").filter({ hasText: placaVencida });
    await expect(fila.getByText(/SOAT vencido/)).toBeVisible();
  });

  test("nueva hoja en hoy + 7: rechazo legal con SOAT vencido y hoja con el apto", async ({ page }) => {
    await page.goto(`/consola/rutas/hojas?fecha=${fecha}`);
    await expect(page.getByRole("heading", { name: "Hojas de ruta", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Nueva hoja", exact: true }).click();
    const dialogo = page.getByRole("dialog", { name: "Nueva hoja de ruta" });
    await elegir(page, dialogo, "Repartidor", d.repartidores[0]!.nombre);
    await expect(dialogo.getByLabel("Fecha", { exact: true })).toHaveValue(fecha);

    // D-15: la API evalúa la aptitud antes de la unicidad, así que el rechazo sale aunque la hoja ya exista.
    await elegir(page, dialogo, "Vehículo", new RegExp(`^${placaVencida} · `));
    await dialogo.getByRole("button", { name: "Crear hoja", exact: true }).click();
    await expect(dialogo.getByText("SOAT vencido · Requisito legal")).toBeVisible();

    await elegir(page, dialogo, "Vehículo", new RegExp(`^${placaApta} · `));
    await dialogo.getByRole("button", { name: "Crear hoja", exact: true }).click();
    const existente = dialogo.getByRole("button", { name: "Abrir la hoja existente", exact: true });
    const creada = page.getByRole("button", { name: "Abrir la hoja", exact: true });
    await expect(existente.or(creada).or(page.getByLabel("Código del bulto o guía"))).toBeVisible();
    if (await existente.isVisible()) {
      test.info().annotations.push({ type: "camino", description: "la hoja de hoy + 7 ya existía: se abrió la existente" });
      await existente.click();
    } else {
      test.info().annotations.push({ type: "camino", description: "hoja nueva" });
      if (await creada.isVisible()) await creada.click();
    }
    await expect(page).toHaveURL(/\/consola\/rutas\/hojas\/[0-9a-f-]{36}/);
    hojaUrl = new URL(page.url()).pathname;
    await expect(page.getByText(d.repartidores[0]!.nombre).first()).toBeVisible();
    await expect(page.getByText(/^(Abierta|En curso)$/)).toBeVisible();
  });

  test("asignar por escaneo los 2 bultos del envío y desasignar uno", async ({ page }) => {
    await page.goto(hojaUrl);
    await leerConLector(page, d.c.codigos[0]);
    await expect(page.getByText("Bulto asignado a esta hoja.")).toBeVisible();
    await expect(page.getByText("1 de 2 bultos del envío en esta hoja")).toBeVisible();
    await leerConLector(page, d.c.codigos[1]);
    await expect(page.getByText("2 de 2 bultos del envío en esta hoja")).toBeVisible();
    await expect(page.getByText("Bulto asignado a esta hoja.")).toBeVisible();

    const asignados = page.getByRole("table", { name: "Bultos asignados" });
    const fila = asignados.getByRole("row").filter({ hasText: d.c.codigos[1] });
    await expect(fila).toHaveCount(1);
    await fila.getByRole("button", { name: /^Desasignar/ }).click();
    const confirmar = page.getByRole("alertdialog").or(page.getByRole("dialog"));
    await confirmar.getByRole("button", { name: "Desasignar", exact: true }).click();
    await expect(page.getByText(/desasignado: vuelve a quedar disponible en bodega\.$/)).toBeVisible();
    await expect(asignados.getByRole("row").filter({ hasText: d.c.codigos[1] })).toHaveCount(0);
    await expect(asignados.getByRole("row").filter({ hasText: d.c.codigos[0] })).toHaveCount(1);

    const envio = await apiConSesion<EnvioBultos>(page, "GET", `/api/v1/envios/${d.envioId}`);
    expect(envio.bultos.filter((b) => b.estado === "ASIGNADO").map((b) => b.codigo)).toEqual([d.c.codigos[0]]);
  });

  test("descargar la relación de vehículos", async ({ page }) => {
    await page.goto("/consola/rutas/vehiculos");
    await expect(page.getByRole("heading", { name: "Vehículos", exact: true })).toBeVisible();
    const descarga = page.waitForEvent("download");
    await page.getByRole("button", { name: "Descargar relación de vehículos" }).click();
    const archivo = await descarga;
    expect(archivo.suggestedFilename()).toMatch(/\.xlsx$/);
    // Playwright la deja en su carpeta temporal (fuera del repo) y la borra al cerrar el contexto.
    await archivo.delete();
  });
});
