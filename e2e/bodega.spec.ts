import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { anularConteosAbiertos, prepararBodega, type Preparado } from "./bodega-datos";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";

// Clasificación, retenidos e inventario de punta a punta (R32; plan 02.5-14). local y dev (e2e-dev): por API una cuenta
// DIRECTO nueva y una relación con el envío A (2 bultos) y el B (1 bulto), recibidos; por la consola se clasifica un
// bulto de A con la zona propuesta, se retiene B (sin zona) desde su detalle y se libera desde Retenidos con la zona
// propuesta (D-17), y un conteo filtrado por la cuenta deja el segundo bulto de A en «No encontrados» para retenerlo
// como no ubicado (D-10). Datos sintéticos; sin capturas, trazas ni video (la sesión y las URL firmadas no deben quedar
// en los reportes); los títulos no llevan datos personales.

const api = process.env.BASE_URL_API;

test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

type Zona = { id: string; nombre: string };
type ZonaEnvio = { zona_actual: Zona | null; zona_propuesta: Zona | null; requiere_zona: boolean };
type Envio = {
  zona: Zona | null;
  bultos: { id: string; codigo: string; estado: string }[];
  eventos: { tipo: string; payload: Record<string, unknown> }[];
};

/** Lector de código de barras en modo teclado: escribe el código y envía Enter en el campo enfocado. */
async function leerConLector(page: Page, codigo: string) {
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

/** Zona propuesta por la API para el envío (la única activa del municipio o la actual). */
async function zonaPropuesta(page: Page, envioId: string): Promise<Zona> {
  const z = await apiConSesion<ZonaEnvio>(page, "GET", `/api/v1/bodega/envios/${envioId}/zona`);
  expect(z.zona_propuesta, "el municipio de prueba debe tener una sola zona activa").not.toBeNull();
  return z.zona_propuesta!;
}

/** Fila de la tabla de Retenidos de la cuenta de la corrida con el bulto `codigo`. */
async function filaRetenido(page: Page, d: Preparado, codigo: string) {
  await page.goto(`/consola/bodega/retenidos?cuenta_id=${d.cuentaId}`);
  await expect(page.getByRole("heading", { name: "Retenidos", exact: true })).toBeVisible();
  return page.getByRole("table", { name: "Bultos retenidos" }).getByRole("row").filter({ hasText: codigo });
}

test.describe.serial("bodega: clasificar, retener, liberar y contar", () => {
  let d: Preparado;

  test("clasificar un bulto con la zona propuesta", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/consola");
    d = await prepararBodega(page);
    const zona = await zonaPropuesta(page, d.envioA);

    await page.getByRole("link", { name: "Clasificar", exact: true }).click();
    await expect(page).toHaveURL(/\/consola\/bodega\/clasificar/);
    await expect(page.getByRole("heading", { name: "Clasificar", exact: true })).toBeVisible();

    await leerConLector(page, d.c.codigosA[0]);
    await expect(page.getByRole("button", { name: "Confirmar zona" })).toBeEnabled();
    // La zona propuesta por la API viene preseleccionada (D-01).
    await expect(page.getByLabel("Zona", { exact: true })).toHaveText(zona.nombre);
    await page.getByRole("button", { name: "Confirmar zona" }).click();
    await expect(page.getByText(`Clasificado en ${zona.nombre}.`)).toBeVisible();
    await expect(page.getByText("1 de 2 bultos clasificados")).toBeVisible();
  });

  test("retener desde el detalle un envío sin clasificar y verlo en Retenidos", async ({ page }) => {
    await page.goto(`/consola/envios/${d.envioB}`);
    await page.getByRole("button", { name: "Retener", exact: true }).click();
    const retener = page.getByRole("dialog", { name: "Retener envío" });
    await retener.getByLabel("Motivo", { exact: true }).click();
    await page.getByRole("option", { name: "Retenido por solicitud de la cuenta", exact: true }).click();
    await retener.getByLabel("Observación", { exact: true }).fill("La cuenta pidió retenerlo (prueba e2e)");
    await retener.getByRole("button", { name: "Retener", exact: true }).click();
    const retenido = page.getByRole("dialog", { name: "Retenido" });
    await expect(retenido.getByText("Se retuvieron 1 de 1 bultos del envío.")).toBeVisible();
    await retenido.getByRole("button", { name: "Listo" }).click();
    await expect(retenido).toBeHidden();

    const fila = await filaRetenido(page, d, d.c.codigoB);
    await expect(fila).toHaveCount(1);
    // «Días retenido» es la primera columna; lo calcula la API.
    await expect(fila.getByRole("cell").first()).toHaveText("0");
    await expect(fila.getByText("Retenido por solicitud de la cuenta")).toBeVisible();
  });

  test("liberar desde Retenidos con la zona propuesta: el envío queda con zona y DESBLOQUEADO la lleva", async ({ page }) => {
    await page.goto("/consola");
    const zona = await zonaPropuesta(page, d.envioB);
    const fila = await filaRetenido(page, d, d.c.codigoB);
    await fila.getByRole("button", { name: `Desbloquear ${d.c.codigoB}` }).click();

    const liberar = page.getByRole("dialog", { name: "Liberar bulto" });
    // D-17: B no tiene zona, así que el diálogo pide la zona con la propuesta preseleccionada (aserción obligatoria).
    const selector = liberar.getByLabel("Zona", { exact: true });
    await expect(selector).toBeVisible();
    await expect(selector).toHaveText(zona.nombre);
    await liberar.getByLabel("Observación", { exact: true }).fill("Revisado con la cuenta: se puede despachar (prueba e2e)");
    await liberar.getByRole("button", { name: "Liberar", exact: true }).click();
    const liberado = page.getByRole("dialog", { name: "Liberado" });
    await expect(liberado.getByText(`Se liberó 1 bulto. Zona del envío: ${zona.nombre}.`)).toBeVisible();
    await liberado.getByRole("button", { name: "Listo" }).click();

    const envio = await apiConSesion<Envio>(page, "GET", `/api/v1/envios/${d.envioB}`);
    const zona_id = envio.zona?.id ?? null;
    expect(zona_id).not.toBeNull();
    expect(zona_id).toBe(zona.id);
    expect(envio.bultos.map((b) => b.estado)).toEqual(["DISPONIBLE_ASIGNACION"]);
    const desbloqueos = envio.eventos.filter((e) => e.tipo === "DESBLOQUEADO");
    expect(desbloqueos).toHaveLength(1);
    expect(desbloqueos[0]!.payload.zona_id).toBe(zona.id);
  });

  test("conteo filtrado por la cuenta: el no encontrado se retiene como no ubicado y el PDF se descarga", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto("/consola");
    // Restos de corridas anteriores (dev): la apertura con los mismos filtros respondería 409 CONTEO_YA_ABIERTO.
    await anularConteosAbiertos(page, d.cuentaId);

    await page.getByRole("link", { name: "Inventario", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Inventario", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Abrir conteo", exact: true }).click();
    const abrir = page.getByRole("dialog", { name: "Abrir conteo" });
    await abrir.getByRole("radio", { name: /Una cuenta/ }).click();
    await abrir.getByLabel("Cuenta", { exact: true }).click();
    await page.getByRole("option", { name: d.c.nombreCuenta, exact: true }).click();
    await abrir.getByRole("button", { name: "Abrir conteo", exact: true }).click();
    await expect(page).toHaveURL(/\/consola\/bodega\/conteos\/[0-9a-f-]{36}/);
    await expect(page.getByRole("heading", { name: /Conteo de inventario N\.º \d+/ })).toBeVisible();

    // Se leen el bulto 1 de A y el de B; el bulto 2 de A no se lee.
    await leerConLector(page, d.c.codigosA[0]);
    await expect(page.getByTestId("leidos")).toHaveText("1");
    await leerConLector(page, d.c.codigoB);
    await expect(page.getByTestId("leidos")).toHaveText("2");

    await page.getByRole("button", { name: "Cerrar conteo", exact: true }).click();
    await page.getByRole("alertdialog").or(page.getByRole("dialog")).getByRole("button", { name: "Cerrar conteo" }).click();
    await expect(page.getByRole("button", { name: "Descargar PDF" })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByRole("tab", { name: "Presentes (2)" })).toBeVisible();

    // «Descargar PDF»: la API responde una URL firmada que sirve un PDF.
    const respuestaPdf = page.waitForResponse((r) => /\/api\/v1\/inventario\/conteos\/[0-9a-f-]{36}\/pdf$/.test(r.url()));
    const pestana = page.context().waitForEvent("page");
    await page.getByRole("button", { name: "Descargar PDF" }).click();
    const r = await respuestaPdf;
    expect(r.status()).toBe(200);
    const { url } = (await r.json()) as { url: string };
    await (await pestana).close();
    const pdf = await page.request.get(url);
    expect(pdf.status()).toBe(200);
    expect(pdf.headers()["content-type"]).toMatch(/^application\/pdf/);

    // «No encontrados»: el bulto 2 de A; se retiene como no ubicado (D-10).
    await page.getByRole("tab", { name: "No encontrados (1)" }).click();
    const noEncontrados = page.getByRole("table", { name: "No encontrados" });
    await expect(noEncontrados.getByRole("row").filter({ hasText: d.c.codigosA[1] })).toHaveCount(1);
    await noEncontrados.getByRole("button", { name: /^Retener como no ubicado/ }).click();
    const retener = page.getByRole("dialog", { name: "Retener bulto no ubicado" });
    await expect(retener.getByLabel("Motivo", { exact: true })).toHaveValue("No ubicado en conteo");
    await retener.getByRole("button", { name: "Retener", exact: true }).click();
    const retenido = page.getByRole("dialog", { name: "Retenido" });
    await expect(retenido.getByText("El bulto quedó retenido como no ubicado en conteo.")).toBeVisible();
    await retenido.getByRole("button", { name: "Listo" }).click();
    await expect(page.getByText(/retenido como no ubicado en conteo\.$/)).toBeVisible();

    const fila = await filaRetenido(page, d, d.c.codigosA[1]);
    await expect(fila).toHaveCount(1);
    await expect(fila.getByText("No ubicado en conteo")).toBeVisible();
  });
});
