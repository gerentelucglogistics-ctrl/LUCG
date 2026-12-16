import fs from "node:fs";
import path from "node:path";
import type { Page, TestInfo } from "@playwright/test";
import { RELACION_LLEGADA } from "../apps/web/src/prototipo/datos/recepcion";
import { expect, test } from "./bypass";
import { ESTADOS_PANTALLA, NO_APLICA, PANTALLAS_CONSOLA } from "./prototipo-pantallas";

// Recortado el 2026-12-07 (D-03 de la fase 1.5): el acta de 0.3 es histórica (su huella está sobre el PDF, no sobre
// este spec) y las pantallas de tablero, carga, equivalencias, liquidación, cierre y detalle ya son reales; aquí quedan
// las de la consola que se conservan (ingreso y recepción).
// PWA del prototipo retirada en 3.2 (D-21, ADR-030); el acta de 0.3 queda en el historial.
// Capturas del acta de pantallas (D-09): cada pantalla de la consola en sus estados y viewports del contrato. Las
// celdas «N/A» de las matrices no se capturan: el acta nunca muestra la vista normal bajo la etiqueta de un estado.
// Las capturas van a ACTA_CAPTURAS, siempre fuera del repo (T-00.3-61).
const RAIZ_REPO = fs.realpathSync(path.resolve(__dirname, ".."));

type Entrada = {
  app: "consola";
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
