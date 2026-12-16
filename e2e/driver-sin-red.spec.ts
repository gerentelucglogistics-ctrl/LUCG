import { randomUUID } from "node:crypto";
import type { BrowserContext, Page } from "@playwright/test";
import { expect, test } from "./bypass";
import { entrar, escribirCodigo, esperarEstado } from "./driver-sesion";
import {
  abrirAdmin,
  credencialesDelProyecto,
  custodiasDe,
  destino,
  dispositivoDePagina,
  entrarConRuta,
  eventosDelEnvio,
  prepararRutaSinRed,
  vehiculoDeHoja,
  verEnConsola,
  type RutaSinRed,
} from "./driver-sin-red-datos";
import { escribir, hoyBogota } from "./recepcion-datos";
import { limpiarRutas, type Credenciales } from "./rutas-datos";

// Compuerta H3 de la fase 3.2 (D-19): el flujo sin red del repartidor de punta a punta en Chromium (local-driver,
// dev-driver: Pixel 7, repartidor _3) y WebKit (local-driver-webkit, dev-driver-webkit: iPhone 15, repartidor _4). Cada
// prueba prepara por API su envío sintético, la hoja de hoy del repartidor y lo asignado, ingresa (registra el teléfono)
// y corta la red con `context.setOffline`. La API decide qué se acepta (regla 5): la prueba lee los eventos del envío con
// la sesión del administrador. Sin capturas, trazas ni video; ningún token ni correo se imprime (T-3.2-73).

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

const SUBIDA_MS = 45_000;
const RUTA_SYNC = "/api/v1/sync/eventos";

let cred: Credenciales;
let admin: { contexto: BrowserContext; page: Page };
/** Corridas de la prueba en curso: se limpian al final aunque falle (T-3.2-74). */
let corridas: RutaSinRed[] = [];

test.beforeAll(async ({ browser }) => {
  cred = credencialesDelProyecto();
  admin = await abrirAdmin(browser);
});

test.afterEach(async () => {
  for (const r of corridas) await limpiarRutas(admin.page, r);
  corridas = [];
});

test.afterAll(async () => {
  await admin?.contexto.close();
});

async function preparar(bultos: 0 | 1 | 2): Promise<RutaSinRed> {
  const r = await prepararRutaSinRed(admin.page, cred, bultos);
  corridas.push(r);
  return r;
}

const contador = (page: Page, texto: string) => page.getByRole("status").filter({ hasText: new RegExp(`^${texto}$`) });

test("1. recibe 2 bultos sin red y suben una sola vez al volver la red (API y consola)", async ({ browser }) => {
  test.setTimeout(240_000);
  const ruta = await preparar(2);
  const { contexto, page } = await entrarConRuta(browser, cred, ruta);

  await contexto.setOffline(true);
  for (const codigo of ruta.asignados) {
    await escribirCodigo(page, codigo);
    await esperarEstado(page, codigo, "Recibido (por subir)", 10_000);
  }
  await expect(contador(page, "2 por subir")).toBeVisible();

  await contexto.setOffline(false);
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  for (const codigo of ruta.asignados) await esperarEstado(page, codigo, "Recibido");

  // La API: exactamente un CUSTODIA_REPARTIDOR por bulto, con el teléfono y la hoja y el vehículo que puso el servidor.
  const telefono = await dispositivoDePagina(page);
  const vehiculo = await vehiculoDeHoja(admin.page, ruta.hojaId);
  const eventos = await eventosDelEnvio(admin.page, ruta.envioId);
  for (const bultoId of ruta.bultos) {
    const custodias = custodiasDe(eventos, bultoId);
    expect(custodias, "un CUSTODIA_REPARTIDOR por bulto, sin duplicados").toHaveLength(1);
    expect(custodias[0]!.dispositivo_id).toBe(telefono);
    expect(custodias[0]!.payload.hoja_ruta_id).toBe(ruta.hojaId);
    expect(custodias[0]!.payload.vehiculo_id).toBe(vehiculo);
  }
  await contexto.close();

  // La consola: dos CUSTODIA_REPARTIDOR en «Eventos» y cada bulto termina con el repartidor vigente.
  const consola = await verEnConsola(browser, ruta.envioId);
  const tarjetaEventos = consola.page.getByRole("heading", { name: "Eventos", exact: true }).locator("..");
  await expect(tarjetaEventos.getByText("CUSTODIA_REPARTIDOR", { exact: true })).toHaveCount(2);
  const bultos = consola.page.getByTestId("cadena-custodia").getByTestId("cadena-bulto");
  await expect(bultos).toHaveCount(2);
  for (const i of [0, 1]) {
    const tramo = bultos.nth(i).getByTestId("tramo-custodia").last();
    await expect(tramo).toHaveText(/^Repartidor\b/);
    await expect(tramo).toContainText("vigente");
  }
  await consola.contexto.close();
});

