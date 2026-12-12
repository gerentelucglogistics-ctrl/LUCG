import { request as pwRequest, type APIRequestContext, type Browser, type BrowserContext, type BrowserContextOptions, type Page } from "@playwright/test";
import { cookiesDeBypass, expect } from "./bypass";
import type { Credenciales } from "./rutas-datos";
import { claveSesion, sesionPorApi } from "./sesion";

// Sesiones del driver para specs de varios repartidores (driver-hoja, compuerta 3.1). Las sesiones van por API al
// almacenamiento local, nunca por el formulario: las claves no pasan por una acción de página ni quedan en el reporte.

/** Dónde corre el driver: su origen, el secreto de bypass de Vercel (si lo hay) y el perfil del teléfono. */
export type DestinoDriver = { baseURL: string; bypass?: string; dispositivo?: BrowserContextOptions };

/** Contexto del driver con una sesión de Supabase ya guardada (y la cookie de bypass de Vercel si hay secreto). */
export async function contextoConSesion(browser: Browser, sesion: object, d: DestinoDriver): Promise<BrowserContext> {
  return browser.newContext({
    ...d.dispositivo,
    baseURL: d.baseURL,
    storageState: {
      cookies: d.bypass ? await cookiesDeBypass(d.baseURL, d.bypass) : [],
      origins: [
        {
          origin: new URL(d.baseURL).origin,
          localStorage: [{ name: claveSesion(process.env.E2E_SUPABASE_URL!), value: JSON.stringify(sesion) }],
        },
      ],
    },
  });
}

/** Sesión de Supabase por API en un contexto de peticiones propio, que se cierra enseguida. */
export async function sesionDe(obtener: (r: APIRequestContext) => Promise<object>): Promise<object> {
  const r = await pwRequest.newContext();
  try {
    return await obtener(r);
  } finally {
    await r.dispose();
  }
}

/** Página del driver con la sesión del repartidor: entra por /ingreso, que con sesión lleva a «Mi hoja de hoy». */
export async function entrar(
  browser: Browser,
  cred: Credenciales,
  d: DestinoDriver,
): Promise<{ contexto: BrowserContext; page: Page }> {
  const contexto = await contextoConSesion(browser, await sesionDe((r) => sesionPorApi(r, cred)), d);
  const page = await contexto.newPage();
  await page.goto("/ingreso");
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible({ timeout: 20_000 });
  return { contexto, page };
}

/** «Escribir código» → código → «Enviar». */
export async function escribirCodigo(page: Page, codigo: string) {
  const campo = page.getByLabel("Código de la etiqueta", { exact: true });
  if (!(await campo.isVisible())) await page.getByRole("button", { name: "Escribir código" }).click();
  await campo.fill(codigo);
  await campo.press("Enter");
}

/** Lista de «Mi hoja» por su título. */
export const lista = (page: Page, titulo: "Por recibir" | "Recibidos") =>
  page.getByRole("region", { name: titulo, exact: true });
