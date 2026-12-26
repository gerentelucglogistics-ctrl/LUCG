import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { haySesion, testConSesion as test } from "./consola";
import {
  anotarRegistradas,
  cerrarPendientes,
  habilesAtras,
  leerPqr,
  pdfDePrueba,
  prepararPqr,
  VALOR_DECLARADO,
} from "./pqr-datos";
import { hoyBogota } from "./recepcion-datos";

// PQR de punta a punta por la consola (R51; D-01 a D-05 y D-08; plan 04.3-30). local y dev: un reclamo se registra desde
// el envío, se anota, se responde con un adjunto, se reabre y se vuelve a cerrar; una petición sin envío queda «Sin
// cuenta». Solo local: el siniestro, que deja el envío siniestrado. Ninguna PQR queda abierta (T-4.3-60). Sin capturas,
// trazas ni video: la sesión y las URL firmadas no deben quedar en los reportes (T-4.3-61).

const api = process.env.BASE_URL_API;
/** Contra dev, la primera consulta tarda más que la espera por defecto. */
const LENTO = { timeout: 15_000 };
const PLAZO_ABIERTO = /(quedan? \d+ días? hábil(es)?|vence hoy)/;

test.use({ screenshot: "off", trace: "off", video: "off" });
test.setTimeout(180_000);

test.beforeEach(({ page }) => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
  anotarRegistradas(page);
});

// Corre también si la prueba falló o venció, con su propio tiempo (T-4.3-60).
test.afterEach(async ({ page }) => {
  test.setTimeout(90_000);
  await cerrarPendientes(page);
});

const principal = (page: Page) => page.getByRole("main");
const titulo = (page: Page) => principal(page).getByRole("heading", { level: 1 });

/** Selector de la pantalla o del diálogo (el marco tiene su propio «Cuenta»). */
async function elegir(page: Page, etiqueta: string, opcion: string) {
  const ambito = page.getByRole("dialog").or(principal(page));
  await ambito.last().getByRole("combobox", { name: etiqueta, exact: true }).click();
  await page.getByRole("option", { name: opcion, exact: true }).click();
}

/** Quien presenta la PQR, cuándo llegó y por dónde: datos ficticios. */
async function llenarSolicitud(page: Page, marca: string, recibida: string) {
  await page.getByLabel("Nombre", { exact: true }).fill(`Persona Prueba ${marca}`);
  await elegir(page, "Quién es", "Destinatario");
  await page.getByLabel("Teléfono", { exact: true }).fill("3000000002");
  await page.getByLabel("Fecha en que se recibió", { exact: true }).fill(recibida);
  await elegir(page, "Canal", "WhatsApp");
}

/** Registra y devuelve el id y el número de la PQR que abre el detalle. */
async function registrar(page: Page) {
  await page.getByRole("button", { name: "Registrar PQR", exact: true }).click();
  await expect(titulo(page)).toHaveText(/^PQR N\.º \d+$/, LENTO);
  const id = new URL(page.url()).pathname.split("/").pop()!;
  const { numero } = await leerPqr(page, id);
  await expect(titulo(page)).toHaveText(`PQR N.º ${numero}`);
  await expect(page.getByText(new RegExp(`^PQR N\\.º ${numero} registrada\\. Se responde hasta el .+\\.$`))).toBeVisible();
  return { id, numero };
}

/** Desde el detalle del envío: un reclamo de servicio con su envío ya elegido. */
async function abrirReclamoDesdeElEnvio(page: Page, envioId: string, guia: string, quePaso: string) {
  await page.goto(`/consola/envios/${envioId}`);
  await page.getByRole("link", { name: "Registrar PQR", exact: true }).click();
  await expect(titulo(page)).toHaveText("Registrar PQR");
  await page.getByRole("radio", { name: /^Reclamo Algo/ }).check();
  await elegir(page, "Qué pasó", quePaso);
  await expect(page.getByRole("button", { name: `Quitar el envío ${guia}` })).toBeVisible(LENTO);
  // El valor declarado llega precargado del envío (D-03).
  await expect(page.getByLabel("Valor declarado", { exact: true })).toHaveValue(VALOR_DECLARADO);
}

