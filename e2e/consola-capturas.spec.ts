import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect, test as base } from "./bypass";
import { PANTALLAS_REALES } from "./consola-pantallas";
import { ARCHIVO_SESION, claveSesion } from "./sesion";

// Capturas de la consola real (fase 1.5, D-14) en escritorio (1440×900) y móvil (Pixel 7): las nueve pantallas con
// datos y el diálogo de cierre abierto, sin confirmar. Se guardan en .planning/phases/01.5-consola/capturas/.
//
// SOLO contra la base local con las fixtures anonimizadas y repartidores sintéticos (T-01.5-52, P-01.5-20): dev tiene
// nombres reales de repartidores y de liquidación, así que si la web o la API no son localhost el archivo se salta.
// Los datos se preparan por la API del coordinador y de forma idempotente (la segunda corrida no duplica nada).
// No forma parte de e2e:dev ni de CI.

const WEB = process.env.BASE_URL_WEB ?? "http://localhost:5173";
const API = process.env.BASE_URL_API ?? "";
const SEMILLA = "00000000-0000-0000-0000-000000000001"; // cuenta IMILE del seed local
const FIXTURES = path.resolve(__dirname, "../apps/api/tests/fixtures/imile");
const CAPTURAS = path.resolve(__dirname, "../.planning/phases/01.5-consola/capturas");
const LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/;
const PENDIENTES_QUE_SE_DEJAN = 3;

const hay = () => fs.existsSync(ARCHIVO_SESION);
const test = base.extend({
  storageState: async ({}, use) => {
    await use(hay() ? ARCHIVO_SESION : undefined);
  },
});

test.describe.configure({ mode: "serial" });

test.beforeEach(() => {
  test.skip(!LOCAL.test(WEB) || !LOCAL.test(API), "las capturas solo se toman contra la base local (nunca dev)");
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
});

async function token(page: Page): Promise<string> {
  const crudo = await page.evaluate((k) => localStorage.getItem(k), claveSesion(process.env.E2E_SUPABASE_URL!));
  return (JSON.parse(crudo!) as { access_token: string }).access_token;
}

async function api<T>(page: Page, metodo: "GET" | "POST", ruta: string, datos?: unknown): Promise<T> {
  const r = await page.request.fetch(`${API}${ruta}`, {
    method: metodo,
    headers: { Authorization: `Bearer ${await token(page)}` },
    data: datos,
  });
  expect(r.ok(), `${metodo} ${ruta.split("?")[0]}: HTTP ${r.status()}`).toBe(true);
  return (await r.json()) as T;
}

type Pagina<T> = { total: number; items: T[] };
type Importacion = { id: string; tipo: string };
type Repartidor = { id: string };
type Equivalencia = { id: string };

async function importar(page: Page, archivo: string): Promise<void> {
  await page.goto(`/consola/imile/carga?cuenta=${SEMILLA}`);
  await page.locator('input[type="file"]').setInputFiles(path.join(FIXTURES, archivo));
  await page.getByRole("button", { name: "Cargar", exact: true }).click();
  await expect(page).toHaveURL(/importacion=/);
  const id = new URL(page.url()).searchParams.get("importacion")!;
  await expect
    .poll(async () => (await api<{ estado: string }>(page, "GET", `/api/v1/importaciones/${id}?limite=1`)).estado, {
      timeout: 120_000,
      intervals: [1000, 2000, 5000],
    })
    .toMatch(/^COMPLETADA/);
}

test("datos de las fixtures y repartidores sintéticos (idempotente)", async ({ page }) => {
  test.setTimeout(300_000);
  await page.goto(`/consola/imile?cuenta=${SEMILLA}`);
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();

  // Subir el mismo archivo otra vez devuelve la misma importación (regla 4): es seguro repetirlo en cada corrida.
  // La llegada primero: así las entregas encuentran su plazo.
  for (const archivo of ["llegada.xlsx", "entregas_mes.xlsx", "entregas_dia.xlsx"]) await importar(page, archivo);

  // Dos repartidores sintéticos con una tarifa cada uno; se crea solo lo que falta.
  let repartidores = await api<(Repartidor & { numero_documento: string | null })[]>(page, "GET", "/api/v1/repartidores");
  for (const n of [1, 2]) {
    const documento = `800000000${n}`;
    const r =
      repartidores.find((x) => x.numero_documento === documento) ??
      (await api<Repartidor>(page, "POST", "/api/v1/repartidores", {
        nombre: `Repartidor Captura ${n}`,
        tipo_documento: "CC",
        numero_documento: documento,
        activo: true,
      }));
    const tarifas = await api<unknown[]>(page, "GET", `/api/v1/repartidores/${r.id}/tarifas`);
    if (tarifas.length === 0) {
      await api(page, "POST", `/api/v1/repartidores/${r.id}/tarifas`, { valor: "6500.00", vigente_desde: "2026-01-01" });
    }
  }
  repartidores = await api<(Repartidor & { numero_documento: string | null })[]>(page, "GET", "/api/v1/repartidores");

  // Se confirman todos los DA menos los últimos: la pantalla de equivalencias conserva pendientes con sugerencia.
  const pendientes = await api<Pagina<Equivalencia>>(
    page,
    "GET",
    `/api/v1/equivalencias?cuenta_id=${SEMILLA}&estado=PENDIENTE&limite=100`,
  );
  const resolver = pendientes.items.slice(0, Math.max(0, pendientes.items.length - PENDIENTES_QUE_SE_DEJAN));
  for (const [i, e] of resolver.entries()) {
    await api(page, "POST", `/api/v1/equivalencias/${e.id}/confirmar`, {
      repartidor_id: repartidores[i % repartidores.length]!.id,
    });
  }

  // Los cargos se generan en el worker: no se captura la liquidación a medias.
  const periodos = await api<{ periodo: string }[]>(page, "GET", "/api/v1/liquidacion/periodos");
  for (const { periodo } of periodos) {
    await expect
      .poll(
        async () => {
          const r = await api<{ por_repartidor: { entregas_por_generar: number }[] }>(
            page,
            "GET",
            `/api/v1/liquidacion/periodos/${periodo}/resumen?cuenta_id=${SEMILLA}`,
          );
          return r.por_repartidor.reduce((n, x) => n + x.entregas_por_generar, 0);
        },
        { timeout: 120_000, intervals: [1000, 2000, 5000] },
      )
      .toBe(0);
  }
});

