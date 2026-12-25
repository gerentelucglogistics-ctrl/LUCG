import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { haySesion, testConSesion as test } from "./consola";
import { apagarDesdeManana, diaSiguiente, prepararReporte, TOTAL_ENVIOS } from "./reportes-datos";

// Reporte diario y facturables de punta a punta por la consola (R52; plan 04.2-21). local y dev: una cuenta se apaga por la
// consola y otra por la API, y con la segunda se revisan los facturables y la lista de reportes. Solo local: se emite el
// reporte de hoy con el CLI y la hora de mañana, y se revisa, descarga y reenvía desde la consola. El plan 22 lee del log
// `reporte_cuenta=`, `reporte_dia=` y `reporte_ensayo=`. Sin capturas, trazas ni video (la sesión y las URL firmadas no
// deben quedar en los reportes).

const api = process.env.BASE_URL_API;
const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const CASILLA = "Enviar el reporte diario por correo";

test.use({ screenshot: "off", trace: "off", video: "off" });
test.setTimeout(180_000);

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

/** Selector «Cuenta» de la pantalla (no el del marco de la consola). */
async function elegirCuenta(page: Page, nombre: string) {
  await page.getByRole("main").getByRole("combobox", { name: "Cuenta", exact: true }).click();
  await page.getByRole("option", { name: nombre, exact: true }).click();
}

/** El diálogo de confirmación con ese título. */
const confirmacion = (page: Page, titulo: string) =>
  page.getByRole("alertdialog", { name: titulo }).or(page.getByRole("dialog", { name: titulo }));

const esPk = (contenido: Buffer) => expect(contenido.subarray(0, 2).toString("latin1")).toBe("PK");

/**
 * `reportes.cli emitir` contra la base y el Storage locales, con el correo en memoria. El entorno del proceso hijo se fija
 * aquí: la base es siempre la local y un Supabase que no sea de esta máquina se rechaza.
 */
function emitir(cuentaId: string, dia: string, ahora: string): string {
  const supabase = process.env.E2E_SUPABASE_URL ?? "";
  expect(["127.0.0.1", "localhost"], "el CLI solo corre contra el Supabase local").toContain(new URL(supabase).hostname);
  expect(Boolean(process.env.SUPABASE_SECRET_KEY), "falta SUPABASE_SECRET_KEY").toBe(true);
  return execFileSync(
    "uv",
    ["run", "python", "-m", "app.modules.reportes.cli", "emitir", "--cuenta", cuentaId, "--dia", dia, "--ahora", ahora],
    {
      cwd: path.resolve(__dirname, "../apps/api"),
      env: {
        ...process.env,
        APP_ENV: "local",
        DATABASE_URL: "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres",
        SUPABASE_URL: supabase,
        SUPABASE_JWKS_URL: `${supabase}/auth/v1/.well-known/jwks.json`,
        SUPABASE_SERVICE_KEY: process.env.SUPABASE_SECRET_KEY,
        CORREO_PROVEEDOR: "memoria",
        CORREO_REMITENTE: "LUCG <pruebas@lucg-e2e.test>",
        SENTRY_DSN: "",
      },
      encoding: "utf8",
      timeout: 90_000,
    },
  );
}

test("apagar el reporte de una cuenta por la consola: rige desde mañana", async ({ page }) => {
  await page.goto("/consola");
  const r = await prepararReporte(page);
  let apagada = false;
  try {
    await page.goto(`/consola/cuentas/${r.cuentaId}?pestana=contratos`);
    const contratos = page.getByRole("table", { name: "Contratos de la cuenta" });
    const fila = (estado: string) =>
      contratos.getByRole("row").filter({ has: page.getByRole("cell", { name: estado, exact: true }) });
    await expect(fila("Vigente").getByRole("cell", { name: "Sí", exact: true })).toBeVisible();

    await page.getByRole("button", { name: "Nuevo contrato", exact: true }).click();
    const nuevo = page.getByRole("dialog", { name: "Nuevo contrato" });
    await nuevo.getByLabel("Vigente desde", { exact: true }).fill(diaSiguiente(r.dia));
    const casilla = nuevo.getByRole("checkbox", { name: CASILLA, exact: true });
    // El contrato nuevo hereda el envío del abierto.
    await expect(casilla).toBeChecked();
    await casilla.click();
    await expect(casilla).not.toBeChecked();
    await nuevo.getByRole("button", { name: "Guardar contrato", exact: true }).click();
    const programar = confirmacion(page, "Programar contrato");
    await expect(programar).toContainText("la cuenta deja de recibir el reporte diario.");
    await programar.getByRole("button", { name: "Programar contrato", exact: true }).click();
    await expect(page.getByText("Contrato programado.")).toBeVisible();
    apagada = true;

    await expect(fila("Programado").getByRole("cell", { name: "No", exact: true })).toBeVisible();
    await expect(fila("Vigente").getByRole("cell", { name: "Sí", exact: true })).toBeVisible();
  } finally {
    // Si la consola no llegó a apagarla, la cuenta no queda enviando todos los días (T-4.2-53).
    if (!apagada)
      await apagarDesdeManana(page, r.cuentaId, r.dia).catch(() =>
        console.warn("la cuenta de prueba quedó con el reporte encendido"),
      );
  }
  console.log(`reporte_cuenta=${r.cuentaId}`);
  console.log(`reporte_dia=${r.dia}`);
});

