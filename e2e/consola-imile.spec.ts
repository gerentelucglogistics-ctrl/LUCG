import fs from "node:fs";
import path from "node:path";
import AxeBuilder from "@axe-core/playwright";
import type { Page, Route } from "@playwright/test";
import { expect, test as base } from "./bypass";
import { AVISO_SIN_CONEXION, PANTALLAS_REALES, type PantallaReal } from "./consola-pantallas";
import { ARCHIVO_SESION } from "./sesion";

// Consola real de IMILE (fase 1.5, D-01, D-05, D-14): recorrido con sesión de las pantallas sobre la API real, en los
// proyectos local y dev (entra a e2e:dev en cada despliegue).
//
// Regla de solo lectura del proyecto dev (Pitfall 6, P-01.5-19): este archivo no confirma equivalencias, no crea
// repartidores ni tarifas y nunca pulsa «Cerrar mes»: solo comprueba el estado de ese botón. La única escritura es
// subir el fixture entregas_dia.xlsx a la cuenta «E2E IMILE» (E2E_CUENTA_IMILE), que es idempotente: la clave de la carga
// sale del archivo y de la cuenta, así que repetirla devuelve la misma importación (regla 4, R22).
// Las capturas por fallo están apagadas (hay pantallas con datos globales: repartidores, liquidación, cierre) y no se leen nombres.

const cuenta = process.env.E2E_CUENTA_IMILE;
const FIXTURE = path.resolve(__dirname, "../apps/api/tests/fixtures/imile/entregas_dia.xlsx");

// La sesión la escribe el proyecto setup; se comprueba al correr la prueba, no al cargar el archivo.
const hay = () => fs.existsSync(ARCHIVO_SESION);
const test = base.extend({
  storageState: async ({}, use) => {
    await use(hay() ? ARCHIVO_SESION : undefined);
  },
});

// Capturas por fallo apagadas en todo el archivo (T-01.5-48): repartidores, liquidación y cierre muestran nombres reales
// de dev, y Playwright solo permite cambiar `screenshot` a nivel de archivo (en un describe fuerza otro worker).
test.use({ screenshot: "off" });

test.beforeEach(() => {
  test.skip(!cuenta, "falta E2E_CUENTA_IMILE (cuenta «E2E IMILE» del ambiente)");
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
});

/** Solo intercepta GET: las escrituras de la pantalla (si las hay) siguen a la API real. */
function responder(construir: (ruta: Route) => Promise<void>) {
  return async (ruta: Route) => {
    if (ruta.request().method() !== "GET") return ruta.fallback();
    return construir(ruta);
  };
}

const fallar = (estado = 500) =>
  responder((ruta) => ruta.fulfill({ status: estado, json: { title: "ERROR_SIMULADO", status: estado } }));
const devolver = (cuerpo: unknown, estado = 200) => responder((ruta) => ruta.fulfill({ status: estado, json: cuerpo }));

/** Sube el fixture por la pantalla de carga y espera el estado final del reporte; devuelve id y cifras. */
async function subirFixture(page: Page) {
  await page.goto(`/consola/imile/carga?cuenta=${cuenta}`);
  await page.locator('input[type="file"]').setInputFiles(FIXTURE);
  await expect(page.getByTestId("archivo-nombre")).toContainText("entregas_dia.xlsx");
  await page.getByRole("button", { name: "Cargar", exact: true }).click();
  await expect(page).toHaveURL(/importacion=/);
  const id = new URL(page.url()).searchParams.get("importacion")!;
  await expect(page.getByRole("heading", { name: "Reporte de importación" })).toBeVisible();
  // El reporte se sondea cada 2 s: se espera un estado final (COMPLETADA o COMPLETADA_CON_ERRORES), nunca FALLIDA.
  await expect(page.getByText(/^Importación completada/)).toBeVisible({ timeout: 90_000 });
  const cifra = async (clave: string) => Number(await page.getByTestId(`cifra-${clave}`).innerText());
  return {
    id,
    creadas: await cifra("creadas"),
    aplicadas: await cifra("aplicadas"),
    repetidas: await cifra("repetidas"),
  };
}

