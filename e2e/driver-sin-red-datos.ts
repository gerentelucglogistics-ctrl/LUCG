import type { Browser, BrowserContext, Page } from "@playwright/test";
import { expect, test } from "./bypass";
import { apiConSesion } from "./consola";
import { contextoConSesion, entrar, esperarEstado, sesionDe, type DestinoDriver } from "./driver-sesion";
import {
  asignarPorApi,
  crearHojaPorApi,
  credencialesRepartidor,
  fechaBogota,
  prepararRutas,
  sesionAdmin,
  type Credenciales,
  type Rutas,
} from "./rutas-datos";

// Datos y ayudas de la compuerta sin red de 3.2 (D-19, plan 18). Todo por API con la sesión del administrador de e2e:
// envíos sintéticos E2E-RUT con referencias únicas por corrida, la hoja de HOY del repartidor del proyecto
// (obtener-o-crear, D-05) y la asignación de los bultos antes de que el teléfono baje su ruta. Un repartidor por proyecto
// (Pitfall 11): _3 en Chromium y _4 en WebKit, así un proyecto no revoca el teléfono del otro. Ningún token ni correo se
// imprime: los errores solo llevan método, ruta sin ids y estado.

/** Repartidor de e2e del proyecto actual: _4 en los proyectos de WebKit, _3 en los de Chromium. */
export function sufijoDelProyecto(): "_3" | "_4" {
  return test.info().project.name.includes("webkit") ? "_4" : "_3";
}

/** Credenciales del repartidor del proyecto; si faltan variables la prueba se salta con el motivo. */
export function credencialesDelProyecto(): Credenciales {
  const sufijo = sufijoDelProyecto();
  const cred = credencialesRepartidor(sufijo);
  const faltan =
    !cred ||
    !process.env.E2E_USER_ADMIN ||
    !process.env.E2E_PASS_ADMIN ||
    !process.env.E2E_SUPABASE_URL ||
    !process.env.E2E_SUPABASE_PUBLISHABLE_KEY ||
    !process.env.BASE_URL_API;
  test.skip(
    faltan,
    `faltan E2E_USER_REPARTIDOR${sufijo}/E2E_PASS_REPARTIDOR${sufijo}, E2E_USER_ADMIN/E2E_PASS_ADMIN, E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY o BASE_URL_API`,
  );
  return cred!;
}

/** El driver del proyecto: su baseURL, su bypass de Vercel y su perfil de teléfono (Pixel 7 o iPhone 15). */
export function destino(): DestinoDriver {
  const { use, metadata } = test.info().project;
  const nombre = metadata?.bypassEnv as string | undefined;
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, locale, timezoneId } = use;
  return {
    baseURL: use.baseURL!,
    bypass: nombre ? process.env[nombre] : undefined,
    dispositivo: { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch, locale, timezoneId },
  };
}

/** Página del administrador en el origen del driver (solo para leer su sesión del almacenamiento local). */
export async function abrirAdmin(browser: Browser): Promise<{ contexto: BrowserContext; page: Page }> {
  const contexto = await contextoConSesion(browser, await sesionDe(sesionAdmin), destino());
  const page = await contexto.newPage();
  // Una ruta sin llamadas a la API: solo hace falta el origen para leer la sesión del almacenamiento local.
  await page.goto("/diagnostico");
  return { contexto, page };
}

/** Datos de una prueba: el envío de 2 bultos de la corrida, la hoja de hoy del repartidor y lo asignado. */
export type RutaSinRed = Rutas & {
  hojaId: string;
  repartidorId: string;
  /** Los códigos asignados a la hoja, en el orden pedido. */
  asignados: string[];
};

/**
 * Prepara la ruta de una prueba: un envío sintético de 2 bultos (referencias únicas por corrida), la ficha y un vehículo
 * del repartidor del proyecto, la hoja de HOY (obtener-o-crear) y la asignación de los primeros `bultos` (0, 1 o 2) del
 * envío. Se llama ANTES de `entrarConRuta`: el teléfono baja la ruta al ingresar.
 */