test("facturables del mes en curso en borrador y lista del reporte diario", async ({ page }) => {
  await page.goto("/consola");
  const r = await prepararReporte(page);
  await apagarDesdeManana(page, r.cuentaId, r.dia);
  console.log(`reporte_ensayo=${r.cuentaId}`);
  const mes = r.dia.slice(0, 7);

  await page.getByRole("link", { name: "Facturables", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Facturables", exact: true })).toBeVisible();
  await expect(page.getByText("Los facturables se revisan y se confirman por cuenta y mes.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Confirmar lista", exact: true })).toHaveCount(0);

  await elegirCuenta(page, r.nombreCuenta);
  // Sin nada facturable, la pantalla abre en el mes actual.
  await expect(page).toHaveURL(new RegExp(`periodo=${mes}`));
  const verificacion = page.getByRole("list", { name: "Verificación previa" });
  await expect(verificacion.getByRole("listitem").filter({ hasText: "El mes aún no termina" })).toContainText(
    "Bloquea la confirmación",
  );
  await expect(page.getByRole("button", { name: "Confirmar lista", exact: true })).toBeDisabled();

  const respuesta = page.waitForResponse(
    (x) => x.url().endsWith(`/api/v1/facturables/${r.cuentaId}/${mes}/excel`) && x.request().method() === "GET",
  );
  const descarga = page.waitForEvent("download");
  await page.getByRole("button", { name: "Descargar borrador", exact: true }).click();
  const excel = await respuesta;
  expect(excel.status()).toBe(200);
  expect(excel.headers()["content-type"]).toBe(MIME_XLSX);
  const archivo = await descarga;
  expect(archivo.suggestedFilename()).toBe(`facturables-${mes}-borrador.xlsx`);
  esPk(fs.readFileSync(await archivo.path()));

  // La lista carga (con reportes o vacía) y filtra: esta cuenta no tiene ninguno todavía.
  await page.getByRole("link", { name: "Reporte diario", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Reporte diario", exact: true })).toBeVisible();
  const cargada = page
    .getByRole("table", { name: "Reportes diarios" })
    .or(page.getByText("Aún no hay reportes diarios", { exact: true }));
  await expect(cargada).toBeVisible();
  const filtrada = page.waitForResponse((x) => x.url().includes(`/api/v1/reportes/diarios?`) && x.url().includes(r.cuentaId));
  await page.goto(`/consola/reportes/diario?cuenta_id=${r.cuentaId}`);
  expect((await filtrada).status()).toBe(200);
  await expect(page.getByText("Ningún reporte coincide", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Limpiar filtros", exact: true }).first().click();
  await expect(page).not.toHaveURL(/cuenta_id=/);
  await expect(cargada).toBeVisible();
});

test("el reporte de hoy emitido con el CLI: coincide, se descarga y se reenvía", async ({ page }) => {
  test.skip(test.info().project.name !== "local", "el CLI con la hora de mañana solo corre contra la base local");
  await page.goto("/consola");
  const r = await prepararReporte(page);
  await apagarDesdeManana(page, r.cuentaId, r.dia);

  const ahora = `${diaSiguiente(r.dia)}T07:00:00-05:00`;
  const primera = emitir(r.cuentaId, r.dia, ahora);
  expect(primera).toContain("reporte: nuevo");
  expect(primera).toContain("contenido: si");
  expect(primera).toContain("reconteo: COINCIDE");
  const segunda = emitir(r.cuentaId, r.dia, ahora);
  expect(segunda).toContain("reporte: existente");
  expect(segunda).toContain("correos: 0");

  await page.getByRole("link", { name: "Reporte diario", exact: true }).click();
  await elegirCuenta(page, r.nombreCuenta);
  const filas = page
    .getByRole("table", { name: "Reportes diarios" })
    .getByRole("row")
    .filter({ has: page.getByRole("cell", { name: r.nombreCuenta, exact: true }) });
  await expect(filas).toHaveCount(1);
  await expect(filas).toContainText("Enviado");
  await expect(filas).toContainText("Coincide");
  await filas.click();

  await expect(page.getByRole("heading", { name: /^Reporte diario · / })).toBeVisible();
  await expect(page.getByRole("main").getByText("Enviado", { exact: true })).toBeVisible();
  await expect(page.getByText("El reconteo desde los eventos coincide con el reporte.")).toBeVisible();
  await expect(page.getByTestId("cifra-recibidos")).toHaveText(String(TOTAL_ENVIOS));
  await expect(page.getByTestId("cifra-pendientes")).toHaveText(String(TOTAL_ENVIOS));
  const enviado = page.getByText(/^Enviado el .+ a 1 correo\.$/);
  await expect(enviado).toBeVisible();

  const respuesta = page.waitForResponse(
    (x) => /\/api\/v1\/reportes\/diarios\/[0-9a-f-]{36}\/excel$/.test(x.url()) && x.request().method() === "GET",
  );
  // La pestaña se abre en blanco en el clic y la URL firmada le llega cuando responde la API.
  const pestana = page.context().waitForEvent("page");
  await page.getByRole("button", { name: "Descargar Excel", exact: true }).click();
  const firmada = await respuesta;
  expect(firmada.status()).toBe(200);
  const { url } = (await firmada.json()) as { url: string };
  await (await pestana).close();
  const excel = await page.request.get(url);
  expect(excel.status()).toBe(200);
  esPk(await excel.body());

  await page.getByRole("button", { name: "Reenviar correo", exact: true }).click();
  const reenviar = confirmacion(page, "Reenviar correo");
  await expect(reenviar).toContainText(r.nombreCuenta);
  await reenviar.getByRole("button", { name: "Reenviar correo", exact: true }).click();
  // Lo envía el worker local (correo en memoria); la ficha se vuelve a consultar sola.
  await expect(page.getByText(/^Reenviado el .+ a 1 correo\.$/)).toBeVisible({ timeout: 90_000 });
  await expect(enviado).toBeVisible();
});
