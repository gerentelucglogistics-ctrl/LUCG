import fs from "node:fs";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import { importar, nuevaMarca } from "./cruce-datos";
import { escribir, hoyBogota } from "./recepcion-datos";
import { claveSesion, sesionPorApi } from "./sesion";
import {
  aLas,
  capturar,
  crearCuentaAliada,
  crearCuentaDirecta,
  crearTarifa,
  envioPorReferencia,
  exigirGeneralLocal,
  guias,
  mesAnterior,
  soloBase,
  sumarExcel,
} from "./tarifas-datos";

// Tarifas de punta a punta por la consola, con API, worker y base reales (R60; plan 05.1-23). local y dev: cada corrida usa
// sus propias cuentas, una DIRECTO «E2E Tarifas …» y una aliada «IMILE E2E Tarifas …», ficticias y con montos inventados.
// La tarifa general solo se prueba en local (D-05, T-5.1-56). Sin capturas, trazas ni video: guardan tokens (T-5.1-57).
// Las pruebas «E3», «E4», «E5» y «E7 overflow» son los respaldos del UI-SPEC; E4 siembra 600 envíos y corre solo en local.

const api = process.env.BASE_URL_API;
const bodega = { email: process.env.E2E_USER_BODEGA, password: process.env.E2E_PASS_BODEGA };
/** Contra dev, la lista de facturables y su verificación tardan más que la espera por defecto. */
const LENTO = { timeout: 20_000 };

test.use({ screenshot: "off", trace: "off", video: "off" });
test.setTimeout(240_000);

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

/** Fecha corta como la escribe la consola: «23 dic 2026». */
const fecha = (dia: string) => {
  const [a, m, d] = dia.split("-").map(Number);
  return `${d} ${["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"][m! - 1]} ${a}`;
};

const titulo = (page: Page, nombre: string) => page.getByRole("heading", { level: 1, name: nombre, exact: true });
/** El texto, dentro del contenido (el menú y los filtros repiten algunos). */
const texto = (page: Page, t: string | RegExp) => page.getByRole("main").getByText(t, { exact: true });
const dialogo = (page: Page, nombre: string | RegExp) =>
  page.getByRole("dialog", { name: nombre }).or(page.getByRole("alertdialog", { name: nombre }));
const valorPrecio = (page: Page) => page.getByTestId("valor-precio");
const historialPrecio = (page: Page) => page.getByRole("list", { name: "Historial del precio" }).getByRole("listitem");

async function elegir(page: Page, etiqueta: string, opcion: string) {
  await page.getByRole("main").getByRole("combobox", { name: etiqueta, exact: true }).click();
  await page.getByRole("option", { name: opcion, exact: true }).click();
}

const campoTarifa = (page: Page, etiqueta: string) => page.getByRole("textbox", { name: etiqueta, exact: true });