export async function prepararRutaSinRed(admin: Page, cred: Credenciales, bultos: 0 | 1 | 2): Promise<RutaSinRed> {
  const d = await prepararRutas(admin, [cred], [`E2E Sin Red ${sufijoDelProyecto().slice(1)}`]);
  const r = d.repartidores[0]!;
  const hojaId = await crearHojaPorApi(admin, { repartidorId: r.repartidorId, fecha: fechaBogota(0), vehiculoId: r.vehiculoId });
  for (const bultoId of d.bultos.slice(0, bultos)) await asignarPorApi(admin, hojaId, bultoId);
  test.info().annotations.push({ type: "envio", description: d.envioId }, { type: "hoja", description: hojaId });
  return { ...d, hojaId, repartidorId: r.repartidorId, asignados: d.c.codigos.slice(0, bultos) };
}

/**
 * Espera a que el service worker controle la página (precache listo) antes de cortar la red: en WebKit el registro de
 * `sw.js` puede caerse con la segunda navegación de `entrar()` (plan 17), así que se recarga una vez si hace falta.
 */
export async function esperarServiceWorker(page: Page): Promise<void> {
  const controlada = () => page.evaluate(() => navigator.serviceWorker.controller !== null);
  for (let intento = 0; intento < 3 && !(await controlada()); intento++) {
    await page.evaluate(() =>
      Promise.race([navigator.serviceWorker.ready.then(() => true), new Promise((ok) => setTimeout(() => ok(false), 10_000))]),
    );
    if (!(await controlada())) {
      await page.reload();
      await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible({ timeout: 20_000 });
    }
  }
  expect(await controlada(), "el service worker controla la página antes de cortar la red").toBe(true);
}

/**
 * Ingresa el repartidor (registra el teléfono si hace falta), espera que la ruta descargada muestre los bultos
 * asignados «Por recibir» y que el service worker controle la página. Lista para `setOffline(true)`.
 */
export async function entrarConRuta(browser: Browser, cred: Credenciales, ruta: RutaSinRed) {
  const sesion = await entrar(browser, cred, destino());
  for (const codigo of ruta.asignados) await esperarEstado(sesion.page, codigo, "Por recibir");
  await esperarServiceWorker(sesion.page);
  return sesion;
}

/** Id del teléfono simulado (lo fija `contextoConSesion`). */
export const dispositivoDePagina = (page: Page) => page.evaluate(() => localStorage.getItem("lucg.dispositivo_id"));

export type EventoEnvio = {
  id: string;
  tipo: string;
  bulto_id: string | null;
  dispositivo_id: string | null;
  payload: Record<string, unknown> & { _servidor?: Record<string, unknown> };
};

/** Eventos del envío leídos por la API con la sesión del administrador (vista interna, con `_servidor`). */
export async function eventosDelEnvio(admin: Page, envioId: string): Promise<EventoEnvio[]> {
  return (await apiConSesion<{ eventos: EventoEnvio[] }>(admin, "GET", `/api/v1/envios/${envioId}`)).eventos;
}

/** Recepciones del repartidor (CUSTODIA_REPARTIDOR) de un bulto. */
export const custodiasDe = (eventos: EventoEnvio[], bultoId: string) =>
  eventos.filter((e) => e.tipo === "CUSTODIA_REPARTIDOR" && e.bulto_id === bultoId);

/** Vehículo de la hoja (lo pone el servidor en el evento: R34). */
export async function vehiculoDeHoja(admin: Page, hojaId: string): Promise<string> {
  return (await apiConSesion<{ vehiculo_id: string }>(admin, "GET", `/api/v1/hojas-ruta/${hojaId}`)).vehiculo_id;
}

/**
 * Abre la consola (BASE_URL_WEB, otro origen que el driver) con la sesión del administrador en un contexto nuevo, en
 * `/consola/envios/{envioId}`, con la tarjeta «Eventos» y la `cadena-custodia` visibles. Quien llama cierra el contexto.
 */
export async function verEnConsola(browser: Browser, envioId: string): Promise<{ contexto: BrowserContext; page: Page }> {
  const web = process.env.BASE_URL_WEB ?? "http://localhost:5173";
  const contexto = await contextoConSesion(browser, await sesionDe(sesionAdmin), {
    baseURL: web,
    bypass: process.env.VERCEL_BYPASS_WEB,
  });
  const page = await contexto.newPage();
  await page.goto(`${web}/consola/envios/${envioId}`);
  await expect(page.getByRole("heading", { name: "Eventos", exact: true })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("cadena-custodia")).toBeVisible({ timeout: 20_000 });
  return { contexto, page };
}