async function responder(page: Page, texto: string, adjunto?: Buffer) {
  await page.getByRole("button", { name: "Registrar respuesta", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Registrar respuesta" });
  await dialogo.getByLabel("Respuesta", { exact: true }).fill(texto);
  await dialogo.getByLabel("Fecha de la respuesta", { exact: true }).fill(hoyBogota());
  await elegir(page, "Canal", "Teléfono");
  if (adjunto) {
    await dialogo
      .locator('input[type="file"]')
      .setInputFiles({ name: "respuesta-prueba.pdf", mimeType: "application/pdf", buffer: adjunto });
    await expect(dialogo.getByText("respuesta-prueba.pdf")).toBeVisible();
  }
  await dialogo.getByRole("button", { name: "Registrar y cerrar", exact: true }).click();
  await expect(page.getByText("Respuesta registrada. La PQR quedó cerrada.")).toBeVisible(LENTO);
  await expect(dialogo).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Registrar respuesta", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Reabrir PQR", exact: true })).toBeVisible();
}

test("un reclamo por pérdida se registra desde el envío, se responde, se reabre y se cierra", async ({ page }) => {
  await page.goto("/consola");
  const d = await prepararPqr(page);
  await abrirReclamoDesdeElEnvio(page, d.envioId, d.guia, "Pérdida");
  await page.getByLabel("Qué pide o qué pasó", { exact: true }).fill(`Reclamo de prueba ${d.marca}: no llegó la caja.`);
  await llenarSolicitud(page, d.marca, habilesAtras(2));
  const { id, numero } = await registrar(page);

  await expect(principal(page).getByText("Abierta", { exact: true })).toBeVisible();
  await expect(principal(page).getByText(/^Límite: \d{1,2} \S+ \d{4}$/).first()).toBeVisible();
  await expect(principal(page).getByText(PLAZO_ABIERTO)).toBeVisible();
  const vencia = (await leerPqr(page, id)).plazo.vence_en;

  const investigacion = page.getByRole("region", { name: "Investigación" });
  await investigacion.getByLabel("Nota", { exact: true }).fill(`Nota de prueba ${d.marca}.`);
  await investigacion.getByRole("button", { name: "Agregar nota", exact: true }).click();
  await expect(investigacion.getByRole("listitem").filter({ hasText: `Nota de prueba ${d.marca}.` })).toBeVisible();

  await responder(page, `Respuesta de prueba ${d.marca}.`, pdfDePrueba());
  await expect(principal(page).getByText("Cerrada", { exact: true })).toBeVisible();
  await expect(principal(page).getByText("Respondida a tiempo", { exact: true })).toBeVisible();

  const firmada = page.waitForResponse((r) => /\/movimientos\/[0-9a-f-]{36}\/adjunto$/.test(r.url()));
  const pestana = page.context().waitForEvent("page");
  await page.getByRole("button", { name: "Ver adjunto", exact: true }).click();
  const respuesta = await firmada;
  expect(respuesta.status()).toBe(200);
  const { url } = (await respuesta.json()) as { url: string };
  await (await pestana).close();
  // Con el fetch de Node: `page.request` deja la URL firmada como paso del reporte (T-4.3-61).
  const pdf = await fetch(url);
  expect(pdf.status).toBe(200);
  expect(Buffer.from(await pdf.arrayBuffer()).subarray(0, 5).toString("latin1")).toBe("%PDF-");

  await page.getByRole("button", { name: "Reabrir PQR", exact: true }).click();
  const reabrir = page.getByRole("dialog", { name: "Reabrir PQR" });
  await reabrir.getByLabel("Fecha en que recurrió", { exact: true }).fill(hoyBogota());
  await reabrir.getByLabel("Qué pide", { exact: true }).fill(`Recurso de prueba ${d.marca}.`);
  await reabrir.getByRole("button", { name: "Reabrir PQR", exact: true }).click();
  await expect(page.getByText(/^PQR reabierta\. Se responde hasta el .+\.$/)).toBeVisible(LENTO);
  await expect(principal(page).getByText("Reabierta", { exact: true })).toBeVisible();
  await expect(principal(page).getByText(PLAZO_ABIERTO)).toBeVisible();
  // El plazo nuevo corre desde el recurso (D-04). Con un festivo en medio puede vencer el mismo día que el anterior.
  const reabierta = await leerPqr(page, id);
  expect(reabierta.inicio_plazo).toBe(hoyBogota());
  expect(reabierta.plazo.vence_en >= vencia, "el plazo tras el recurso no se adelanta").toBe(true);

  await responder(page, `Segunda respuesta de prueba ${d.marca}.`);
  const final = await leerPqr(page, id);
  expect(final).toMatchObject({ numero, estado: "CERRADA" });
  expect(final.movimientos.filter((m) => m.tipo === "RESPUESTA").map((m) => m.tiene_adjunto)).toEqual([true, false]);
});

