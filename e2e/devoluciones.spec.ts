import { randomUUID } from "node:crypto";
import fs from "node:fs";
import type { Locator, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test, tokenDePagina } from "./consola";
import { actaFirmadaPdf, prepararDevoluciones, TOTAL_ENVIOS, type Devoluciones } from "./devoluciones-datos";
import {
  asegurarFicha,
  crearHojaPorApi,
  crearVehiculo,
  credencialesRepartidor,
  fechaBogota,
  limpiarRutas,
  nuevaCorridaRutas,
} from "./rutas-datos";

// Devolución de punta a punta por la consola (R50, D-05, D-12; plan 04.1-20). local y dev: por API una cuenta nueva sin
// correos con 20 envíos de un bulto en bodega; por la consola se marcan (19 pegados y uno desde su detalle), se arman en
// un lote por lectura, se cierra, se descargan el PDF y el Excel, sale con LUCG y se confirma el recibo con 19 de 20 y
// después el que apareció. Datos sintéticos; sin capturas, trazas ni video (la sesión y las URL firmadas no deben quedar
// en los reportes).

const api = process.env.BASE_URL_API;
const MOTIVO = "Solicitado por la cuenta";
const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
/** La referencia del aliado más incómoda: sin espacios ni guiones, así que no parte sola. */
const REFERENCIA = `REF${"0".repeat(60)}`;

test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

type Envio = {
  estado_operativo: string;
  custodia_tipo: string;
  eventos: { tipo: string }[];
};
type Lote = {
  estado: string;
  pdf_listo: boolean;
  correo: { estado: string; destinatarios: number; sin_correos: boolean } | null;
};

