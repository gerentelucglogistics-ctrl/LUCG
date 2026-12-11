import { execFileSync } from "node:child_process";
import path from "node:path";
import type { Locator, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import { crearCuenta, csvRelacion, hoyBogota, nuevaCorrida, type Corrida } from "./recepcion-datos";

// Relación de llegada, recepción por escaneo y acta de punta a punta (R30, R31; plan 02.3-17).
// local: cuenta DIRECTO nueva por API, subida de la relación por la consola, recepción con lector (keyboard.type +
// Enter) y con la cámara falsa de Chromium (codigo128.y4m), un dañado con foto, un sobrante y un faltante, cierre y acta
// con PDF y correo ENVIADA (worker con CORREO_PROVEEDOR=memoria); al final el CLI adelanta el reloj y el acta queda
// ACEPTADA_TACITA. dev (e2e-dev): lo mismo sin la cámara ni el CLI; los correos van a la dirección de prueba del
// proveedor (ADR-025) y la aceptación tácita en dev la verifica el plan 18 con `just recepcion-dev`.
// Sin capturas, trazas ni video: la sesión y las URL firmadas no deben quedar en los reportes (T-2.3-71).

const api = process.env.BASE_URL_API;
const FOTO = path.resolve(__dirname, "fixtures/foto-exif6.jpg");
const CAMARA = path.resolve(__dirname, "fixtures/codigo128.y4m");
/** El CLI solo corre contra la base local (T-2.3-73): la guardia del propio CLI exige APP_ENV local, test o dev. */
const conCamaraYCli = () => test.info().project.name === "local";

test.use({
  screenshot: "off",
  trace: "off",
  video: "off",
  permissions: ["camera"],
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-video-capture=${CAMARA}`],
  },
});

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

type Acta = {
  estado: string;
  vence_en: string | null;
  pdf_listo: boolean;
  totales: { esperados: number; recibidos: number; faltantes: number; sobrantes: number; danados: number };
  notificacion: { estado: string } | null;
};

async function elegir(page: Page, etiqueta: string, opcion: string | RegExp, ambito: Page | Locator = page) {
  await ambito.getByLabel(etiqueta, { exact: true }).click();
  await page.getByRole("option", { name: opcion }).click();
}

/** Lector de código de barras en modo teclado: escribe el código y envía Enter en el campo enfocado. */
async function leerConLector(page: Page, codigo: string) {
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

const cifra = (page: Page, clave: string) => page.getByTestId(`cifra-${clave}`);
/** `<section>` cuyo título es `titulo` (Últimas lecturas en la recepción, Totales en el acta). */
const seccion = (page: Page, titulo: string) => page.locator("section").filter({ has: page.getByRole("heading", { name: titulo }) });

async function subirRelacion(page: Page, c: Corrida): Promise<string> {
  await page.goto("/consola/relaciones");
  await expect(page.getByRole("heading", { name: "Relaciones de llegada" })).toBeVisible();
  await elegir(page, "Cuenta de la relación", c.nombreCuenta);
  await page.getByLabel("Fecha anunciada de llegada").fill(hoyBogota());
  await page.locator('input[type="file"]').setInputFiles({ name: `${c.prefijo}.csv`, mimeType: "text/csv", buffer: csvRelacion(c) });
  await expect(page.getByTestId("archivo-nombre")).toHaveText(`${c.prefijo}.csv`);
  await page.getByRole("button", { name: "Subir relación", exact: true }).click();
  await expect(page).toHaveURL(/\/consola\/relaciones\/[0-9a-f-]{36}/);
  return new URL(page.url()).pathname.split("/").pop()!;
}

test("relación, recepción por lector y cámara, dañado, sobrante, faltante, acta, correo y aceptación", async ({ page }) => {
  test.setTimeout(240_000);
  const c = nuevaCorrida(conCamaraYCli());
  await page.goto("/consola");
  const cuentaId = await crearCuenta(page, c);

  // 1. Relación: la API la procesa en el worker; la ficha se actualiza sola hasta quedar abierta con 5 bultos.
  const relacionId = await subirRelacion(page, c);
  await expect(page.getByText(/Estado:\s*Abierta/)).toBeVisible({ timeout: 60_000 });
  await expect(cifra(page, "esperados")).toHaveText("5");
  const relacion = await apiConSesion<{ cuenta_id: string; envios_creados: number; filas_error: number }>(
    page,
    "GET",
    `/api/v1/relaciones/${relacionId}`,
  );
  expect(relacion).toMatchObject({ cuenta_id: cuentaId, envios_creados: 3, filas_error: 0 });

  // 2. Recepción.
  await page.getByRole("link", { name: "Iniciar recepción" }).click();
  await expect(page).toHaveURL(new RegExp(`/consola/recepcion/${relacionId}`));
  await expect(page.getByRole("heading", { name: `Recepción de ${c.nombreCuenta}` })).toBeVisible();

  if (conCamaraYCli()) {
    // Cámara falsa: reproduce el Code 128 de LUCG-PRUEBA-01-1, el bulto del envío 1.
    await page.getByRole("button", { name: "Usar cámara" }).click();
    await expect(cifra(page, "recibidos")).toHaveText("1", { timeout: 30_000 });
    await page.getByRole("button", { name: "Cerrar cámara" }).click();
  } else {
    await leerConLector(page, c.codigoUno);
    await expect(page.getByText(`Recibido: ${c.codigoUno}`)).toBeVisible();
  }
  await expect(cifra(page, "recibidos")).toHaveText("1");

  // ME-01 (D-05): la referencia de un envío con código propio en cada bulto no recibe nada; pide el rótulo de la caja.
  await leerConLector(page, `${c.prefijo}-2`);
  await expect(page.getByText(/lee el rótulo de la caja/)).toBeVisible();
  await expect(cifra(page, "recibidos")).toHaveText("1");

  // Lector: envío 2 completo (el segundo bulto se marca dañado con foto) y el primer bulto del envío 3.
  await leerConLector(page, c.codigosDos[0]);
  await expect(page.getByText(`Recibido: ${c.codigosDos[0]}`)).toBeVisible();
  await leerConLector(page, c.codigosDos[1]);
  await expect(page.getByText(`Recibido: ${c.codigosDos[1]}`)).toBeVisible();
  // Botón del aviso de la última lectura; los de «Últimas lecturas» se llaman «Marcar dañado <código>».
  await page.getByRole("button", { name: "Marcar dañado", exact: true }).click();
  const dano = page.getByRole("dialog", { name: "Marcar dañado" });
  await elegir(page, "Causa", "Bulto dañado", dano);
  await elegir(page, "Origen", "Aliado o tercero", dano);
  await dano.getByLabel("Foto del daño").setInputFiles(FOTO);
  await expect(dano.getByText("foto-exif6.jpg")).toBeVisible();
  await dano.getByLabel("Observación").fill("Caja aplastada en una esquina (prueba e2e)");
  await dano.getByRole("button", { name: "Registrar daño" }).click();
  await expect(dano).toBeHidden({ timeout: 30_000 });
  await expect(page.getByText(`Daño registrado: ${c.codigosDos[1]}`)).toBeVisible();
  await expect(cifra(page, "danados")).toHaveText("1");

  await leerConLector(page, c.codigosTres[0]);
  await expect(page.getByText(`Recibido: ${c.codigosTres[0]}`)).toBeVisible();

  // Sobrante: un código que no está en la relación abre el diálogo solo.
  await leerConLector(page, c.sobrante);
  const sobrante = page.getByRole("dialog", { name: "Registrar sobrante" });
  await expect(sobrante).toBeVisible();
  await expect(sobrante.getByLabel("Código leído")).toHaveValue(c.sobrante);
  await sobrante.getByLabel("Observación (opcional)").fill("Bulto sin rótulo de la relación (prueba e2e)");
  await sobrante.getByRole("button", { name: "Registrar sobrante" }).click();
  await expect(sobrante).toBeHidden();
  await expect(cifra(page, "sobrantes")).toHaveText("1");
  await expect(cifra(page, "faltantes")).toHaveText("1");
  await expect(seccion(page, "Últimas lecturas").getByText(c.codigosTres[0], { exact: true })).toBeVisible();

  // 3. Cierre: el acta se emite y la consola navega a su ficha.
  await page.getByRole("button", { name: "Cerrar recepción y emitir acta" }).click();
  await page.getByRole("alertdialog").or(page.getByRole("dialog")).getByRole("button", { name: "Emitir acta" }).click();
  await expect(page).toHaveURL(/\/consola\/actas\/[0-9a-f-]{36}/);
  const actaId = new URL(page.url()).pathname.split("/").pop()!;
  await expect(page.getByRole("heading", { name: /Acta de recepción N\.º \d+/ })).toBeVisible();

  const totales = seccion(page, "Totales");
  const total = (termino: string) => totales.locator("dt", { hasText: new RegExp(`^${termino}$`) }).locator("xpath=following-sibling::dd[1]");
  await expect(total("Esperados")).toHaveText("5");
  await expect(total("Faltantes")).toHaveText("1");
  await expect(total("Sobrantes")).toHaveText("1");
  await expect(total("Dañados")).toHaveText("1");

  // 4. El worker genera el PDF y envía el correo; el plazo de aceptación tácita empieza con el envío.
  const leerActa = () => apiConSesion<Acta>(page, "GET", `/api/v1/actas/${actaId}`);
  await expect
    .poll(async () => {
      const a = await leerActa();
      return { pdf: a.pdf_listo, correo: a.notificacion?.estado ?? null };
    }, { timeout: 90_000, intervals: [1_000, 2_000, 5_000] })
    .toEqual({ pdf: true, correo: "ENVIADA" });
  const acta = await leerActa();
  expect(acta.totales).toMatchObject({ esperados: 5, faltantes: 1, sobrantes: 1, danados: 1 });
  expect(acta.estado).toBe("EMITIDA");
  expect(acta.vence_en).not.toBeNull();
  await page.reload();
  await expect(page.getByText(/^Correo enviado a la cuenta/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Ver PDF" })).toBeEnabled();

  // 5. Aceptación tácita: solo en local, con el CLI y el reloj adelantado al vencimiento + 1 min.
  if (!conCamaraYCli()) return;
  const ahora = new Date(new Date(acta.vence_en!).getTime() + 60_000).toISOString();
  const salida = execFileSync("uv", ["run", "python", "-m", "app.modules.recepcion.cli", "aceptar", "--ahora", ahora], {
    cwd: path.resolve(__dirname, "../apps/api"),
    env: { ...process.env, APP_ENV: "local" },
    encoding: "utf8",
    timeout: 60_000,
  });
  expect(salida).toMatch(/actas aceptadas: [1-9]\d*/);
  expect((await leerActa()).estado).toBe("ACEPTADA_TACITA");
  await page.reload();
  await expect(page.getByText(/^Aceptada tácitamente el /)).toBeVisible();
});