test("una petición sin envío ni cuenta sale en «Sin cuenta» y no en la cuenta de prueba", async ({ page }) => {
  await page.goto("/consola");
  const d = await prepararPqr(page);
  await page.goto("/consola/pqr");
  await page.getByRole("button", { name: "Registrar PQR", exact: true }).click();
  await page.getByRole("radio", { name: /^Petición Pide/ }).check();
  await page.getByLabel("Qué pide o qué pasó", { exact: true }).fill(`Petición de prueba ${d.marca}: pide información.`);
  await elegir(page, "Cuenta", "No es de ninguna cuenta");
  await llenarSolicitud(page, d.marca, hoyBogota());
  const { numero } = await registrar(page);
  await expect(principal(page).getByText("Sin cuenta", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Volver a PQR", exact: true }).click();
  const fila = principal(page).getByRole("row").filter({ has: page.getByRole("cell", { name: String(numero), exact: true }) });
  await elegir(page, "Cuenta", "Sin cuenta");
  await expect(page).toHaveURL(/sin_cuenta=true/);
  await expect(fila).toHaveCount(1, LENTO);
  await elegir(page, "Cuenta", d.nombreCuenta);
  await expect(page).toHaveURL(new RegExp(`cuenta_id=${d.cuentaId}`));
  await expect(principal(page).getByText("Ninguna PQR coincide", { exact: true })).toBeVisible(LENTO);

  await elegir(page, "Cuenta", "Sin cuenta");
  await fila.click();
  await responder(page, `Respuesta de prueba ${d.marca}.`);
});

test("un siniestro desde la PQR deja el envío siniestrado y la PQR sin cerrar", async ({ page }) => {
  test.skip(test.info().project.name !== "local", "el siniestro no se deshace: solo contra la base local");
  await page.goto("/consola");
  const d = await prepararPqr(page);
  await abrirReclamoDesdeElEnvio(page, d.envioId, d.guia, "Pérdida");
  await page.getByLabel("Qué pide o qué pasó", { exact: true }).fill(`Reclamo de prueba ${d.marca}: se perdió la caja.`);
  await llenarSolicitud(page, d.marca, hoyBogota());
  const { id } = await registrar(page);

  const codigo = (await leerPqr(page, id)).envio!.bultos_siniestrables[0]!.codigo;
  await page.getByRole("button", { name: "Declarar siniestro", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Declarar siniestro" });
  const casilla = dialogo.getByRole("checkbox", { name: codigo, exact: true });
  await expect(casilla).not.toBeChecked();
  await casilla.check();
  const cobrado = dialogo.getByLabel(`Valor cobrado por la cuenta (${codigo})`, { exact: true });
  // El declarado se muestra como ayuda y nunca se copia en el cobrado.
  await expect(cobrado).toHaveValue("");
  await expect(dialogo.getByText(/No es el valor cobrado\./)).toBeVisible();
  await cobrado.fill("90000");
  await dialogo.getByLabel("Motivo", { exact: true }).fill("Pérdida confirmada en la prueba.");
  await dialogo.getByRole("button", { name: "Declarar siniestro", exact: true }).click();
  await expect(page.getByText("Siniestro declarado. La PQR sigue sin cerrar hasta registrar la respuesta.")).toBeVisible(
    LENTO,
  );
  await expect(principal(page).getByText("Abierta", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Envío" }).getByText(/siniestr/i)).toBeVisible(LENTO);
  await expect(page.getByText(/^El envío está .+: ya no admite un siniestro\.$/)).toBeVisible();
  expect((await leerPqr(page, id)).estado).toBe("ABIERTA");

  await page.goto(`/consola/envios/${d.envioId}`);
  await expect(principal(page).getByText(/siniestr/i).first()).toBeVisible(LENTO);
  await expect(page.getByRole("link", { name: "1 PQR sin cerrar", exact: true })).toBeVisible();
  await page.goto(`/consola/pqr/${id}`);
  await responder(page, `Respuesta de prueba ${d.marca}.`);
});
