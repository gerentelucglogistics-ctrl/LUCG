import type { Browser, BrowserContext, Page } from "@playwright/test";
import { request as pwRequest, type APIRequestContext } from "@playwright/test";
import { cookiesDeBypass, expect, test } from "./bypass";
import {
  asignarPorApi,
  crearHojaPorApi,
  credencialesRepartidor,
  fechaBogota,
  limpiarRutas,
  prepararRutas,
  sesionAdmin,
  type Credenciales,
  type Rutas,
} from "./rutas-datos";
import { claveSesion, sesionPorApi } from "./sesion";

// «Mi hoja» del repartidor en el driver (R40; D-01..D-03; plan 03.1-17). local-driver y dev-driver. Por API, con la
// sesión del administrador de e2e: un envío de 2 bultos clasificados, la hoja de HOY de A (obtener-o-crear: la fecha de
// hoy es de este spec, rutas.spec usa hoy + 7) con el bulto 1 asignado y la hoja de hoy de B. A ingresa, ve el bulto en
// «Por recibir», lo escribe y lo ve en «Recibidos» (D-02); B escribe el mismo código, ve «Lo tiene <A>», toca «Recibir» y
// lo ve en sus recibidos (D-03); sin red ve «Necesitas señal para recibir bultos». Ninguna aserción cuenta los totales de
// la hoja: puede traer bultos de corridas anteriores del mismo día. Las sesiones van por API al almacenamiento local
// (nunca por el formulario): las claves no pasan por una acción de página. Sin capturas, trazas ni video.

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

/** Contexto del driver con una sesión de Supabase ya guardada (y la cookie de bypass de Vercel si el proyecto la usa). */
async function contextoConSesion(browser: Browser, sesion: object): Promise<BrowserContext> {
  const info = test.info();
  const baseURL = info.project.use.baseURL!;
  const nombre = info.project.metadata?.bypassEnv as string | undefined;
  const secreto = nombre ? process.env[nombre] : undefined;
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, locale, timezoneId } = info.project.use;
  return browser.newContext({
    viewport,
    userAgent,
    deviceScaleFactor,
    isMobile,
    hasTouch,
    locale,
    timezoneId,
    baseURL,
    storageState: {
      cookies: secreto ? await cookiesDeBypass(baseURL, secreto) : [],
      origins: [
        {
          origin: new URL(baseURL).origin,
          localStorage: [{ name: claveSesion(process.env.E2E_SUPABASE_URL!), value: JSON.stringify(sesion) }],
        },
      ],
    },
  });
}

/** Sesión de Supabase por API en un contexto de peticiones propio, que se cierra enseguida. */
async function sesionDe(obtener: (r: APIRequestContext) => Promise<object>): Promise<object> {
  const r = await pwRequest.newContext();
  try {
    return await obtener(r);
  } finally {
    await r.dispose();
  }
}

/** Página del driver con la sesión del repartidor: entra por /ingreso, que con sesión lleva a «Mi hoja de hoy». */
async function entrar(browser: Browser, cred: Credenciales): Promise<{ contexto: BrowserContext; page: Page }> {
  const contexto = await contextoConSesion(browser, await sesionDe((r) => sesionPorApi(r, cred)));
  const page = await contexto.newPage();
  await page.goto("/ingreso");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible({ timeout: 20_000 });
  return { contexto, page };
}

/** «Escribir código» → código → «Enviar». */
async function escribirCodigo(page: Page, codigo: string) {
  const campo = page.getByLabel("Código de la etiqueta", { exact: true });
  if (!(await campo.isVisible())) await page.getByRole("button", { name: "Escribir código" }).click();
  await campo.fill(codigo);
  await campo.press("Enter");
}

const lista = (page: Page, titulo: "Por recibir" | "Recibidos") => page.getByRole("region", { name: titulo, exact: true });

test.describe.serial("driver: mi hoja, recepción y transferencia", () => {
  let d: Rutas;
  let admin: BrowserContext;
  let adminPage: Page;

  test.beforeAll(async ({ browser }) => {
    if (faltan) return;
    admin = await contextoConSesion(browser, await sesionDe(sesionAdmin));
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

    // A: el bulto está por recibir; al escribirlo queda recibido (D-02).
    const sesionA = await entrar(browser, repartidorA!);
    await expect(lista(sesionA.page, "Por recibir").getByText(new RegExp(`^${codigo} · `))).toBeVisible();
    await escribirCodigo(sesionA.page, codigo);
    await expect(sesionA.page.getByText(/^Recibido: /)).toBeVisible();
    await expect(lista(sesionA.page, "Recibidos").getByText(new RegExp(`^${codigo} · `))).toBeVisible();
    await expect(lista(sesionA.page, "Por recibir").getByText(new RegExp(`^${codigo} · `))).toHaveCount(0);
    await sesionA.contexto.close();

    // B: el bulto lo tiene A; B lo recibe por transferencia (D-03).
    const sesionB = await entrar(browser, repartidorB!);
    await escribirCodigo(sesionB.page, codigo);
    await expect(sesionB.page.getByText(`Lo tiene ${a.nombre}`)).toBeVisible();
    await sesionB.page.getByRole("button", { name: "Recibir", exact: true }).click();
    await expect(sesionB.page.getByText(/^Recibido: /)).toBeVisible();
    await expect(lista(sesionB.page, "Recibidos").getByText(new RegExp(`^${codigo} · `))).toBeVisible();

    // Sin red no se recibe nada.
    await sesionB.contexto.setOffline(true);
    await expect(sesionB.page.getByText("Necesitas señal para recibir bultos")).toBeVisible();
    await sesionB.contexto.setOffline(false);
    await sesionB.contexto.close();
  });
});
