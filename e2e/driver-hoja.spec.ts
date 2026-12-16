import type { BrowserContext, Page } from "@playwright/test";
import { expect, test } from "./bypass";
import { contextoConSesion, entrar, escribirCodigo, esperarEstado, sesionDe, type DestinoDriver } from "./driver-sesion";
import {
  asignarPorApi,
  crearHojaPorApi,
  credencialesRepartidor,
  fechaBogota,
  limpiarRutas,
  prepararRutas,
  sesionAdmin,
  type Rutas,
} from "./rutas-datos";

// «Mi hoja» del repartidor en el driver (R40; D-01..D-03; plan 03.1-17). local-driver y dev-driver. Por API, con la
// sesión del administrador de e2e: un envío de 2 bultos clasificados, la hoja de HOY de A (obtener-o-crear: la fecha de
// hoy es de este spec, rutas.spec usa hoy + 7) con el bulto 1 asignado y la hoja de hoy de B. A ingresa (registra el
// teléfono si hace falta, 3.2), ve el bulto «Por recibir» en las paradas de su ruta, lo escribe y lo ve «Recibido» (D-02);
// B escribe el mismo código, ve «Lo tiene <A>», toca «Recibir» y lo ve «Recibido» en su ruta (D-03); sin red ve el aviso
// de 3.2 (lo recibido queda guardado). Ninguna aserción cuenta los totales de la hoja: puede traer bultos de corridas
// anteriores del mismo día. Las sesiones van por API al almacenamiento local (nunca por el formulario): las claves no
// pasan por una acción de página. Sin capturas, trazas ni video.

const repartidorA = credencialesRepartidor("");
const repartidorB = credencialesRepartidor("_2");
const faltan =
  !repartidorA ||
  !repartidorB ||
  !process.env.E2E_USER_ADMIN ||
  !process.env.E2E_PASS_ADMIN ||
  !process.env.E2E_SUPABASE_URL ||
  !process.env.E2E_SUPABASE_PUBLISHABLE_KEY ||
  !process.env.BASE_URL_API;

test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(({ browserName }) => {
  test.skip(
    faltan,
    "faltan E2E_USER_REPARTIDOR/E2E_PASS_REPARTIDOR, E2E_USER_REPARTIDOR_2/E2E_PASS_REPARTIDOR_2, E2E_USER_ADMIN/E2E_PASS_ADMIN, E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY o BASE_URL_API",
  );
  test.skip(browserName !== "chromium", "solo chromium");
});

/** El driver del proyecto (local-driver o dev-driver): su baseURL, su bypass de Vercel y su perfil de teléfono. */
function destino(): DestinoDriver {
  const { use, metadata } = test.info().project;
  const nombre = metadata?.bypassEnv as string | undefined;
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, locale, timezoneId } = use;
  return {
    baseURL: use.baseURL!,
    bypass: nombre ? process.env[nombre] : undefined,
    dispositivo: { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, locale, timezoneId },
  };
}

test.describe.serial("driver: mi hoja, recepción y transferencia", () => {
  let d: Rutas;
  let admin: BrowserContext;
  let adminPage: Page;

  test.beforeAll(async ({ browser }) => {
    if (faltan) return;
    admin = await contextoConSesion(browser, await sesionDe(sesionAdmin), destino());
    adminPage = await admin.newPage();
    // Una ruta sin llamadas a la API: solo hace falta el origen para leer la sesión del almacenamiento local.
    await adminPage.goto("/diagnostico");
  });

  test.afterAll(async () => {
    if (d) await limpiarRutas(adminPage, d);
    await admin?.close();
  });

  test("A recibe su bulto y B lo recibe de A por transferencia", async ({ browser }) => {
    test.setTimeout(180_000);
    d = await prepararRutas(adminPage, [repartidorA!, repartidorB!]);
    const [a, b] = d.repartidores as [Rutas["repartidores"][number], Rutas["repartidores"][number]];
    const hoy = fechaBogota(0);
    const hojaA = await crearHojaPorApi(adminPage, { repartidorId: a.repartidorId, fecha: hoy, vehiculoId: a.vehiculoId });
    await crearHojaPorApi(adminPage, { repartidorId: b.repartidorId, fecha: hoy, vehiculoId: b.vehiculoId });
    await asignarPorApi(adminPage, hojaA, d.bultos[0]);
    const codigo = d.c.codigos[0];

    // A: el bulto está por recibir en su ruta; al escribirlo queda recibido (D-02), primero en el teléfono y luego
    // confirmado cuando la cola lo sube (3.2, D-12).
    const sesionA = await entrar(browser, repartidorA!, destino());
    await esperarEstado(sesionA.page, codigo, "Por recibir");
    await escribirCodigo(sesionA.page, codigo);
    await expect(sesionA.page.getByText(new RegExp(`^Recibido \\(por subir\\): ${codigo} · `))).toBeVisible();
    await esperarEstado(sesionA.page, codigo, "Recibido");
    await sesionA.contexto.close();

    // B: el bulto no está en su ruta y lo tiene A; con señal B lo recibe por transferencia (D-03) y aparece en su ruta.
    const sesionB = await entrar(browser, repartidorB!, destino());
    await escribirCodigo(sesionB.page, codigo);
    await expect(sesionB.page.getByText(`Lo tiene ${a.nombre}`)).toBeVisible();
    await sesionB.page.getByRole("button", { name: "Recibir", exact: true }).click();
    await expect(sesionB.page.getByText(/^Recibido: /)).toBeVisible();
    await esperarEstado(sesionB.page, codigo, "Recibido");

    // Sin red la app avisa que lo recibido queda guardado (3.2, D-12).
    await sesionB.contexto.setOffline(true);
    await expect(sesionB.page.getByText("Sin señal. Lo que recibas queda guardado y se sube cuando vuelva la señal.")).toBeVisible();
    await sesionB.contexto.setOffline(false);
    await sesionB.contexto.close();
  });
});
