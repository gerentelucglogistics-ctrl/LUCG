import { execFile } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import { chromium, expect, test, type Locator, type Page } from "@playwright/test";
import { cookiesDeBypass } from "./bypass";
import { fueraDelRepo } from "./fuera-del-repo";
import { ARCHIVO_SESION } from "./sesion";

// Lighthouse de una pantalla de la consola CON SESIÓN en dev (D-14, A6 de RESEARCH): la de `LIGHTHOUSE_RUTA`, de la
// lista `ESPERA` (/consola/imile por defecto). Se corre a mano con el proyecto
// lighthouse-dev; no entra a dev, e2e:dev ni CI. Playwright lanza un Chromium persistente con un puerto CDP, aplica la
// sesión del proyecto setup (localStorage) y la cookie de bypass de Vercel, y Lighthouse se conecta a ese navegador con
// --disable-storage-reset (sin él borra el localStorage y mide /login). Lighthouse abre su pestaña en el contexto por
// defecto del navegador, por eso el contexto debe ser persistente.
//
// Secretos (T-01.5-59, T-01.5-63): el bypass de Vercel viaja solo como cookie del host de dev (cookiesDeBypass), nunca
// como --extra-headers: Lighthouse pondría la cabecera en todas las peticiones de la página (Supabase, API, Sentry) y la
// guardaría en su JSON. El perfil vive en un directorio temporal que se borra al terminar; los JSON van solo a
// LIGHTHOUSE_SALIDA_PRIVADA, fuera del repo, con permisos 0600. Solo se imprime una línea de puntajes por corrida.

const WEB_DEV = "https://app-dev.lucglogistics.com";
/** Pantallas que se miden y lo que demuestra que cada una ya pintó sus datos. */
const ESPERA: Record<string, (p: Page) => Locator> = {
  "/consola/imile": (p) => p.getByTestId("indicador-pendientes"),
  "/consola/operacion": (p) => p.getByRole("heading", { name: "Pide atención", exact: true }),
  "/consola/imile/cruce": (p) => p.getByRole("table", { name: "Días del cruce" }),
  "/consola/imile/cruce/:dia": (p) => p.getByRole("table", { name: "Comparación del día" }),
  // La pestaña «Tarifas» (`?pestana=tarifas`) de una cuenta con tarifa vigente.
  "/consola/cuentas/:id": (p) => p.getByRole("table", { name: "Valores de la tarifa" }),
  // El formulario pide la sesión de quien puede cambiar tarifas (superadministrador).
  "/consola/cuentas/:id/tarifas/nueva": (p) =>
    p.getByRole("textbox", { name: "Precio base por envío ($)", exact: true }),
  "/consola/reportes/precios": (p) => p.getByRole("table", { name: "Precios por resolver" }),
};
/** Puede llevar `?cuenta=<id>`. */
const RUTA = process.env.LIGHTHOUSE_RUTA || "/consola/imile";
const CAMINO = RUTA.split("?")[0]!;
const PANTALLA = CAMINO.replace(/\/\d{4}-\d{2}-\d{2}$/, "/:dia").replace(
  /\/[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}(?=\/|$)/,
  "/:id",
);
const LIGHTHOUSE = "lighthouse@13.7.0";
const CATEGORIAS = ["performance", "accessibility", "best-practices"] as const;

const web = process.env.BASE_URL_WEB ?? "";
const salidaPrivada = process.env.LIGHTHOUSE_SALIDA_PRIVADA ?? "";

/** Puerto CDP real: Chromium arranca con --remote-debugging-port=0 y lo escribe en DevToolsActivePort (sin carrera). */
async function puertoCdp(perfil: string): Promise<number> {
  const archivo = path.join(perfil, "DevToolsActivePort");
  for (let i = 0; i < 50 && !fs.existsSync(archivo); i++) await new Promise((r) => setTimeout(r, 100));
  const puerto = Number(fs.readFileSync(archivo, "utf8").split("\n")[0]);
  if (!Number.isInteger(puerto) || puerto <= 0) throw new Error("Chromium no publicó su puerto CDP");
  return puerto;
}

type Lhr = { finalDisplayedUrl?: string; categories?: Record<string, { score: number | null } | undefined> };