/** Ni la página ni el contenido se desplazan a lo ancho en los anchos de la UI-SPEC. Deja la vista como estaba. */
async function sinDesplazamiento(page: Page, pantalla: string) {
  const antes = page.viewportSize()!;
  for (const width of [412, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    const sobra = await page.evaluate(() =>
      [document.documentElement, document.querySelector("main")!].map((e) => e.scrollWidth - e.clientWidth),
    );
    expect(sobra, `${pantalla} a ${width} px: píxeles de más (página, contenido)`).toEqual([0, 0]);
  }
  await page.setViewportSize(antes);
}

/** «Asignar tarifa» con la única tarifa que hay, ya elegida. */
async function asignar(page: Page, efecto: string) {
  const d = dialogo(page, "Asignar tarifa");
  await expect(d.getByText(efecto, { exact: true })).toBeVisible(LENTO);
  await d.getByLabel("Motivo", { exact: true }).fill("Envíos aceptados antes de cargar la tarifa de prueba.");
  await d.getByRole("button", { name: "Asignar tarifa", exact: true }).click();
  await expect(d).toHaveCount(0, { timeout: 60_000 });
}

/** La primera tarifa de la cuenta, desde hoy, por su pestaña. `llenar` escribe los valores en el formulario. */
async function crearPrimeraTarifaPorPantalla(page: Page, cuentaId: string, llenar: () => Promise<void>) {
  await page.goto(`/consola/cuentas/${cuentaId}?pestana=tarifas`);
  await page.getByRole("button", { name: "Nueva tarifa", exact: true }).click();
  await expect(texto(page, "Puede empezar hoy.")).toBeVisible();
  await page.getByLabel("Vigente desde", { exact: true }).fill(hoyBogota());
  await llenar();
  await page.getByRole("button", { name: "Revisar tarifa", exact: true }).click();
  const revision = dialogo(page, "Guardar tarifa");
  await expect(revision).toContainText(`Rige desde el ${fecha(hoyBogota())}.`);
  await revision.getByRole("button", { name: "Guardar tarifa", exact: true }).click();
  await expect(texto(page, `Tarifa guardada. Rige desde el ${fecha(hoyBogota())}.`)).toBeVisible(LENTO);
}

test("cuenta directa: crear la tarifa, pesar y corregirla cambia el precio con su historial", async ({
  page,
  browser,
  baseURL,
  request,
}) => {
  await page.goto("/consola");
  const cuenta = await crearCuentaDirecta(page, nuevaMarca());

  await crearPrimeraTarifaPorPantalla(page, cuenta.id, async () => {
    await campoTarifa(page, "Precio base por envío ($)").fill("8000");
    await campoTarifa(page, "Bulto adicional ($, opcional)").fill("2000");
    await campoTarifa(page, "Kilo adicional ($, opcional)").fill("500");
    await campoTarifa(page, "Kilos incluidos en el precio base").fill("5");
    await campoTarifa(page, "Devolución ($, opcional)").fill("4000");
    await page.getByRole("button", { name: "Agregar excepción", exact: true }).click();
    // Nace con los valores de arriba; solo cambia el precio base.
    await page.getByRole("group", { name: "Excepción 1" }).getByRole("combobox", { name: "Destino" }).click();
    await page.getByRole("option", { name: /^turbo$/i }).click();
    await page.getByRole("textbox", { name: /^Precio base por envío \(\$\) de turbo$/i }).fill("10000");
  });
  const tarifaUrl = page.url();
  await expect(page.getByRole("table", { name: "Valores de la tarifa" })).toContainText("$ 10.000");

  await page.goto("/consola/envios/nuevo");
  await elegir(page, "Cuenta", cuenta.nombre);
  await page.getByLabel("Peso total (kg, opcional)").fill("7,2");
  await page.getByLabel("Destinatario", { exact: true }).fill("Destinatario de prueba");
  await page.getByLabel("Teléfono", { exact: true }).fill("3000000000");
  await page.getByLabel("Dirección", { exact: true }).fill("Calle 1 # 1-1");
  await page.getByLabel("Municipio", { exact: true }).fill("Turbo");
  await page.getByRole("button", { name: "Crear envío", exact: true }).click();
  await expect(texto(page, "Precio: $ 11.500, antes de impuestos")).toBeVisible(LENTO);
  const guia = (await page.getByTestId("resultado-captura").getByText(/guía LUCG/).innerText()).split("guía LUCG ")[1]!;
  const envioUrl = `/consola/envios/${await envioPorReferencia(page, guia.trim())}`;

  await page.goto(envioUrl);
  await expect(valorPrecio(page)).toHaveText("$ 11.500");
  const desglose = page.getByTestId("desglose-precio");
  await expect(desglose).toContainText("Precio base, hasta 5 kg$ 10.000");
  await expect(desglose).toContainText("3 kilos adicionales × $ 500$ 1.500");
  await expect(desglose).toContainText("Total$ 11.500");
  await expect(
    texto(page, "Pesa 7,2 kg: 2,2 kg por encima de los incluidos se cobran como 3."),
  ).toBeVisible();
  await expect(page.getByRole("link", { name: /^De la cuenta, desde el .+ · turbo$/i })).toBeVisible();

  await page.getByRole("button", { name: /^Corregir peso de la guía / }).click();
  const peso = dialogo(page, "Corregir peso");
  await peso.getByLabel("Peso total (kg)", { exact: true }).fill("9");
  await peso.getByRole("button", { name: "Guardar peso", exact: true }).click();
  await expect(texto(page, "Peso guardado: 9 kg. Precio: $ 11.500 → $ 12.000.")).toBeVisible(LENTO);
  await expect(valorPrecio(page)).toHaveText("$ 12.000");

  await page.goto(tarifaUrl);
  await page.getByRole("button", { name: "Corregir tarifa", exact: true }).click();
  await page.getByRole("textbox", { name: /^Precio base por envío \(\$\) de turbo$/i }).fill("9000");
  const motivo = "El precio de Turbo de la prueba se digitó mal.";
  await page.getByLabel("Motivo", { exact: true }).fill(motivo);
  await page.getByRole("button", { name: "Revisar corrección", exact: true }).click();
  const correccion = dialogo(page, "Corregir tarifa");
  await expect(correccion).toContainText(/turbo · Precio base: .*\$ 10\.000.*\$ 9\.000/i);
  await expect(correccion.getByText("Cambia el precio de 1 envío.", { exact: true })).toBeVisible();
  await expect(correccion.getByText("Su precio pasa de $ 12.000 a $ 11.000.", { exact: true })).toBeVisible();
  await correccion.getByRole("button", { name: "Corregir y recalcular", exact: true }).click();
  await expect(texto(page, "Tarifa corregida. Cambió el precio de 1 envío.")).toBeVisible(LENTO);
  await expect(texto(page, "Corregida: cambió el precio de 1 envío")).toBeVisible();
  await expect(texto(page, `Motivo: ${motivo}`)).toBeVisible();

  await page.goto(envioUrl);
  await expect(valorPrecio(page)).toHaveText("$ 11.000");
  // La más reciente arriba: la corrección, el peso y el precio inicial.
  await expect(historialPrecio(page)).toHaveCount(3);
  await expect(historialPrecio(page).nth(0)).toContainText("Tarifa corregida");
  await expect(historialPrecio(page).nth(0)).toContainText(motivo);
  await expect(historialPrecio(page).nth(1)).toContainText("Peso corregido, de 7,2 kg a 9 kg");
  await expect(historialPrecio(page).nth(2)).toContainText("Precio inicial: $ 11.500");

  // D-16: bodega no ve precios. Sin un usuario de bodega de e2e, esta parte se omite.
  if (!bodega.email || !bodega.password) {
    test.info().annotations.push({ type: "omitido", description: "sin E2E_USER_BODEGA: no se miró el envío como bodega" });
    return;
  }
  const sesion = await sesionPorApi(request, { email: bodega.email, password: bodega.password });
  const localStorage = [{ name: claveSesion(process.env.E2E_SUPABASE_URL!), value: JSON.stringify(sesion) }];
  const contexto = await browser.newContext({
    baseURL,
    storageState: { cookies: await page.context().cookies(), origins: [{ origin: new URL(baseURL!).origin, localStorage }] },
  });
  try {
    const deBodega = await contexto.newPage();
    await deBodega.goto(envioUrl);
    await expect(deBodega.getByRole("button", { name: /^Corregir peso de la guía / })).toBeVisible(LENTO);
    await expect(deBodega.getByRole("heading", { name: "Precio", exact: true })).toHaveCount(0);
  } finally {
    await contexto.close();
  }
});

test("aliado: lo aceptado antes de la tarifa se asigna, se confirma el mes y el mes en curso espera", async ({ page }) => {
  await page.goto("/consola");
  const cuenta = await crearCuentaAliada(page, nuevaMarca());
  const antes = mesAnterior();
  const [g1, g2, g3, g4] = guias(cuenta.marca, 4) as [string, string, string, string];
  await importar(page, cuenta, "llegada", aLas([g1, g2, g3], antes.llegada, "05:00:00"));
  await importar(page, cuenta, "entregas", aLas([g1, g2, g3], antes.entrega, "09:00:00"));

  await page.goto(`/consola/envios/${await envioPorReferencia(page, g1)}`);
  await expect(valorPrecio(page)).toHaveText("—");
  await expect(texto(page, "Sin tarifa")).toBeVisible();
  await expect(texto(page, "La cuenta no tiene tarifa")).toBeVisible();

  await crearPrimeraTarifaPorPantalla(page, cuenta.id, async () => {
    await campoTarifa(page, "Precio base por envío ($)").fill("8000");
  });

  await page.getByRole("link", { name: "Precios por resolver", exact: true }).click();
  await expect(titulo(page, "Precios por resolver")).toBeVisible();
  await elegir(page, "Cuenta", cuenta.nombre);
  await elegir(page, "Aviso", "Sin tarifa");
  const tabla = page.getByRole("table", { name: "Precios por resolver" });
  const filas = tabla.getByRole("row").filter({ hasText: "Aceptado antes de la primera tarifa" });
  await expect(filas).toHaveCount(3, LENTO);
  await sinDesplazamiento(page, "Precios por resolver");

  // Uno, desde su detalle.
  await filas.first().getByRole("link").click();
  await expect(texto(page, "Aceptado antes de la primera tarifa")).toBeVisible();
  await page.getByRole("button", { name: /^Asignar tarifa a la guía / }).click();
  await asignar(page, "Precio: $ 8.000");
  await expect(texto(page, "Tarifa asignada a 1 envío.")).toBeVisible();
  await expect(valorPrecio(page)).toHaveText("$ 8.000");

  // Los otros dos, juntos.
  await page.goto(`/consola/reportes/precios?cuenta_id=${cuenta.id}&aviso=SIN_TARIFA`);
  await expect(filas).toHaveCount(2, LENTO);
  await page.getByRole("button", { name: "Asignar tarifa a los 2", exact: true }).click();
  await asignar(page, "Total de los 2 envíos: $ 16.000");
  await expect(texto(page, "Tarifa asignada a 2 envíos.")).toBeVisible();
  await expect(page.getByText("Ningún envío coincide", { exact: true })).toBeVisible(LENTO);

  // Sin mes en la URL, abre en el anterior: es el que hay por cobrar.
  await page.goto(`/consola/reportes/facturables?cuenta_id=${cuenta.id}`);
  await expect(page).toHaveURL(new RegExp(`periodo=${antes.periodo}`), LENTO);
  const total = texto(page, "$ 24.000").first();
  await expect(total).toBeVisible(LENTO);

  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Descargar borrador", exact: true }).click();
  const libro = fs.readFileSync(await (await descarga).path());
  expect(sumarExcel(libro)).toEqual({ filas: 3, total: 24_000 });

  await page.getByRole("button", { name: "Confirmar lista", exact: true }).click();
  const confirmacion = dialogo(page, /^Confirmar facturables de /);
  await expect(confirmacion).toContainText("Total: $ 24.000, antes de impuestos.");
  await confirmacion.getByRole("button", { name: "Confirmar lista", exact: true }).click();
  await expect(texto(page, "Lista de facturables confirmada.")).toBeVisible(LENTO);
  await expect(total).toBeVisible();

  // Hoy: el mes en curso muestra su total y todavía no se puede confirmar.
  const hoy = hoyBogota();
  await importar(page, cuenta, "llegada", aLas([g4], hoy, "00:01:00"));
  await importar(page, cuenta, "entregas", aLas([g4], hoy, "00:02:00"));
  await page.goto(`/consola/reportes/facturables?cuenta_id=${cuenta.id}&periodo=${hoy.slice(0, 7)}`);
  await expect(texto(page, "$ 8.000").first()).toBeVisible(LENTO);
  await expect(
    page.getByRole("list", { name: "Verificación previa" }).getByRole("listitem").filter({ hasText: "El mes aún no termina" }),
  ).toContainText("Bloquea la confirmación");
  await expect(page.getByRole("button", { name: "Confirmar lista", exact: true })).toBeDisabled();
});

test("la tarifa general se programa y la toma una cuenta sin tarifa propia", async ({ page }) => {
  const proyecto = test.info().project.name;
  test.skip(proyecto !== "local", "la tarifa general es única y afecta a todas las cuentas: solo contra la base local");
  exigirGeneralLocal(proyecto);

  await page.goto("/consola/tarifas/general");
  await page.getByRole("button", { name: "Nueva tarifa", exact: true }).click();
  await expect(titulo(page, "Nueva tarifa general")).toBeVisible();
  // Una corrida anterior pudo dejar una vigente o una programada: la fecha mínima la da la pantalla.
  const vigencia = page.getByLabel("Vigente desde", { exact: true });
  await expect(vigencia).toHaveAttribute("min", /\d{4}-\d{2}-\d{2}/);
  const desde = (await vigencia.getAttribute("min"))!;
  await vigencia.fill(desde);
  // El formulario parte de la última: el precio tiene que ser otro.
  const base = campoTarifa(page, "Precio base por envío ($)");
  await base.fill((await base.inputValue()) === "7.000" ? "7500" : "7000");
  await page.getByRole("button", { name: "Revisar tarifa", exact: true }).click();
  const revision = dialogo(page, /^(Guardar|Programar) tarifa$/);
  await expect(revision).toContainText(/Aplica a \d+ cuentas? sin tarifa propia\./);
  await revision.getByRole("button", { name: /^(Guardar|Programar) tarifa$/ }).click();
  await expect(texto(page, `Tarifa guardada. Rige desde el ${fecha(desde)}.`)).toBeVisible(LENTO);
  await expect(titulo(page, "Tarifa general")).toBeVisible();

  const cuenta = await crearCuentaDirecta(page, nuevaMarca());
  await page.goto(`/consola/cuentas/${cuenta.id}?pestana=tarifas`);
  await expect(page.getByText("Esta cuenta no tiene tarifa propia: se le cobra la tarifa general.")).toBeVisible(LENTO);
  await page.getByRole("link", { name: "Ver tarifa general", exact: true }).click();
  await expect(page.getByRole("table", { name: "Historial" })).toContainText(fecha(desde));
  const envio = await capturar(page, cuenta.id);
  await page.goto(`/consola/envios/${envio.id}`);
  await expect(valorPrecio(page)).toHaveText(/^\$ \d/);
  await expect(page.getByRole("link", { name: /^General, desde el / })).toBeVisible();
});

test.describe("en un teléfono", () => {
  test.use({ viewport: { width: 412, height: 915 }, hasTouch: true });

  test("E3 overflow: con nueve excepciones la revisión se desplaza por dentro y sus dos botones se tocan", async ({
    page,
  }) => {
    await page.goto("/consola");
    const cuenta = await crearCuentaDirecta(page, nuevaMarca());
    const catalogo = await apiConSesion<{ municipio: string; zona_id: string | null }[]>(
      page,
      "GET",
      "/api/v1/tarifas/destinos",
    );
    const municipios = catalogo.filter((d) => d.zona_id === null).map((d) => d.municipio);
    expect(municipios).toHaveLength(9);

    await page.goto(`/consola/cuentas/${cuenta.id}/tarifas/nueva`);
    await page.getByLabel("Vigente desde", { exact: true }).fill(hoyBogota());
    await campoTarifa(page, "Precio base por envío ($)").fill("8000");
    await campoTarifa(page, "Kilo adicional ($, opcional)").fill("500");
    await campoTarifa(page, "Kilos incluidos en el precio base").fill("5");
    const agregar = page.getByRole("button", { name: "Agregar excepción", exact: true });
    for (const [i, municipio] of municipios.entries()) {
      await agregar.tap();
      await page.getByRole("group", { name: `Excepción ${i + 1}` }).getByRole("combobox", { name: "Destino" }).click();
      await page.getByRole("option", { name: municipio, exact: true }).click();
    }
    await expect(agregar).toBeDisabled();

    const revisar = page.getByRole("button", { name: "Revisar tarifa", exact: true });
    await revisar.tap();
    const revision = dialogo(page, "Guardar tarifa");
    const volver = revision.getByRole("button", { name: "Volver", exact: true });
    const guardar = revision.getByRole("button", { name: "Guardar tarifa", exact: true });
    // Todos los destinos y las nueve excepciones.
    const destinos = revision.getByRole("listitem");
    await expect(destinos).toHaveCount(10);
    const desplazables = () =>
      revision.evaluate(
        (d) =>
          [d, ...d.querySelectorAll("*")].filter(
            (e) => e.scrollHeight > e.clientHeight + 1 && /auto|scroll/.test(getComputedStyle(e).overflowY),
          ).length,
      );
    await expect.poll(desplazables).toBeGreaterThan(0);
    await expect(destinos.last()).not.toBeInViewport();
    await destinos.last().scrollIntoViewIfNeeded();
    await expect(destinos.last()).toBeInViewport();
    // Con la lista al final, el pie sigue entero en la pantalla.
    await expect(volver).toBeInViewport({ ratio: 1 });
    await expect(guardar).toBeInViewport({ ratio: 1 });
    await volver.tap();
    await expect(revision).toHaveCount(0);
    await revisar.tap();
    await guardar.tap();
    await expect(texto(page, `Tarifa guardada. Rige desde el ${fecha(hoyBogota())}.`)).toBeVisible(LENTO);

    await sinDesplazamiento(page, "detalle de la tarifa");
    await page.goto(`/consola/cuentas/${cuenta.id}?pestana=tarifas`);
    // En el teléfono la tabla de valores son tarjetas.
    await expect(page.getByRole("list", { name: "Valores de la tarifa" })).toContainText(municipios[8]!);
    await sinDesplazamiento(page, "pestaña «Tarifas»");
  });
});

test("E4 overflow: 600 envíos sin tarifa salen paginados y se asignan en una sola acción", async ({ page }) => {
  test.skip(test.info().project.name !== "local", "el caso de volumen corre solo contra la base local");
  test.setTimeout(420_000);
  await page.goto("/consola");
  const cuenta = await crearCuentaAliada(page, nuevaMarca());
  const antes = mesAnterior();
  const referencias = guias(cuenta.marca, 600);
  await importar(page, cuenta, "llegada", aLas(referencias.slice(0, 300), antes.llegada, "05:00:00"));
  await importar(page, cuenta, "llegada", aLas(referencias.slice(300), antes.llegada, "05:00:00"));
  await crearTarifa(page, cuenta.id, soloBase(8_000));

  type PorResolver = { total: number; items: { motivo: string }[] };
  const porResolver = (posicion: number) =>
    apiConSesion<PorResolver>(
      page,
      "GET",
      `/api/v1/tarifas/por-resolver?cuenta_id=${cuenta.id}&aviso=SIN_TARIFA&limite=500&posicion=${posicion}`,
    );
  const [primera, resto] = [await porResolver(0), await porResolver(500)];
  expect(primera.total).toBe(600);
  const motivos = [...primera.items, ...resto.items].map((i) => i.motivo);
  expect(motivos).toHaveLength(600);
  expect(new Set(motivos)).toEqual(new Set(["ANTERIOR_A_LA_TARIFA"]));

  await page.setViewportSize({ width: 412, height: 915 });
  await page.goto(`/consola/reportes/precios?cuenta_id=${cuenta.id}&aviso=SIN_TARIFA`);
  const paginas = page.getByRole("navigation", { name: "Paginación" });
  await expect(paginas).toContainText("1–50 de 600", LENTO);
  await paginas.getByRole("button", { name: "Siguiente" }).click();
  await expect(paginas).toContainText("51–100 de 600", LENTO);
  await sinDesplazamiento(page, "Precios por resolver con 600 envíos");

  await page.getByRole("button", { name: "Asignar tarifa a los 600", exact: true }).click();
  await expect(
    dialogo(page, "Asignar tarifa").getByText(`Se asigna la misma tarifa a 600 envíos sin tarifa de ${cuenta.nombre}.`),
  ).toBeVisible(LENTO);
  await asignar(page, "Total de los 600 envíos: $ 4.800.000");
  await expect(texto(page, "Tarifa asignada a 600 envíos.")).toBeVisible();
  await expect(page.getByText("Ningún envío coincide", { exact: true })).toBeVisible(LENTO);
  expect((await porResolver(0)).total).toBe(0);
});

test("E5 overflow: un historial de veinte cambios se lee entero sin ensanchar la página", async ({ page }) => {
  await page.goto("/consola");
  const cuenta = await crearCuentaDirecta(page, nuevaMarca());
  // Con kilo adicional desde el primer kilo, cada peso distinto es otro precio.
  await crearTarifa(page, cuenta.id, { ...soloBase(8_000), kilos_incluidos: 1, kilo_adicional: 500 });
  const envio = await capturar(page, cuenta.id, { peso: "1" });
  for (let peso = 2; peso <= 21; peso++) {
    await escribir(page, "POST", "/api/v1/bodega/pesos", { envio_id: envio.id, peso: String(peso) });
  }

  await page.setViewportSize({ width: 412, height: 915 });
  await page.goto(`/consola/envios/${envio.id}`);
  const cambios = historialPrecio(page);
  await expect(cambios).toHaveCount(21, LENTO);
  await expect(cambios.first()).toContainText("Peso corregido, de 20 kg a 21 kg");
  await expect(cambios.nth(19)).toContainText("Peso corregido, de 1 kg a 2 kg");
  await expect(cambios.last()).toContainText("Precio inicial: $ 8.000");
  // Ninguna entrada se sale de la pantalla ni recorta su texto.
  const cortadas = await cambios.evaluateAll((entradas) =>
    entradas.filter((e) => e.scrollWidth > e.clientWidth || e.getBoundingClientRect().right > window.innerWidth),
  );
  expect(cortadas).toHaveLength(0);
  await cambios.last().scrollIntoViewIfNeeded();
  await expect(cambios.last()).toBeInViewport();
  await sinDesplazamiento(page, "envío con veinte cambios de precio");
});

test("E7 overflow: un total de diez cifras cabe en su tarjeta sin cortarse ni partirse", async ({ page }) => {
  await page.goto("/consola");
  const cuenta = await crearCuentaAliada(page, nuevaMarca());
  await crearTarifa(page, cuenta.id, soloBase(1_000_000_000));
  const hoy = hoyBogota();
  const [guia] = guias(cuenta.marca, 1) as [string];
  await importar(page, cuenta, "llegada", aLas([guia], hoy, "00:01:00"));
  await importar(page, cuenta, "entregas", aLas([guia], hoy, "00:02:00"));

  await page.setViewportSize({ width: 412, height: 915 });
  await page.goto(`/consola/reportes/facturables?cuenta_id=${cuenta.id}&periodo=${hoy.slice(0, 7)}`);
  // La primera es la de la tarjeta «Total»: va antes de las tablas.
  const cifra = texto(page, "$ 1.000.000.000").first();
  await expect(cifra).toBeVisible(LENTO);
  const medida = await cifra.evaluate((e) => {
    const rango = document.createRange();
    rango.selectNodeContents(e);
    const tarjeta = e.parentElement!;
    return {
      lineas: rango.getClientRects().length,
      sobra: tarjeta.scrollWidth - tarjeta.clientWidth,
      dentro: rango.getBoundingClientRect().right <= tarjeta.getBoundingClientRect().right,
      etiqueta: tarjeta.firstElementChild?.textContent,
    };
  });
  expect(medida).toEqual({ lineas: 1, sobra: 0, dentro: true, etiqueta: "Total" });
  await sinDesplazamiento(page, "Facturables");
});