test.describe("capturas", () => {
  test.beforeAll(() => fs.mkdirSync(CAPTURAS, { recursive: true }));

  for (const p of PANTALLAS_REALES.filter((x) => x.id !== "envio")) {
    test(`pantalla ${p.id}`, async ({ page }, info) => {
      await page.goto(p.ruta(SEMILLA));
      await expect(page.getByRole("heading", { level: 1 }).first()).toContainText(p.encabezado);
      // En el móvil las tablas se muestran como lista de tarjetas.
      await expect(p.contenido(page).or(page.locator("main ul[aria-label]")).first()).toBeVisible();
      await page.waitForLoadState("networkidle");
      await page.screenshot({ path: path.join(CAPTURAS, `${p.id}-${tamano(info.project.name)}.png`), fullPage: true });
    });
  }

  test("pantalla envio (detalle de una guía de las fixtures)", async ({ page }, info) => {
    await page.goto(`/consola/imile/importaciones?cuenta=${SEMILLA}`);
    const lista = await api<Pagina<Importacion>>(page, "GET", `/api/v1/importaciones?cuenta_id=${SEMILLA}&tipo=ENTREGAS&limite=1`);
    const reporte = await api<{ filas: { guia: string | null }[] }>(page, "GET", `/api/v1/importaciones/${lista.items[0]!.id}?limite=10`);
    const guia = reporte.filas.map((f) => f.guia).find((g) => g)!;
    await page.goto(`/consola/envios?cuenta=${SEMILLA}&ref=${encodeURIComponent(guia)}`);
    await expect(page).toHaveURL(/\/consola\/envios\/[0-9a-f-]{36}/);
    await expect(page.getByText(/No pudimos cargar el envío/)).toHaveCount(0);
    await expect(page.getByRole("heading", { level: 1 }).first()).not.toContainText("Buscar envío");
    await page.waitForLoadState("networkidle");
    await page.screenshot({ path: path.join(CAPTURAS, `envio-${tamano(info.project.name)}.png`), fullPage: true });
  });

  test("diálogo de cierre abierto, sin confirmar", async ({ page }, info) => {
    const verificacion = /\/cierres\/imile\/[\d-]+\/verificacion/;
    await page.goto(`/consola/imile/cierre?cuenta=${SEMILLA}`);
    const periodo = (await api<{ periodo: string; estado: string }[]>(page, "GET", "/api/v1/liquidacion/periodos")).find(
      (x) => x.estado === "ABIERTO",
    )?.periodo;
    test.skip(!periodo, "no hay un periodo abierto para mostrar el diálogo");
    // En la base de fixtures el mes casi nunca está listo para cerrar. Solo para esta captura, la verificación que
    // ve el navegador dice «puede cerrar»; la API real no se toca y el diálogo jamás se confirma.
    await page.route(verificacion, async (ruta) => {
      const respuesta = await ruta.fetch();
      const cuerpo = (await respuesta.json()) as Record<string, unknown>;
      await ruta.fulfill({ response: respuesta, json: { ...cuerpo, puede_cerrar: true } });
    });
    const escrituras: string[] = [];
    page.on("request", (r) => {
      if (r.method() === "POST" && r.url().includes("/cerrar")) escrituras.push(r.url());
    });
    await page.goto(`/consola/imile/cierre/${periodo}?cuenta=${SEMILLA}`);
    const boton = page.getByRole("button", { name: "Cerrar mes", exact: true });
    await expect(boton).toBeEnabled();
    await boton.click();
    const dialogo = page.getByRole("alertdialog");
    await expect(dialogo.getByRole("heading", { name: /^Cerrar el mes de / })).toBeVisible();
    await page.waitForTimeout(600); // fin de la animación de entrada del diálogo
    // Solo el recuadro visible: la superposición del diálogo cubre la ventana, no la página entera.
    await page.screenshot({ path: path.join(CAPTURAS, `cierre-dialogo-${tamano(info.project.name)}.png`) });
    await dialogo.getByRole("button", { name: "Volver al cierre" }).click();
    await expect(dialogo).toBeHidden();
    expect(escrituras).toEqual([]);
  });
});

function tamano(proyecto: string): "escritorio" | "movil" {
  return proyecto.endsWith("movil") ? "movil" : "escritorio";
}
