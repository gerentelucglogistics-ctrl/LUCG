import AxeBuilder from "@axe-core/playwright";
import { RELACION_LLEGADA } from "../apps/web/src/prototipo/datos/recepcion";
import { expect, test } from "./bypass";
import { ESTADOS_PANTALLA, NO_APLICA, PANTALLAS_CONSOLA } from "./prototipo-pantallas";

// Prototipo de la consola que se conserva (D-03 de 0.3; recorte de 1.5): ingreso y recepción por escaneo, con cuatro
// estados por pantalla y accesibilidad. Las pantallas reales se prueban en consola-imile.spec.ts.
// No usa credenciales: el prototipo no autentica.
test.beforeEach(async ({ page }) => {
  await page.clock.setFixedTime(new Date("2026-12-03T15:00:00-05:00"));
});

test.describe("recorrido por clics", () => {
  test("escritorio: ingreso → recepción por escaneo se recorre con clics", async ({ page }) => {
    await page.goto("/prototipo/consola/ingreso");
    await page.getByRole("button", { name: "Entrar" }).click();
    await expect(page.getByRole("heading", { name: "Recepción por escaneo" })).toBeVisible();

    // Recepción por escaneo, en lote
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
      await page.goto("/prototipo/consola/recepcion");
      await page.getByRole("button", { name: "Abrir menú" }).click();
      await page.getByRole("dialog").getByRole("link", { name: "Recepción por escaneo" }).click();
      await expect(page.getByRole("heading", { name: "Recepción por escaneo" })).toBeVisible();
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
