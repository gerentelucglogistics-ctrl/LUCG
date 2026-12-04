import fs from "node:fs";
import path from "node:path";
import type { Page, TestInfo } from "@playwright/test";
import { RELACION_LLEGADA } from "../apps/web/src/prototipo/datos/recepcion";
import { expect, test } from "./bypass";
import { ESTADOS_PANTALLA, NO_APLICA, PANTALLAS_CONSOLA } from "./pantallas-consola";
import { PANTALLAS_PWA } from "./pantallas-pwa";
import { claveSesion, sesionPorApi } from "./sesion";

// Capturas del acta de pantallas (D-09): cada pantalla de la consola y de la PWA en sus estados y viewports del
// contrato. Las celdas «N/A» de las matrices no se capturan: el acta nunca muestra la vista normal bajo la etiqueta
// de un estado. Las capturas van a ACTA_CAPTURAS, siempre fuera del repo (T-00.3-61). Las credenciales del
// repartidor salen de variables de entorno y no se imprimen.
const RAIZ_REPO = fs.realpathSync(path.resolve(__dirname, ".."));

type Entrada = {
  app: "consola" | "pwa";
  pantalla: string;
  nombre: string;
  estado: string;
  proyecto: string;
  archivo: string;
  /** Posición de la pantalla en su matriz: el acta las ordena igual que el contrato. */
  orden: number;
};

const ORDEN: Record<Entrada["app"], string[]> = {
  consola: PANTALLAS_CONSOLA.map((p) => p.id),
  pwa: PANTALLAS_PWA.map((p) => p.id),
};

/** Carpeta de capturas: obligatoria, absoluta y fuera del repo. */
function carpetaCapturas(): string {
  const dir = process.env.ACTA_CAPTURAS;
  if (!dir) throw new Error("falta ACTA_CAPTURAS (carpeta fuera del repo para las capturas)");
  if (!path.isAbsolute(dir)) throw new Error("ACTA_CAPTURAS debe ser una ruta absoluta");
  fs.mkdirSync(dir, { recursive: true });
  const real = fs.realpathSync(dir);
  if (real === RAIZ_REPO || real.startsWith(`${RAIZ_REPO}${path.sep}`)) {
    throw new Error("ACTA_CAPTURAS debe estar fuera del repo (D-22)");
  }
  return real;
}

/** Guarda la captura, su registro y regenera indice.json con todo lo capturado hasta ahora (varios proyectos a la vez). */
async function capturar(page: Page, info: TestInfo, e: Omit<Entrada, "proyecto" | "archivo" | "orden">): Promise<void> {
  const base = carpetaCapturas();
  const proyecto = info.project.name;
  const archivo = `${e.app}/${e.pantalla}--${e.estado}--${proyecto}.png`;
  fs.mkdirSync(path.join(base, e.app), { recursive: true });
  await page.screenshot({ fullPage: true, path: path.join(base, archivo), animations: "disabled" });
  const entrada: Entrada = { ...e, proyecto, archivo, orden: ORDEN[e.app].indexOf(e.pantalla) };
  fs.mkdirSync(path.join(base, ".registro"), { recursive: true });
  fs.writeFileSync(path.join(base, ".registro", `${archivo.replaceAll("/", "__")}.json`), JSON.stringify(entrada));
  const entradas = fs
    .readdirSync(path.join(base, ".registro"))
    .sort()
    .map((f) => JSON.parse(fs.readFileSync(path.join(base, ".registro", f), "utf8")) as Entrada);
  const tmp = path.join(base, `.indice-${process.pid}.tmp`);
  fs.writeFileSync(tmp, JSON.stringify(entradas, null, 2));
  fs.renameSync(tmp, path.join(base, "indice.json"));
}

test.beforeEach(async ({ page }) => {
  carpetaCapturas();
  await page.clock.setFixedTime(new Date("2026-12-03T15:00:00-05:00"));
});

const esConsola = (info: TestInfo) => info.project.name.startsWith("acta-consola");
const esPwa = (info: TestInfo) => info.project.name.startsWith("acta-pwa");