test("2. lo recibido sin red sobrevive al cierre de la app y sube una vez", async ({ browser }) => {
  test.setTimeout(240_000);
  const ruta = await preparar(1);
  const codigo = ruta.asignados[0]!;
  const { contexto, page } = await entrarConRuta(browser, cred, ruta);

  await contexto.setOffline(true);
  await escribirCodigo(page, codigo);
  await esperarEstado(page, codigo, "Recibido (por subir)", 10_000);
  await expect(contador(page, "1 por subir")).toBeVisible();

  // Cierre forzado: la página se cierra y se abre otra en el mismo teléfono, todavía sin red (sale del precache).
  await page.close();
  const otra = await contexto.newPage();
  await otra.goto("/");
  await expect(otra.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible({ timeout: 20_000 });
  await expect(contador(otra, "1 por subir")).toBeVisible();
  await esperarEstado(otra, codigo, "Recibido (por subir)", 10_000);

  await contexto.setOffline(false);
  await expect(contador(otra, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  await esperarEstado(otra, codigo, "Recibido");
  expect(custodiasDe(await eventosDelEnvio(admin.page, ruta.envioId), ruta.bultos[0])).toHaveLength(1);
  await contexto.close();
});

test("3. reenviar el lote es idempotente: misma clave → misma respuesta, lote nuevo → duplicado", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const ruta = await preparar(2);
  const { contexto, page } = await entrarConRuta(browser, cred, ruta);

  await contexto.setOffline(true);
  for (const codigo of ruta.asignados) {
    await escribirCodigo(page, codigo);
    await esperarEstado(page, codigo, "Recibido (por subir)", 10_000);
  }
  await expect(contador(page, "2 por subir")).toBeVisible();

  // El lote que sube el teléfono al volver la red, tal cual: cuerpo exacto y cabeceras (claves en minúscula).
  const subida = page.waitForRequest((r) => new URL(r.url()).pathname === RUTA_SYNC && r.method() === "POST", { timeout: SUBIDA_MS });
  await contexto.setOffline(false);
  const req = await subida;
  const respuestaTelefono = await req.response();
  expect(respuestaTelefono?.status()).toBe(200);
  const original = (await respuestaTelefono!.json()) as { items: { id: string; resultado: string; hora_servidor: string }[] };
  expect(original.items.map((i) => i.resultado)).toEqual(["aceptado", "aceptado"]);
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });

  const cuerpo = req.postData()!;
  const lote = req.postDataJSON() as { lote_id: string; items: unknown[] };
  const h = await req.allHeaders();
  // Las mismas cabeceras del teléfono: un ingreso nuevo tendría otro session_id y la API respondería 403.
  const cabeceras = { authorization: h["authorization"]!, "x-dispositivo-id": h["x-dispositivo-id"]!, "content-type": "application/json" };
  expect(h["idempotency-key"]).toBe(lote.lote_id);
  const antes = (await eventosDelEnvio(admin.page, ruta.envioId)).length;

  // (a) Mismo cuerpo y misma clave: la respuesta guardada, idéntica (mismos «aceptado» y hora_servidor).
  const a = await request.post(req.url(), { headers: { ...cabeceras, "idempotency-key": lote.lote_id }, data: cuerpo });
  expect(a.status(), "reenvío con la misma clave").toBe(200);
  expect(await a.json()).toEqual(original);

  // (b) Los mismos ítems en un lote nuevo: todos «duplicado».
  const nuevo = randomUUID();
  const b = await request.post(req.url(), {
    headers: { ...cabeceras, "idempotency-key": nuevo },
    data: JSON.stringify({ ...lote, lote_id: nuevo }),
  });
  expect(b.status(), "los mismos ítems en un lote nuevo").toBe(200);
  const duplicado = (await b.json()) as { items: { resultado: string }[] };
  expect(duplicado.items).toHaveLength(lote.items.length);
  expect(duplicado.items.every((i) => i.resultado === "duplicado")).toBe(true);

  // Ninguno de los dos reenvíos crea eventos.
  const despues = await eventosDelEnvio(admin.page, ruta.envioId);
  expect(despues.length).toBe(antes);
  for (const bultoId of ruta.bultos) expect(custodiasDe(despues, bultoId)).toHaveLength(1);
  await contexto.close();
});

