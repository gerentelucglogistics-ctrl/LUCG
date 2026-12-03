import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { RELACION_LLEGADA } from "../apps/web/src/prototipo/datos/recepcion";
import { expect, test } from "./bypass";
import { ESTADOS_PANTALLA, NO_APLICA, PANTALLAS_CONSOLA } from "./pantallas-consola";

// Prototipo de la consola (D-03): recorrido por clics, cuatro estados por pantalla y accesibilidad.
// No usa credenciales: el prototipo no autentica.
test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-03T15:00:00-05:00"));
});

const navegacion = (page: Page) => page.getByRole("navigation", { name: "Principal" });

test.describe("recorrido por clics", () => {
  test("escritorio: las ocho pantallas se recorren con clics", async ({ page }) => {
    await page.goto("/prototipo/consola/ingreso");
    await page.getByRole("button", { name: "Entrar" }).click();
    await expect(page.getByRole("heading", { name: "Tablero IMILE" })).toBeVisible();

    // Tablero -> detalle -> volver
    await page.getByRole("row").nth(1).click();
    await expect(page).toHaveURL(/\/prototipo\/consola\/envios\//);
    await page.getByText("Volver al tablero").click();
    await expect(page.getByRole("heading", { name: "Tablero IMILE" })).toBeVisible();

    // Carga de archivos
    await navegacion(page).getByRole("link", { name: "Carga de archivos" }).click();
    await expect(page.getByRole("heading", { name: "Carga de archivos IMILE" })).toBeVisible();
    await page
      .locator('input[type="file"]')
      .setInputFiles({ name: "llegada-prueba.xlsx", mimeType: "application/octet-stream", buffer: Buffer.alloc(0) });
    await page.getByRole("button", { name: "Importar archivo" }).click();
    await expect(page.getByRole("heading", { name: "Reporte de importación" })).toBeVisible();

    // Equivalencias: confirmar con motivo
    await navegacion(page).getByRole("link", { name: "Equivalencias de repartidores" }).click();
    await expect(page.getByRole("heading", { name: "Equivalencias de repartidores" })).toBeVisible();
    await page.getByRole("button", { name: "Confirmar repartidor" }).first().click();
    const dialogo = page.getByRole("alertdialog");
    await expect(dialogo.getByRole("button", { name: "Confirmar equivalencia" })).toBeDisabled();
    await dialogo.getByLabel("Motivo").fill("Verificado con el supervisor de IMILE");
    await dialogo.getByRole("button", { name: "Confirmar equivalencia" }).click();
    await expect(page.getByText("Equivalencia confirmada.")).toBeVisible();

    // Liquidación: detalle por repartidor
    await navegacion(page).getByRole("link", { name: "Liquidación" }).click();
    await expect(page.getByRole("heading", { name: "Liquidación", exact: true })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "Envíos entregados" })).toBeVisible();
    await page.getByRole("button", { name: "Repartidor de prueba 1" }).click();
    await expect(page.getByRole("heading", { name: "Detalle de Repartidor de prueba 1" })).toBeVisible();
    await page.getByRole("button", { name: "Descargar liquidación" }).click();
    await expect(page.getByText("En el prototipo no se genera el archivo.")).toBeVisible();

    // Cierre de mes: bloqueado y, con la variante sin bloqueo, diálogo con motivo
    await navegacion(page).getByRole("link", { name: "Cierre de mes" }).click();
    await expect(page.getByRole("heading", { name: "Cierre de mes IMILE" })).toBeVisible();
    await expect(page.getByText(/No puedes cerrar el mes: hay 5 entregas sin equivalencia confirmada\./)).toBeVisible();
    await expect(page.getByRole("button", { name: "Cerrar mes" })).toBeDisabled();
    await page.goto("/prototipo/consola/imile/cierre?demo=normal");
    await page.getByRole("button", { name: "Cerrar mes" }).click();
    const cierre = page.getByRole("alertdialog");
    await expect(cierre.getByRole("button", { name: "Cerrar mes" })).toBeDisabled();
    await cierre.getByLabel("Motivo").fill("Cierre revisado con la gerencia");
    await cierre.getByRole("button", { name: "Cerrar mes" }).click();
    await expect(page.getByText(/Mes cerrado/)).toBeVisible();

    // Recepción por escaneo, en lote
    await page.goto("/prototipo/consola/recepcion");
    const campo = page.getByLabel("Escanea la guía o escríbela");
    await expect(campo).toBeFocused();
    for (const guia of RELACION_LLEGADA.slice(0, 3)) {
      await campo.fill(guia);
      await campo.press("Enter");
    }
    await campo.fill("XX-PRUEBA-0000");
    await campo.press("Enter");
    await expect(page.getByText("Guía no reconocida").first()).toBeVisible();
    await campo.fill(RELACION_LLEGADA[0]);
    await campo.press("Enter");
    await expect(page.getByText("Ya está en este lote").first()).toBeVisible();
    await expect(page.getByText("3 escaneados")).toBeVisible();
    await page.getByRole("button", { name: "Quitar del lote" }).first().click();
    await expect(page.getByText(/se quitó del lote\./)).toBeVisible();
    await page.getByRole("button", { name: "Deshacer" }).click();
    await expect(page.getByText("3 escaneados")).toBeVisible();
    await page.getByRole("button", { name: "Confirmar recepción de 3 envíos" }).click();
    await expect(page.getByText("Recepción confirmada: 3 envíos recibidos en bodega.")).toBeVisible();
  });

  test.describe("móvil 412×915", () => {
    test.use({ viewport: { width: 412, height: 915 } });

    test("el menú se abre y navega", async ({ page }) => {
      await page.goto("/prototipo/consola/imile");
      await page.getByRole("button", { name: "Abrir menú" }).click();
      await page.getByRole("dialog").getByRole("link", { name: "Liquidación" }).click();
      await expect(page.getByRole("heading", { name: "Liquidación", exact: true })).toBeVisible();
    });
  });
});

test.describe("estados de pantalla (D-03)", () => {
  for (const p of PANTALLAS_CONSOLA) {
    for (const estado of ESTADOS_PANTALLA) {
      const esperado = p.estados[estado];
      if (esperado === NO_APLICA) continue;
      test(`${p.id} · ${estado}`, async ({ page }) => {
        await page.goto(`${p.ruta}?demo=${estado}`);
        const lugar = page.getByText(esperado.texto).first();
        if (estado === "cargando") await expect(lugar).toBeAttached();
        else await expect(lugar).toBeVisible();
        if (estado === "error" && p.id !== "ingreso") {
          await expect(page.getByRole("button", { name: "Reintentar" })).toBeVisible();
        }
      });
    }
  }
});

test.describe("accesibilidad y lenguaje", () => {
  for (const p of PANTALLAS_CONSOLA) {
    test(`${p.id}: axe sin violaciones serias o críticas`, async ({ page }) => {
      await page.goto(p.ruta);
      await expect(page.locator("h1").first()).toBeVisible();
      const { violations } = await new AxeBuilder({ page }).analyze();
      const graves = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      expect(graves.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
    });

    test(`${p.id}: nunca dice «paquete»`, async ({ page }) => {
      await page.goto(p.ruta);
      await expect(page.locator("h1").first()).toBeVisible();
      await expect(page.locator("body")).not.toContainText(/paquete/i);
    });
  }
});