test.describe("consola", () => {
  test.beforeEach(({}, info) => {
    test.skip(!esConsola(info), "solo en los proyectos de la consola");
  });

  for (const p of PANTALLAS_CONSOLA) {
    test(`consola · ${p.id}`, async ({ page }, info) => {
      const reg = { app: "consola", pantalla: p.id, nombre: p.nombre } as const;
      await page.goto(p.ruta);
      await expect(page.locator("h1").first()).toBeVisible();
      await capturar(page, info, { ...reg, estado: "normal" });
      for (const estado of ESTADOS_PANTALLA) {
        const esperado = p.estados[estado];
        if (esperado === NO_APLICA) continue;
        await page.goto(`${p.ruta}?demo=${estado}`);
        const lugar = page.getByText(esperado.texto).first();
        if (estado === "cargando") await expect(lugar).toBeAttached();
        else await expect(lugar).toBeVisible();
        await capturar(page, info, { ...reg, estado });
      }
    });
  }

  test("consola · diálogos de las acciones sensibles", async ({ page }, info) => {
    await page.goto("/prototipo/consola/imile/equivalencias");
    await page.getByRole("button", { name: "Confirmar repartidor" }).first().click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await capturar(page, info, { app: "consola", pantalla: "equivalencias", nombre: "Equivalencias de repartidores", estado: "dialogo-confirmar" });

    await page.goto("/prototipo/consola/imile/cierre?demo=normal");
    await page.getByRole("button", { name: "Cerrar mes" }).click();
    await expect(page.getByRole("alertdialog")).toBeVisible();
    await capturar(page, info, { app: "consola", pantalla: "cierre", nombre: "Cierre de mes IMILE", estado: "dialogo-cierre" });
  });

  test("consola · recepción con cada resultado", async ({ page }, info) => {
    const reg = { app: "consola", pantalla: "recepcion", nombre: "Recepción por escaneo" } as const;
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
    await capturar(page, info, { ...reg, estado: "guia-no-reconocida" });
    await campo.fill(RELACION_LLEGADA[0]);
    await campo.press("Enter");
    await expect(page.getByText("Ya está en este lote").first()).toBeVisible();
    await capturar(page, info, { ...reg, estado: "ya-en-el-lote" });
    await expect(page.getByText("3 escaneados")).toBeVisible();
    await page.getByRole("button", { name: "Confirmar recepción de 3 envíos" }).click();
    await expect(page.getByText("Recepción confirmada: 3 envíos recibidos en bodega.")).toBeVisible();
    await capturar(page, info, { ...reg, estado: "recepcion-confirmada" });
  });
});

function credenciales(): { email: string; password: string; supabaseUrl: string } | null {
  const email = process.env.E2E_USER_REPARTIDOR ?? process.env.E2E_USER_ADMIN;
  const password = process.env.E2E_PASS_REPARTIDOR ?? process.env.E2E_PASS_ADMIN;
  const supabaseUrl = process.env.E2E_SUPABASE_URL;
  return email && password && supabaseUrl && process.env.E2E_SUPABASE_PUBLISHABLE_KEY ? { email, password, supabaseUrl } : null;
}

/** Sesión por API (la contraseña no pasa por una acción de página), registro del teléfono y ruta descargada. */
async function entrarYDescargar(page: Page): Promise<void> {
  const c = credenciales()!;
  const sesion = await sesionPorApi(page.request, c);
  await page.goto("/prototipo/ingreso");
  const listo = () =>
    page.evaluate(() => Promise.race([navigator.serviceWorker.ready.then(() => true), new Promise<boolean>((ok) => setTimeout(() => ok(false), 10_000))]));
  if (!(await listo())) {
    await page.reload();
    await listo();
  }
  if (!(await page.evaluate(() => navigator.serviceWorker.controller !== null))) await page.reload();
  await page.evaluate(([k, v]) => localStorage.setItem(k, v), [claveSesion(c.supabaseUrl), JSON.stringify(sesion)]);
  await page.goto("/prototipo/dispositivo");
  await page.getByRole("button", { name: "Registrar este teléfono" }).click();
  await page.getByRole("button", { name: "Ir a mi ruta de hoy" }).click();
  await expect(page.getByRole("heading", { name: "Mi ruta de hoy" })).toBeVisible();
  await expect(page.getByText(/\d+ paradas · \d+ bultos/)).toBeVisible({ timeout: 20_000 });
}

