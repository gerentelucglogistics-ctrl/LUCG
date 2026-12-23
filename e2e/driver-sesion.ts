import { createHash, randomUUID } from "node:crypto";
import { request as pwRequest, type APIRequestContext, type Browser, type BrowserContext, type BrowserContextOptions, type Locator, type Page } from "@playwright/test";
import { cookiesDeBypass, expect } from "./bypass";
import type { Credenciales } from "./rutas-datos";
import { claveSesion, sesionPorApi } from "./sesion";

// Sesiones del driver para specs de varios repartidores (driver-hoja, compuerta 3.1, driver-sin-red de 3.2). Las sesiones
// van por API al almacenamiento local, nunca por el formulario: las claves no pasan por una acción de página ni quedan en
// el reporte. Desde 3.2 la sesión es por dispositivo (ADR-030): cada usuario usa un id de teléfono estable y lo registra.

/** Dónde corre el driver: su origen, el secreto de bypass de Vercel (si lo hay) y el perfil del teléfono. */
export type DestinoDriver = { baseURL: string; bypass?: string; dispositivo?: BrowserContextOptions };

/** Opciones del teléfono simulado. `instalada: false` deja WebKit como Safari sin instalar (pantalla de instalación). */
export type OpcionesDriver = { instalada?: boolean };

/**
 * Id de dispositivo estable por usuario (con forma de UUID v5): la misma corrida y las siguientes usan el mismo
 * «teléfono», así registrar de nuevo no revoca otro. Se deriva del id del usuario de la sesión, nunca del correo ni se
 * imprime. Sin usuario (sesión rara), uno al azar.
 */
export function dispositivoDe(sesion: object): string {
  const usuario = (sesion as { user?: { id?: string } }).user?.id ?? randomUUID();
  const h = createHash("sha256").update(`lucg-e2e-dispositivo:${usuario}`).digest("hex");
  const variante = ((parseInt(h[16]!, 16) & 0x3) | 0x8).toString(16);
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-5${h.slice(13, 16)}-${variante}${h.slice(17, 20)}-${h.slice(20, 32)}`;
}

/**
 * Contexto del driver con una sesión de Supabase ya guardada, el `lucg.dispositivo_id` estable del usuario y la cookie
 * de bypass de Vercel si hay secreto. En WebKit (perfil de iPhone) la app exige estar instalada (D-18): salvo
 * `instalada: false`, se simula la app de inicio con `navigator.standalone = true` (Pitfall 3).
 */
export async function contextoConSesion(
  browser: Browser,
  sesion: object,
  d: DestinoDriver,
  opciones: OpcionesDriver = {},
): Promise<BrowserContext> {
  const contexto = await browser.newContext({
    ...d.dispositivo,
    baseURL: d.baseURL,
    storageState: {
      cookies: d.bypass ? await cookiesDeBypass(d.baseURL, d.bypass) : [],
      origins: [
        {
          origin: new URL(d.baseURL).origin,
          localStorage: [
            { name: claveSesion(process.env.E2E_SUPABASE_URL!), value: JSON.stringify(sesion) },
            { name: "lucg.dispositivo_id", value: dispositivoDe(sesion) },
          ],
        },
      ],
    },
  });
  if (browser.browserType().name() === "webkit" && opciones.instalada !== false) {
    await contexto.addInitScript(() => Object.defineProperty(navigator, "standalone", { get: () => true }));
  }
  return contexto;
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

/**
 * Toque en el teléfono simulado. En WebKit con el perfil de iPhone el clic de Playwright cae sobre <html> («intercepts
 * pointer events») y nunca llega al botón; el toque (`tap`, el perfil trae pantalla táctil) sí. En Chromium, clic.
 */
export async function tocar(page: Page, objetivo: Locator): Promise<void> {
  if (esWebKit(page)) await objetivo.tap();
  else await objetivo.click();
}

/**
 * Contextos persistentes de WebKit (`launchPersistentContext`, compuerta H3 con teléfonos emulados): su `browser()` es
 * null, así que quien los abre los anota aquí para que `tocar` y `firmar` sigan usando el dedo y no `page.mouse`.
 */
export const contextosWebKit = new WeakSet<BrowserContext>();

/** ¿La página corre en WebKit (perfil de iPhone)? También para contextos persistentes anotados en `contextosWebKit`. */
export const esWebKit = (page: Page) =>
  page.context().browser()?.browserType().name() === "webkit" || contextosWebKit.has(page.context());

/**
 * Página del driver con la sesión del repartidor: entra por /ingreso, que con sesión lleva a la raíz. Si el teléfono no
 * está registrado (D-01), toca «Registrar este teléfono» (sin autorización publicada no hay casilla) y espera «Mi hoja
 * de hoy», que se dibuja desde la ruta descargada al teléfono.
 */
export async function entrar(
  browser: Browser,
  cred: Credenciales,
  d: DestinoDriver,
  opciones: OpcionesDriver = {},
): Promise<{ contexto: BrowserContext; page: Page }> {
  const contexto = await contextoConSesion(browser, await sesionDe((r) => sesionPorApi(r, cred)), d, opciones);
  const page = await contexto.newPage();
  await page.goto("/ingreso");
  await page.goto("/");
  const titulo = page.getByRole("heading", { name: "Mi hoja de hoy" });
  const registrar = page.getByRole("button", { name: "Registrar este teléfono", exact: true });
  await expect(titulo.or(registrar)).toBeVisible({ timeout: 20_000 });
  if (await registrar.isVisible()) await tocar(page, registrar);
  await expect(titulo).toBeVisible({ timeout: 20_000 });
  return { contexto, page };
}

/** «Escribir código» → código → «Enviar». */
export async function escribirCodigo(page: Page, codigo: string) {
  const campo = page.getByLabel("Código de la etiqueta", { exact: true });
  if (!(await campo.isVisible())) await tocar(page, page.getByRole("button", { name: "Escribir código" }));
  await campo.fill(codigo);
  await campo.press("Enter");
}

/** Estado local de un bulto en las paradas de «Mi hoja» (3.2, D-12; en ruta y entregado desde 3.3; novedad y reprogramado desde 3.4): en la cola o confirmado. */
export type EstadoBulto =
  | "Por recibir"
  | "Recibido (por subir)"
  | "Recibido"
  | "En ruta · por subir"
  | "En ruta"
  | "Novedad · por subir"
  | "Con novedad"
  | "Reprogramado"
  | "Entregado · por subir"
  | "Entregado";

/**
 * Fila del bulto en las paradas de «Mi hoja» (la ruta descargada al teléfono): «<código> · bulto N de M» y su estado.
 * El ancla al inicio deja fuera la tarjeta de la parada, que empieza por el destinatario.
 */
export const filaBulto = (page: Page, codigo: string) =>
  page.getByRole("listitem").filter({ hasText: new RegExp(`^${codigo.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")} · bulto `) });

/**
 * Espera el estado del bulto en «Mi hoja». «Recibido» llega cuando la cola sube la recepción o la ruta se baja de nuevo
 * (tras una transferencia), así que la espera es más larga que la de una aserción normal.
 */
export async function esperarEstado(page: Page, codigo: string, estado: EstadoBulto, timeout = 30_000) {
  await expect(filaBulto(page, codigo).getByText(estado, { exact: true })).toBeVisible({ timeout });
}