/** Lector de código de barras en modo teclado: escribe el código y envía Enter en el campo enfocado. */
async function leerConLector(page: Page, codigo: string) {
  await page.getByLabel("Código del bulto", { exact: true }).focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

const lotePorApi = (page: Page, loteId: string) => apiConSesion<Lote>(page, "GET", `/api/v1/devoluciones/lotes/${loteId}`);

/** La insignia del estado del lote: va junto al h1, nunca en una tabla. */
const estadoDelLote = (page: Page, estado: string): Locator =>
  page
    .getByRole("heading", { name: /^Lote de devolución N\.º \d+$/ })
    .locator("..")
    .getByText(estado, { exact: true });

/** Adjunta el acta firmada, escribe quién recibió y confirma el recibo en el diálogo. */
async function confirmarRecibo(page: Page) {
  await page.getByRole("region", { name: "Acta firmada" }).locator('input[type="file"]').setInputFiles(actaFirmadaPdf());
  await page.getByLabel("Quién recibió", { exact: true }).fill("Receptor de Prueba");
  await page.getByRole("button", { name: "Confirmar recibo", exact: true }).click();
  const dialogo = page.getByRole("alertdialog").or(page.getByRole("dialog"));
  await dialogo.getByRole("button", { name: "Confirmar recibo", exact: true }).click();
}

/** Filas de «Bultos del lote» con `texto`. */
const filasDelLote = (page: Page, texto: string | RegExp) =>
  page.getByRole("table", { name: "Bultos del lote" }).getByRole("row").filter({ hasText: texto });

test.describe.serial("devoluciones: marcar, armar, cerrar, salir y recibir", () => {
  let d: Devoluciones;
  let loteId: string;

  test("marcar 19 guías pegadas y devolver la otra desde su detalle; no se asigna", async ({ page }) => {
    test.setTimeout(180_000);
    await page.goto("/consola");
    d = await prepararDevoluciones(page);
    const pegados = d.envios.slice(0, TOTAL_ENVIOS - 1);
    const otro = d.envios[TOTAL_ENVIOS - 1]!;

    await page.getByRole("link", { name: "Devoluciones", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Devoluciones", exact: true })).toBeVisible();
    await page.getByRole("tab", { name: "Marcar envíos" }).click();
    await page.getByRole("button", { name: "Pegar lista", exact: true }).click();
    const pegar = page.getByRole("dialog", { name: "Pegar lista" });
    await pegar.getByLabel("Guías", { exact: true }).fill(pegados.map((e) => e.guia).join("\n"));
    await pegar.getByRole("button", { name: "Agregar a la lista", exact: true }).click();
    await expect(page.getByText("19 envíos se pueden devolver · 0 no")).toBeVisible();

    await page.getByLabel("Motivo para los envíos sin intento fallido", { exact: true }).click();
    await page.getByRole("option", { name: MOTIVO, exact: true }).click();
    await page.getByRole("button", { name: "Marcar para devolver", exact: true }).click();
    await page
      .getByRole("alertdialog")
      .or(page.getByRole("dialog"))
      .getByRole("button", { name: "Marcar para devolver", exact: true })
      .click();
    await expect(page.getByText("19 envíos quedaron por devolver.")).toBeVisible();

    await page.goto(`/consola/envios/${otro.envioId}`);
    await page.getByRole("button", { name: `Devolver ${otro.guia}`, exact: true }).click();
    const devolver = page.getByRole("dialog", { name: "Devolver envío" });
    await devolver.getByLabel("Motivo", { exact: true }).click();
    await page.getByRole("option", { name: MOTIVO, exact: true }).click();
    await devolver.getByRole("button", { name: "Devolver envío", exact: true }).click();
    await expect(page.getByText(`El envío ${otro.guia} quedó por devolver.`)).toBeVisible();

    // D-01: el primero está clasificado (la matriz admite ASIGNADO) y aun así la hoja lo rechaza.
    const clasificado = d.envios[0]!;
    const repartidor = credencialesRepartidor("");
    expect(repartidor, "faltan E2E_USER_REPARTIDOR o E2E_PASS_REPARTIDOR").not.toBeNull();
    const ficha = await asegurarFicha(page, repartidor!, "E2E Repartidor A");
    const rutas = nuevaCorridaRutas();
    const vehiculo = await crearVehiculo(page, rutas, { conductor: ficha.repartidorId, soatVence: fechaBogota(730) });
    try {
      // Una fecha lejana: no choca con las hojas de hoy y de mañana de los demás e2e.
      const hojaId = await crearHojaPorApi(page, {
        repartidorId: ficha.repartidorId,
        fecha: fechaBogota(6),
        vehiculoId: vehiculo.id,
      });
      const r = await page.request.fetch(`${api}/api/v1/hojas-ruta/${hojaId}/asignaciones`, {
        method: "POST",
        headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
        data: { bulto_id: clasificado.bultoId, hora_dispositivo: new Date().toISOString() },
      });
      expect(r.status()).toBe(409);
      expect(((await r.json()) as { title: string }).title).toBe("POR_DEVOLVER");
    } finally {
      await limpiarRutas(page, { c: rutas, envioId: clasificado.envioId });
    }
  });

  test("armar el lote por lectura, cerrarlo y descargar el PDF y el Excel", async ({ page }) => {
    test.setTimeout(180_000);
    await page.goto("/consola/bodega/devoluciones");
    await page.getByRole("button", { name: "Abrir lote", exact: true }).click();
    const abrir = page.getByRole("dialog", { name: "Abrir lote de devolución" });
    await abrir.getByLabel("Cuenta", { exact: true }).click();
    await page.getByRole("option", { name: `${d.c.nombreCuenta} · ${TOTAL_ENVIOS} envíos`, exact: true }).click();
    await abrir.getByLabel("Referencia de devolución del aliado (opcional)", { exact: true }).fill(REFERENCIA);
    await abrir.getByRole("button", { name: "Abrir lote", exact: true }).click();
    await expect(page).toHaveURL(/\/consola\/bodega\/devoluciones\/lotes\/[0-9a-f-]{36}/);
    loteId = new URL(page.url()).pathname.split("/").pop()!;

    for (const [i, envio] of d.envios.entries()) {
      await leerConLector(page, envio.codigo);
      await expect(page.getByTestId("cifra-en-lote")).toHaveText(String(i + 1));
    }
    await expect(page.getByTestId("cifra-por-escanear")).toHaveText("0");
    await leerConLector(page, d.envios[0]!.codigo);
    await expect(page.getByTestId("resultado-lectura")).toContainText("El bulto ya está en este lote.");
    await expect(page.getByTestId("cifra-en-lote")).toHaveText(String(TOTAL_ENVIOS));

    await page.getByRole("button", { name: "Cerrar lote y emitir acta", exact: true }).click();
    const confirmar = page.getByRole("alertdialog").or(page.getByRole("dialog"));
    const inicio = Date.now();
    await confirmar.getByRole("button", { name: "Cerrar lote", exact: true }).click();
    await expect(page.getByText(/^Lote cerrado\. Se emitió el acta de devolución N\.º \d+\.$/)).toBeVisible({
      timeout: 30_000,
    });
    console.log(`cierre_ms=${Date.now() - inicio}`);

    // El worker genera el PDF; la ficha se vuelve a consultar sola hasta que existe.
    const verPdf = page.getByRole("button", { name: "Ver acta en PDF", exact: true });
    await expect(verPdf).toBeEnabled({ timeout: 60_000 });
    const respuestaPdf = page.waitForResponse((r) => /\/api\/v1\/devoluciones\/lotes\/[0-9a-f-]{36}\/pdf$/.test(r.url()));
    const pestana = page.context().waitForEvent("page");
    await verPdf.click();
    const rPdf = await respuestaPdf;
    expect(rPdf.status()).toBe(200);
    const { url } = (await rPdf.json()) as { url: string };
    await (await pestana).close();
    const pdf = await page.request.get(url);
    expect(pdf.status()).toBe(200);
    expect(pdf.headers()["content-type"]).toMatch(/^application\/pdf/);

    const numero = (await apiConSesion<{ acta: { numero: number } }>(page, "GET", `/api/v1/devoluciones/lotes/${loteId}`))
      .acta.numero;
    const respuestaExcel = page.waitForResponse(
      (r) => r.url().endsWith(`/devoluciones/lotes/${loteId}/exportacion`) && r.request().method() === "GET",
    );
    const descarga = page.waitForEvent("download");
    await page.getByRole("button", { name: "Descargar Excel", exact: true }).click();
    const rExcel = await respuestaExcel;
    expect(rExcel.status()).toBe(200);
    expect(rExcel.headers()["content-type"]).toBe(MIME_XLSX);
    const archivo = await descarga;
    expect(archivo.suggestedFilename()).toBe(`devolucion-${numero}.xlsx`);
    expect(fs.readFileSync(await archivo.path()).subarray(0, 2).toString("latin1")).toBe("PK");
  });

  test("registrar la salida y confirmar el recibo con un bulto menos: queda con diferencias", async ({ page }) => {
    test.setTimeout(120_000);
    await page.goto(`/consola/bodega/devoluciones/lotes/${loteId}`);
    await page.getByRole("button", { name: "Registrar salida", exact: true }).click();
    const salida = page.getByRole("dialog", { name: "Registrar salida" });
    await salida.getByRole("radio", { name: /LUCG lo envía/ }).click();
    await salida.getByRole("button", { name: "Registrar salida", exact: true }).click();
    await expect(salida).toBeHidden();
    await expect(estadoDelLote(page, "Con salida, sin recibo")).toBeVisible();

    // La cuenta no tiene correos: la notificación queda fallida y sin destinatarios (D-13).
    await expect
      .poll(async () => (await lotePorApi(page, loteId)).correo?.estado, { timeout: 60_000, intervals: [500, 1_000, 2_000] })
      .toBe("FALLIDA");
    expect((await lotePorApi(page, loteId)).correo).toMatchObject({ destinatarios: 0, sin_correos: true });
    await page.reload();
    await expect(page.getByText("La cuenta no tiene correos de notificación.")).toBeVisible();

    await page.getByRole("link", { name: "Confirmar recibo", exact: true }).click();
    await expect(page.getByRole("heading", { name: "Confirmar recibo", exact: true })).toBeVisible();
    await expect(page.getByText(`${TOTAL_ENVIOS} de ${TOTAL_ENVIOS} bultos recibidos`)).toBeVisible();
    const casilla = page
      .getByRole("table", { name: "Bultos recibidos" })
      .getByRole("checkbox", { name: /^Recibido / })
      .first();
    // La casilla se nombra con su etiqueta visible, «Recibido {código}».
    const codigo = (await casilla.locator("..").innerText()).replace("Recibido ", "").trim();
    await casilla.click();
    await expect(page.getByText(`19 de ${TOTAL_ENVIOS} bultos recibidos`)).toBeVisible();
    await expect(page.getByText("1 bulto queda como diferencia y sigue en devolución.")).toBeVisible();
    await confirmarRecibo(page);

    await expect(page.getByText(`Recibo confirmado: 19 de ${TOTAL_ENVIOS} bultos.`)).toBeVisible({ timeout: 30_000 });
    await expect(estadoDelLote(page, "Con diferencias")).toBeVisible();
    await expect(page.getByRole("region", { name: "Diferencias (1)" })).toBeVisible();
    await expect(filasDelLote(page, "Devuelto al remitente")).toHaveCount(19);
    const enDevolucion = filasDelLote(page, "En proceso de devolución al remitente");
    await expect(enDevolucion).toHaveCount(1);
    await expect(enDevolucion).toContainText(codigo);
    await expect(enDevolucion).toContainText("Diferencia");

    const recibido = d.envios.find((e) => e.codigo !== codigo)!;
    const sinRecibir = d.envios.find((e) => e.codigo === codigo)!;
    const a = await apiConSesion<Envio>(page, "GET", `/api/v1/envios/${recibido.envioId}`);
    expect([a.estado_operativo, a.custodia_tipo]).toEqual(["DEVUELTO_REMITENTE", "REMITENTE"]);
    expect(a.eventos.map((e) => e.tipo).filter((t) => t === "LOTE_DEVOLUCION" || t === "DEVUELTO")).toEqual([
      "LOTE_DEVOLUCION",
      "DEVUELTO",
    ]);
    const b = await apiConSesion<Envio>(page, "GET", `/api/v1/envios/${sinRecibir.envioId}`);
    expect([b.estado_operativo, b.custodia_tipo]).toEqual(["EN_DEVOLUCION", "BODEGA"]);
    expect(b.eventos.map((e) => e.tipo).filter((t) => t === "LOTE_DEVOLUCION" || t === "DEVUELTO")).toEqual([
      "LOTE_DEVOLUCION",
    ]);
  });

  test("confirmar lo que apareció: el lote queda recibido", async ({ page }) => {
    await page.goto(`/consola/bodega/devoluciones/lotes/${loteId}`);
    await page.getByRole("link", { name: "Confirmar lo que apareció", exact: true }).click();
    await expect(page.getByText("0 de 1 bulto recibidos")).toBeVisible();
    await page.getByRole("table", { name: "Bultos recibidos" }).getByRole("checkbox", { name: /^Recibido / }).click();
    await confirmarRecibo(page);

    await expect(page.getByText("Recibo confirmado: 1 de 1 bulto.")).toBeVisible({ timeout: 30_000 });
    await expect(estadoDelLote(page, "Recibido")).toBeVisible();
    await expect(filasDelLote(page, "Devuelto al remitente")).toHaveCount(TOTAL_ENVIOS);
    await expect(page.getByRole("region", { name: /^Diferencias/ })).toHaveCount(0);
    expect((await lotePorApi(page, loteId)).estado).toBe("RECIBIDO");

    // La referencia larga no desborda ni la ficha ni la lista, en un teléfono y en escritorio.
    for (const width of [412, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      for (const ruta of [`/lotes/${loteId}`, `?tab=lotes&cuenta_id=${d.cuentaId}`]) {
        await page.goto(`/consola/bodega/devoluciones${ruta}`);
        await expect(page.getByText(REFERENCIA).filter({ visible: true })).toBeVisible();
        await expect
          .poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth), { message: `${width} px` })
          .toBeLessThanOrEqual(0);
      }
    }
  });
});
