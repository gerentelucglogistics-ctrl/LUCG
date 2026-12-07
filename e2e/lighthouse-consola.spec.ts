import { execFile } from "node:child_process";
import fs from "node:fs";
import net from "node:net";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";
import { chromium, expect, test } from "@playwright/test";
import { cookiesDeBypass } from "./bypass";
import { fueraDelRepo } from "./fuera-del-repo";
import { ARCHIVO_SESION } from "./sesion";

// Lighthouse de /consola/imile CON SESIÓN en dev (D-14, A6 de RESEARCH). Se corre a mano con el proyecto
// lighthouse-dev; no entra a dev, e2e:dev ni CI. Playwright lanza un Chromium persistente con un puerto CDP, aplica la
// sesión del proyecto setup (localStorage) y la cookie de bypass de Vercel, y Lighthouse se conecta a ese navegador con
// --disable-storage-reset (sin él borra el localStorage y mide /login). Lighthouse abre su pestaña en el contexto por
// defecto del navegador, por eso el contexto debe ser persistente.
//
// Secretos (T-01.5-59, T-01.5-63): el perfil y el archivo de cabeceras viven en un directorio temporal que se borra al
// terminar; los JSON de Lighthouse (llevan las cabeceras extra) van solo a LIGHTHOUSE_SALIDA_PRIVADA, fuera del repo. Solo
// se imprime una línea de puntajes por corrida.

const WEB_DEV = "https://app-dev.lucglogistics.com";
const RUTA = "/consola/imile";
const LIGHTHOUSE = "lighthouse@13.7.0";
const CATEGORIAS = ["performance", "accessibility", "best-practices"] as const;

const web = process.env.BASE_URL_WEB ?? "";
const salidaPrivada = process.env.LIGHTHOUSE_SALIDA_PRIVADA ?? "";

function puertoLibre(): Promise<number> {
  return new Promise((resolve, reject) => {
    const servidor = net.createServer();
    servidor.once("error", reject);
    servidor.listen(0, "127.0.0.1", () => {
      const { port } = servidor.address() as net.AddressInfo;
      servidor.close(() => resolve(port));
    });
  });
}

type Lhr = { finalDisplayedUrl?: string; categories?: Record<string, { score: number | null } | undefined> };

async function medir(formato: "movil" | "escritorio", puerto: number, cabeceras: string): Promise<void> {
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
    `--extra-headers=${cabeceras}`,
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
  const lhr = JSON.parse(fs.readFileSync(salida, "utf8")) as Lhr;
  const final = new URL(lhr.finalDisplayedUrl ?? "about:blank").pathname;
  if (final.endsWith("/login")) throw new Error("Lighthouse midió el ingreso: la sesión no se aplicó");
  expect(final, "Lighthouse debe medir la consola").toMatch(/\/consola\/imile\/?$/);
  const puntajes = CATEGORIAS.map((c) => {
    const score = lhr.categories?.[c]?.score;
    expect(typeof score, `sin puntaje de ${c}`).toBe("number");
    return `${c}=${Math.round((score as number) * 100)}`;
  });
  console.log(`lighthouse: ${formato} ${puntajes.join(" ")}`);
}

test("Lighthouse de /consola/imile con sesión en dev", async () => {
  test.skip(web.replace(/\/$/, "") !== WEB_DEV, "solo contra la web de dev");
  test.skip(salidaPrivada === "", "falta LIGHTHOUSE_SALIDA_PRIVADA");
  if (!fueraDelRepo(salidaPrivada)) throw new Error("LIGHTHOUSE_SALIDA_PRIVADA está dentro del repo");
  const secreto = process.env.VERCEL_BYPASS_WEB;
  if (!secreto) throw new Error("falta VERCEL_BYPASS_WEB");
  fs.mkdirSync(salidaPrivada, { recursive: true, mode: 0o700 });

  const estado = JSON.parse(fs.readFileSync(ARCHIVO_SESION, "utf8")) as {
    origins: { origin: string; localStorage: { name: string; value: string }[] }[];
  };
  const entradas = estado.origins.find((o) => o.origin === WEB_DEV)?.localStorage ?? [];
  if (entradas.length === 0) throw new Error("el setup no dejó sesión para la web de dev");

  const temporal = fs.mkdtempSync(path.join(os.tmpdir(), "lucg-lighthouse-"));
  const cabeceras = path.join(temporal, "cabeceras.json");
  const puerto = await puertoLibre();
  const contexto = await chromium.launchPersistentContext(path.join(temporal, "perfil"), {
    args: [`--remote-debugging-port=${puerto}`],
  });
  try {
    await contexto.addCookies(await cookiesDeBypass(WEB_DEV, secreto));
    const pagina = contexto.pages()[0] ?? (await contexto.newPage());
    await pagina.goto(WEB_DEV);
    await pagina.evaluate((lista) => {
      for (const { name, value } of lista) localStorage.setItem(name, value);
    }, entradas);
    await pagina.goto(`${WEB_DEV}${RUTA}`);
    await expect(pagina.getByTestId("indicador-pendientes")).toBeVisible({ timeout: 30_000 });
    expect(new URL(pagina.url()).pathname).toBe(RUTA);

    fs.writeFileSync(cabeceras, JSON.stringify({ "x-vercel-protection-bypass": secreto }), { mode: 0o600 });
    await medir("movil", puerto, cabeceras);
    await medir("escritorio", puerto, cabeceras);
  } finally {
    await contexto.close();
    fs.rmSync(temporal, { recursive: true, force: true });
  }
});