test.describe("PWA", () => {
  test.beforeEach(({}, info) => {
    test.skip(!esPwa(info), "solo en los proyectos de la PWA");
  });

  test("pwa · todas las pantallas y sus estados", async ({ page }, info) => {
    test.skip(!credenciales(), "faltan las credenciales del repartidor o E2E_SUPABASE_*");
    test.setTimeout(600_000);
    const fallas: string[] = [];
    // Una falla en una captura no frena las demás: se junta y se reporta al final.
    const paso = async (nombre: string, fn: () => Promise<void>) => {
      try {
        await fn();
      } catch (e) {
        fallas.push(`${nombre}: ${(e as Error).message.split("\n")[0]}`);
      }
    };

    await entrarYDescargar(page);
    const hrefs = await page.locator('a[href*="/prototipo/parada/"]').evaluateAll((as) => as.map((a) => a.getAttribute("href")!));
    const id = hrefs[0].split("/").pop()!;

    for (const p of PANTALLAS_PWA) {
      const reg = { app: "pwa", pantalla: p.id, nombre: p.nombre } as const;
      await paso(`${p.id} normal`, async () => {
        await page.goto(p.ruta.replace(":id", id));
        await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
        await capturar(page, info, { ...reg, estado: "normal" });
      });
      for (const estado of ESTADOS_PANTALLA) {
        const celda = p.estados[estado];
        if (celda === NO_APLICA) continue;
        await paso(`${p.id} ${estado}`, async () => {
          await page.goto(`${p.ruta.replace(":id", id)}?demo=${estado}`);
          const texto = page.getByText(celda.texto).first();
          if (estado === "cargando") await expect(texto).toBeAttached();
          else await expect(texto).toBeVisible();
          await capturar(page, info, { ...reg, estado });
        });
      }
    }

    // Extras del contrato: entrega con parcial y con recaudo.
    const entrega = { app: "pwa", pantalla: "entrega", nombre: "Entregar" } as const;
    let parcial = false;
    let recaudo = false;
    for (const href of hrefs) {
      if (parcial && recaudo) break;
      await paso(`entrega ${href}`, async () => {
        await page.goto(`${href}/entrega`);
        // La parada se lee de IndexedDB: se espera su contenido antes de buscar el recaudo y los bultos.
        await expect(page.getByRole("heading", { name: "Bultos" })).toBeVisible();
        if (!recaudo && (await page.getByText(/Valor a cobrar/).count()) > 0) {
          await capturar(page, info, { ...entrega, estado: "con-recaudo" });
          recaudo = true;
        }
        const casillas = page.getByRole("checkbox");
        if (!parcial && (await casillas.count()) > 1) {
          await casillas.first().click();
          if ((await page.getByText(/Entrega parcial:/).count()) === 0) await casillas.first().click();
          await expect(page.getByText(/Entrega parcial:/)).toBeVisible();
          await capturar(page, info, { ...entrega, estado: "parcial" });
          parcial = true;
        }
      });
    }
    if (!parcial) fallas.push("entrega parcial: ninguna parada tiene más de un bulto");
    if (!recaudo) fallas.push("entrega con recaudo: ninguna parada tiene recaudo");

    // Extras: recepción con cada resultado (por «Escribir guía», sin depender de la cámara).
    const recepcion = { app: "pwa", pantalla: "recepcion", nombre: "Recibir bultos" } as const;
    await paso("recepcion resultados", async () => {
      await page.goto("/prototipo/recepcion");
      const campo = page.getByLabel("Escribir guía");
      await expect(campo).toBeVisible();
      // La etiqueta de cada bulto es «<bulto> · pendiente|recibido»: la referencia es lo anterior al separador.
      const etiqueta = await page.getByRole("checkbox").first().evaluate((el) => (el as HTMLInputElement).labels?.[0]?.textContent ?? "");
      const bulto = etiqueta.split(" · ")[0].trim();
      await campo.fill("XX-PRUEBA-0000");
      await page.getByRole("button", { name: "Agregar guía" }).click();
      await expect(page.getByText("Este bulto no está en tu ruta")).toBeVisible();
      await capturar(page, info, { ...recepcion, estado: "fuera-de-ruta" });
      await campo.fill(bulto);
      await page.getByRole("button", { name: "Agregar guía" }).click();
      await expect(page.getByText("Bulto recibido", { exact: true })).toBeVisible();
      await capturar(page, info, { ...recepcion, estado: "bulto-recibido" });
      await campo.fill(bulto);
      await page.getByRole("button", { name: "Agregar guía" }).click();
      await expect(page.getByText("Ya escaneaste este bulto")).toBeVisible();
      await capturar(page, info, { ...recepcion, estado: "ya-escaneado" });
    });

    // Extras: diálogo de cada acción sensible abierto.
    await paso("dialogo cierre de ruta", async () => {
      await page.goto("/prototipo/cierre");
      await page.getByRole("button", { name: "Cerrar ruta", exact: true }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await capturar(page, info, { app: "pwa", pantalla: "cierre", nombre: "Cerrar ruta", estado: "dialogo-cierre" });
    });
    await paso("dialogo reenviar eventos", async () => {
      await page.goto("/prototipo/prueba");
      await page.getByRole("button", { name: "Reenviar los últimos 10 eventos", exact: true }).click();
      await expect(page.getByRole("dialog")).toBeVisible();
      await capturar(page, info, { app: "pwa", pantalla: "prueba", nombre: "Prueba de campo", estado: "dialogo-reenviar" });
    });

    expect(fallas, "capturas que fallaron").toEqual([]);
  });
});