async function medir(formato: "movil" | "escritorio", puerto: number): Promise<void> {
  const salida = path.join(salidaPrivada, `lh-${formato}.json`);
  const args = [
    "dlx",
    LIGHTHOUSE,
    `${WEB_DEV}${RUTA}`,
    `--port=${puerto}`,
    "--disable-storage-reset",
    `--only-categories=${CATEGORIAS.join(",")}`,
    "--output=json",
    `--output-path=${salida}`,
    ...(formato === "escritorio" ? ["--preset=desktop"] : []),
  ];
  // Asíncrono a propósito: Playwright retiene las pestañas nuevas hasta reanudarlas desde su bucle de eventos; con
  // execFileSync el bucle se bloquea y Lighthouse termina en PROTOCOL_TIMEOUT.
  try {
    await promisify(execFile)("pnpm", args, { timeout: 120_000 });
  } catch (e) {
    const { code, signal, stderr } = e as { code?: number; signal?: string; stderr?: string };
    const cola = stderr?.trim().split("\n").slice(-5).join("\n") ?? "";
    throw new Error(`lighthouse (${formato}) falló (code=${code} signal=${signal}): ${cola}`);
  }
  fs.chmodSync(salida, 0o600);
  const lhr = JSON.parse(fs.readFileSync(salida, "utf8")) as Lhr;
  const final = new URL(lhr.finalDisplayedUrl ?? "about:blank").pathname;
  if (final.endsWith("/login")) throw new Error("Lighthouse midió el ingreso: la sesión no se aplicó");
  expect(final.replace(/\/$/, ""), "Lighthouse debe medir la pantalla pedida").toBe(CAMINO);
  const puntajes = CATEGORIAS.map((c) => {
    const score = lhr.categories?.[c]?.score;
    if (score == null) throw new Error(`sin puntaje de ${c}`);
    return `${c}=${Math.round(score * 100)}`;
  });
  console.log(`lighthouse: ${formato} ${puntajes.join(" ")}`);
}

test(`Lighthouse de ${CAMINO} con sesión en dev`, async () => {
  if (!Object.hasOwn(ESPERA, PANTALLA)) throw new Error(`LIGHTHOUSE_RUTA solo admite ${Object.keys(ESPERA).join(" o ")}`);
  test.skip(web.replace(/\/$/, "") !== WEB_DEV, "solo contra la web de dev");
  test.skip(salidaPrivada === "", "falta LIGHTHOUSE_SALIDA_PRIVADA");
  if (!fueraDelRepo(salidaPrivada)) throw new Error("LIGHTHOUSE_SALIDA_PRIVADA está dentro del repo");
  const secreto = process.env.VERCEL_BYPASS_WEB;
  if (!secreto) throw new Error("falta VERCEL_BYPASS_WEB");
  fs.mkdirSync(salidaPrivada, { recursive: true, mode: 0o700 });
  fs.chmodSync(salidaPrivada, 0o700);
  if (!fs.existsSync(ARCHIVO_SESION)) throw new Error("no hay sesión del proyecto setup (¿faltan E2E_USER_ADMIN/E2E_PASS_ADMIN?)");

  const estado = JSON.parse(fs.readFileSync(ARCHIVO_SESION, "utf8")) as {
    origins: { origin: string; localStorage: { name: string; value: string }[] }[];
  };
  const entradas = estado.origins.find((o) => o.origin === WEB_DEV)?.localStorage ?? [];
  if (entradas.length === 0) throw new Error("el setup no dejó sesión para la web de dev");

  const temporal = fs.mkdtempSync(path.join(os.tmpdir(), "lucg-lighthouse-"));
  const perfil = path.join(temporal, "perfil");
  let contexto: Awaited<ReturnType<typeof chromium.launchPersistentContext>> | undefined;
  try {
    contexto = await chromium.launchPersistentContext(perfil, { args: ["--remote-debugging-port=0"] });
    const puerto = await puertoCdp(perfil);
    await contexto.addCookies(await cookiesDeBypass(WEB_DEV, secreto));
    const pagina = contexto.pages()[0] ?? (await contexto.newPage());
    await pagina.goto(WEB_DEV);
    await pagina.evaluate((lista) => {
      for (const { name, value } of lista) localStorage.setItem(name, value);
    }, entradas);
    await pagina.goto(`${WEB_DEV}${RUTA}`);
    await expect(ESPERA[PANTALLA]!(pagina)).toBeVisible({ timeout: 30_000 });
    expect(new URL(pagina.url()).pathname).toBe(CAMINO);

    await medir("movil", puerto);
    await medir("escritorio", puerto);
  } finally {
    await contexto?.close();
    fs.rmSync(temporal, { recursive: true, force: true });
  }
});