test.describe("carga idempotente (R22, regla 4)", () => {
  test("el fixture de entregas se sube dos veces a «E2E IMILE» y la segunda no crea datos", async ({ page }) => {
    const primera = await subirFixture(page);
    const segunda = await subirFixture(page);
    // Misma clave de idempotencia: o es la misma importación o todas sus filas salen repetidas.
    const mismaImportacion = segunda.id === primera.id;
    const todasRepetidas = segunda.creadas === 0 && segunda.aplicadas === 0 && segunda.repetidas > 0;
    expect(mismaImportacion || todasRepetidas).toBe(true);
    await expect(page.getByText(/^La importación falló/)).toHaveCount(0);
  });
});

async function esperarContenido(page: Page, p: PantallaReal) {
  await expect(page.getByRole("heading", { level: 1 }).first()).toContainText(p.encabezado);
  await expect(p.contenido(page).first()).toBeVisible();
}

for (const p of PANTALLAS_REALES) {
  test.describe(p.nombre, () => {
    test("muestra su contenido con la cuenta E2E", async ({ page }) => {
      await page.goto(p.ruta(cuenta!));
      await esperarContenido(page, p);
    });

    test("con error 500 ofrece «Reintentar» y al volver la API recarga", async ({ page }) => {
      const manejador = fallar();
      await page.route(p.api, manejador);
      await page.goto((p.rutaEstados ?? p.ruta)(cuenta!));
      // La consola reintenta dos veces antes de mostrar el error.
      await expect(page.getByText(p.textoError).first()).toBeVisible({ timeout: 20_000 });
      await page.unroute(p.api, manejador);
      await page.getByRole("button", { name: "Reintentar" }).click();
      await expect(page.getByText(p.textoError)).toHaveCount(0);
      await esperarContenido(page, p);
    });

    test("con respuesta vacía muestra la instrucción", async ({ page }) => {
      await page.route(p.api, devolver(p.vacio.cuerpo, p.vacio.estado));
      await page.goto((p.rutaEstados ?? p.ruta)(cuenta!));
      await expect(page.getByText(p.vacio.texto).first()).toBeVisible();
    });

    test("sin conexión avisa que los datos pueden estar desactualizados y deshabilita las escrituras", async ({
      page,
      context,
    }) => {
      await page.goto(p.ruta(cuenta!));
      await esperarContenido(page, p);
      await context.setOffline(true);
      await expect(page.getByText(AVISO_SIN_CONEXION).first()).toBeVisible();
      if (p.textoSinConexion) await expect(page.getByText(p.textoSinConexion).first()).toBeVisible();
      for (const b of p.escribe) {
        for (const boton of await page.getByRole("button", { name: b.nombre, exact: b.exacto }).all()) {
          await expect(boton).toBeDisabled();
        }
      }
    });

    test("axe: sin violaciones serias ni críticas", async ({ page }) => {
      await page.goto(p.ruta(cuenta!));
      await esperarContenido(page, p);
      const { violations } = await new AxeBuilder({ page }).analyze();
      const graves = violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      expect(graves.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
    });
  });
}

// Los periodos y el cierre son datos globales: no se leen nombres (T-01.5-48).
test.describe("periodos de liquidación y cierre (solo lectura, Pitfall 6)", () => {
  test("liquidación sin periodo en la URL: ABIERTO en borrador o CERRADO en solo lectura", async ({ page }) => {
    await page.goto(`/consola/liquidacion?cuenta=${cuenta}`);
    await expect(page.getByRole("heading", { level: 1, name: /^Liquidación · / })).toBeVisible();
    const borrador = page.getByText(/^Borrador: el periodo sigue abierto/);
    const cerrado = page.getByText(/La liquidación de este periodo no cambia/);
    // Dos ramas válidas (la compuerta del plan 15 puede cerrar los periodos de dev); nunca en blanco ni en error.
    await expect(borrador.or(cerrado)).toBeVisible();
    await expect(page.getByText(/No pudimos cargar/)).toHaveCount(0);
    if (await cerrado.isVisible()) await expect(page.getByText(/Cerrado( el .+)?\./).first()).toBeVisible();
  });

  test("cierre: «Cerrar mes» solo se lee; con el periodo CERRADO no hay botón y se ve «Reporte congelado»", async ({
    page,
  }) => {
    const verificacion = page.waitForResponse(
      (r) => /\/cierres\/imile\/[\d-]+\/verificacion/.test(r.url()) && r.request().method() === "GET",
    );
    await page.goto(`/consola/imile/cierre?cuenta=${cuenta}`);
    await expect(page.getByRole("heading", { level: 1, name: /^Cierre de mes IMILE · / })).toBeVisible();
    const boton = page.getByRole("button", { name: "Cerrar mes", exact: true });
    const congelado = page.getByText(/Reporte congelado/).first();
    await expect(boton.or(congelado)).toBeVisible();
    if ((await boton.count()) > 0) {
      // ABIERTO: el botón existe y su estado sigue a puede_cerrar de la verificación (la API decide, no la web).
      const r = await verificacion;
      expect(r.ok()).toBe(true);
      const { puede_cerrar } = (await r.json()) as { puede_cerrar: boolean };
      if (puede_cerrar) await expect(boton).toBeEnabled();
      else {
        await expect(boton).toBeDisabled();
        await expect(page.getByText("Resuelve los bloqueos de la verificación para poder cerrar el mes.")).toBeVisible();
      }
    } else {
      // CERRADO: solo lectura.
      await expect(congelado).toBeVisible();
      await expect(boton).toHaveCount(0);
    }
  });
});

test.describe("equivalencias: acciones sensibles", () => {
  test("«No liquidable» abre su diálogo y se cancela sin confirmar", async ({ page }) => {
    const escrituras: string[] = [];
    page.on("request", (r) => {
      if (r.method() !== "GET" && r.method() !== "OPTIONS" && r.url().includes("/api/v1/")) escrituras.push(r.url());
    });
    await page.goto(`/consola/imile/equivalencias?cuenta=${cuenta}`);
    await expect(
      page.getByRole("table").or(page.getByText("No hay nombres pendientes de confirmar")).first(),
    ).toBeVisible();
    const boton = page.getByRole("button", { name: "No liquidable", exact: true }).first();
    test.skip((await boton.count()) === 0, "la cuenta E2E no tiene nombres pendientes de confirmar");
    await boton.click();
    const dialogo = page.getByRole("alertdialog");
    await expect(dialogo.getByRole("heading", { name: "Marcar como no liquidable" })).toBeVisible();
    await dialogo.getByRole("button", { name: "Volver a equivalencias" }).click();
    await expect(dialogo).toBeHidden();
    expect(escrituras).toEqual([]);
  });
});

test.describe("recorrido por la navegación del marco", () => {
  test("carga → importaciones → tablero → hallazgos → equivalencias → repartidores → liquidación → cierre → envío", async ({
    page,
  }) => {
    await page.goto(PANTALLAS_REALES[0]!.ruta(cuenta!));
    for (const p of PANTALLAS_REALES) {
      if (p !== PANTALLAS_REALES[0]) {
        await page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: p.enlace, exact: true }).click();
      }
      await expect(page.getByRole("heading", { level: 1 }).first()).toContainText(p.encabezado);
      await expect(p.contenido(page).first()).toBeVisible();
    }
  });
});

test.describe("envío del fixture", () => {
  test("la guía que salió de la carga se busca y abre su detalle", async ({ page }) => {
    await subirFixture(page);
    // «Todas» las filas: la guía se lee del reporte de la carga, no se escribe a mano.
    await page.getByRole("combobox", { name: "Filas" }).click();
    await page.getByRole("option", { name: "Todas", exact: true }).click();
    const tabla = page.getByRole("table", { name: "Filas de la importación" });
    await expect(tabla.getByRole("cell").first()).toBeVisible();
    const guias = await tabla.getByRole("row").evaluateAll((filas) =>
      filas.map((f) => f.querySelectorAll("td")[1]?.textContent?.trim() ?? "").filter((g) => g !== "" && g !== "—"),
    );
    expect(guias.length).toBeGreaterThan(0);
    await page.goto(`/consola/envios?cuenta=${cuenta}&ref=${encodeURIComponent(guias[0]!)}`);
    await expect(page).toHaveURL(/\/consola\/envios\/[0-9a-f-]{36}/);
    await expect(page.getByRole("heading", { level: 1 }).first()).not.toContainText("Buscar envío");
    await expect(page.getByText(/No pudimos cargar el envío/)).toHaveCount(0);
  });
});