test("4. teléfono revocado con un pendiente: sube lo previo a la revocación y ofrece ingresar de nuevo", async ({ browser }) => {
  test.setTimeout(240_000);
  const ruta = await preparar(1);
  const codigo = ruta.asignados[0]!;
  const { contexto, page } = await entrarConRuta(browser, cred, ruta);

  await contexto.setOffline(true);
  await escribirCodigo(page, codigo);
  await esperarEstado(page, codigo, "Recibido (por subir)", 10_000);
  await expect(contador(page, "1 por subir")).toBeVisible();

  // El coordinador revoca el teléfono mientras el repartidor no tiene señal (D-02); la recepción es anterior.
  await escribir(admin.page, "POST", `/api/v1/repartidores/${ruta.repartidorId}/telefono/revocar`, {
    motivo: "Prueba e2e: teléfono revocado con la cola pendiente",
  });

  await contexto.setOffline(false);
  await expect(page.getByText("Este teléfono fue desactivado por el coordinador.")).toBeVisible({ timeout: SUBIDA_MS });
  await expect(page.getByRole("button", { name: "Ingresar de nuevo", exact: true })).toBeVisible({ timeout: SUBIDA_MS });

  // La API aceptó el pendiente y lo anotó: el teléfono ya estaba revocado al subirlo.
  const custodias = custodiasDe(await eventosDelEnvio(admin.page, ruta.envioId), ruta.bultos[0]);
  expect(custodias).toHaveLength(1);
  expect(custodias[0]!.payload._servidor?.dispositivo_revocado).toBe(true);
  await contexto.close();

  // El usuario queda listo para las siguientes pruebas: ingresar registra de nuevo el teléfono (T-3.2-75).
  const otra = await entrar(browser, cred, destino());
  await otra.contexto.close();
});

test("5. sin red, un código de otro envío que no está en la ruta no se encola", async ({ browser }) => {
  test.setTimeout(240_000);
  const ruta = await preparar(1);
  const otroEnvio = await preparar(0);
  const { contexto, page } = await entrarConRuta(browser, cred, ruta);
  await expect(contador(page, "Todo subido")).toBeVisible();

  await contexto.setOffline(true);
  await escribirCodigo(page, otroEnvio.c.codigos[0]);
  await expect(page.getByText("Este bulto no está en tu hoja. Con señal, actualiza la ruta o pregunta a bodega.")).toBeVisible();
  await expect(contador(page, "Todo subido")).toBeVisible();
  await esperarEstado(page, ruta.asignados[0]!, "Por recibir", 5_000);
  await contexto.setOffline(false);
  await contexto.close();
});

test("6. en iPhone sin instalar solo se ve «Instala la app para trabajar»", async ({ browser, browserName }) => {
  test.skip(browserName !== "webkit", "D-18 exige instalar solo en iPhone: este escenario es de WebKit");
  // Safari sin instalar (sin navigator.standalone) y sin sesión: ni la raíz ni /ingreso muestran el formulario.
  const { dispositivo, baseURL } = destino();
  const contexto = await browser.newContext({ ...dispositivo, baseURL });
  const page = await contexto.newPage();
  for (const ruta of ["/", "/ingreso"]) {
    await page.goto(ruta);
    await expect(page.getByRole("heading", { name: "Instala la app para trabajar", exact: true })).toBeVisible();
    await expect(page.getByLabel("Correo")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Entrar" })).toHaveCount(0);
  }
  await contexto.close();
});

test("7. sin red y con el token vencido sigue en «Mi hoja» y deja recibir", async ({ browser }) => {
  test.setTimeout(240_000);
  const ruta = await preparar(1);
  const codigo = ruta.asignados[0]!;
  const { contexto, page } = await entrarConRuta(browser, cred, ruta);

  // El token dura 1 h: el reloj del teléfono salta 2 h (o 65 min si 2 h cruzan la medianoche de Bogotá y la ruta
  // guardada pasaría a ser de ayer). Sin red la sesión no se puede renovar (D-03): la app no manda al ingreso.
  const ahora = Date.now();
  const hoy = hoyBogota();
  const fechaEn = (ms: number) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date(ms));
  const salto = fechaEn(ahora + 2 * 3_600_000) === hoy ? 2 * 3_600_000 : 65 * 60_000;
  test.skip(fechaEn(ahora + salto) !== hoy, "a menos de 65 min de la medianoche de Bogotá la ruta guardada sería de ayer");

  await contexto.setOffline(true);
  await page.clock.install({ time: ahora });
  await page.clock.setSystemTime(ahora + salto);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("heading", { name: "Iniciar sesión" })).toHaveCount(0);
  await esperarEstado(page, codigo, "Por recibir", 10_000);

  await escribirCodigo(page, codigo);
  await esperarEstado(page, codigo, "Recibido (por subir)", 10_000);
  await expect(contador(page, "1 por subir")).toBeVisible();
  expect(new URL(page.url()).pathname).not.toBe("/ingreso");
  await contexto.close();
});
