import { randomUUID } from "node:crypto";
import type { BrowserContext, Locator, Page, Request } from "@playwright/test";
import { expect, test } from "./bypass";
import {
  credencialesEntrega,
  entregasDelEnvio,
  estadoDelEnvio,
  fotoSintetica,
  hojaPorApi,
  limpiarEntrega,
  prepararEntregaSinRed,
  registrarSalida,
  simularHojaAbierta,
} from "./driver-entrega-datos";
import { escribirCodigo, esperarEstado, tocar } from "./driver-sesion";
import { abrirAdmin, entrarConRuta, eventosDelEnvio, type RutaSinRed } from "./driver-sin-red-datos";
import type { Credenciales } from "./rutas-datos";

// Compuerta de entrega de la fase 3.3 (R42, R45, D-01, D-02, D-05, D-08, D-20): el repartidor inicia la ruta y entrega
// sin red en Chromium (local-driver, dev-driver: Pixel 7, repartidor _5) y WebKit (local-driver-webkit,
// dev-driver-webkit: iPhone 15, repartidor _6). Las pruebas van en serie sobre una misma corrida: (1) con la hoja
// ABIERTA no se puede iniciar; (2) con la salida registrada, sin red, inicia la ruta y entrega 1 de 2 bultos con foto,
// firma y GPS, y al volver la señal todo sube una vez; (3) entrega el bulto restante. La API decide (regla 5): la prueba
// lee eventos, estado y pruebas de entrega con la sesión del administrador. Sin capturas, trazas ni video (T-3.3-67).

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

const SUBIDA_MS = 60_000;
const RUTA_SYNC = "/api/v1/sync/eventos";
const GPS = { latitude: 7.8839, longitude: -76.6273, accuracy: 12 };
const DOCUMENTO = "10203040";

let cred: Credenciales;
let admin: { contexto: BrowserContext; page: Page };
let ruta: RutaSinRed | undefined;
let telefono: { contexto: BrowserContext; page: Page } | undefined;

test.beforeAll(async ({ browser }) => {
  cred = credencialesEntrega();
  admin = await abrirAdmin(browser);
});

test.afterAll(async () => {
  await telefono?.contexto.close();
  if (ruta) await limpiarEntrega(admin.page, ruta);
  await admin?.contexto.close();
});

const contador = (page: Page, texto: string) => page.getByRole("status").filter({ hasText: new RegExp(`^${texto}$`) });
const botonIniciar = (page: Page) => page.getByRole("button", { name: /^Iniciar ruta/ });
const actualizar = (page: Page) => tocar(page, page.getByRole("button", { name: "Actualizar", exact: true }));

/** Abre la parada del envío desde «Mi hoja» y toca «Entregar». */
async function abrirEntrega(page: Page, envioId: string) {
  await tocar(page, page.locator(`a[href="/parada/${envioId}"]`));
  await tocar(page, page.getByRole("link", { name: "Entregar", exact: true }));
  await expect(page.getByRole("heading", { name: "Entregar", exact: true })).toBeVisible();
}

/** Puntos del trazo de firma, en coordenadas de la ventana, dentro de la `caja` del lienzo. */
function trazo(caja: { x: number; y: number; height: number }) {
  const y = caja.y + caja.height / 2;
  const puntos = [{ x: caja.x + 20, y }];
  for (const dx of [60, 100, 140, 180, 220]) {
    const previo = puntos[puntos.length - 1]!;
    const destino = { x: caja.x + dx, y: y + (dx % 80) - 20 };
    for (let i = 1; i <= 4; i++) puntos.push({ x: previo.x + ((destino.x - previo.x) * i) / 4, y: previo.y + ((destino.y - previo.y) * i) / 4 });
  }
  return puntos;
}

/**
 * Firma con un trazo. En Chromium, con el ratón. En WebKit, con el dedo: eventos de puntero `touch` sobre el lienzo,
 * como los entrega Safari en el iPhone. `page.mouse` de WebKit en macOS no es confiable: según la pantalla del equipo
 * entrega coordenadas fuera de la página (clientX negativo) y el trazo no toca el lienzo.
 */
async function firmar(page: Page, lienzo: Locator) {
  await lienzo.scrollIntoViewIfNeeded();
  const puntos = trazo((await lienzo.boundingBox())!);
  const primero = puntos[0]!;
  const ultimo = puntos[puntos.length - 1]!;
  if (page.context().browser()?.browserType().name() !== "webkit") {
    await page.mouse.move(primero.x, primero.y);
    await page.mouse.down();
    for (const p of puntos.slice(1)) await page.mouse.move(p.x, p.y);
    await page.mouse.up();
    return;
  }
  const dedo = { pointerId: 1, pointerType: "touch", isPrimary: true, bubbles: true, cancelable: true };
  await lienzo.dispatchEvent("pointerdown", { ...dedo, button: 0, buttons: 1, clientX: primero.x, clientY: primero.y });
  for (const p of puntos.slice(1)) {
    await page.waitForTimeout(20); // SignaturePad agrupa los movimientos cada 16 ms
    await lienzo.dispatchEvent("pointermove", { ...dedo, button: -1, buttons: 1, clientX: p.x, clientY: p.y });
  }
  await lienzo.dispatchEvent("pointerup", { ...dedo, button: 0, buttons: 0, clientX: ultimo.x, clientY: ultimo.y });
}

/** Píxeles con tinta en el lienzo de firma. */
const tintaDelLienzo = (lienzo: Locator) =>
  lienzo.evaluate((c: HTMLCanvasElement) => {
    const datos = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 3; i < datos.length; i += 4) if (datos[i]) n++;
    return n;
  });

/** Receptor, documento, una foto tras la guía, firma y guardar. La ubicación la da `context.setGeolocation`. */
async function completarEntrega(page: Page, nombre: string) {
  await tocar(page, page.getByRole("radiogroup", { name: "¿Quién recibe?" }).getByRole("radio").first());
  await page.getByLabel("Nombre de quien recibe", { exact: true }).fill(nombre);
  await tocar(page, page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }));
  await page.getByLabel("Número de documento", { exact: true }).fill(DOCUMENTO);

  // Foto: la guía previa (D-11) y la cámara, que en la prueba es el selector de archivos.
  await tocar(page, page.getByRole("button", { name: "Tomar foto", exact: true }));
  await expect(page.getByText("Fotografía el bulto y la puerta. Sin rostros ni documentos.")).toBeVisible();
  const camara = page.waitForEvent("filechooser");
  await tocar(page, page.getByRole("button", { name: "Entendido, tomar foto", exact: true }));
  await (await camara).setFiles(fotoSintetica());
  await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });

  // Firma: un trazo sobre el lienzo (la cuenta de la corrida la exige) que tiene que dejar tinta.
  const lienzo = page.getByRole("heading", { name: "Firma", exact: true }).locator("xpath=..").locator("canvas");
  await firmar(page, lienzo);
  await expect.poll(() => tintaDelLienzo(lienzo), { message: "el trazo no dejó tinta en el lienzo de firma" }).toBeGreaterThan(0);

  await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 10_000 });
  await tocar(page, page.getByRole("button", { name: "Guardar entrega", exact: true }));
  await expect(page.getByText("Entregada · por subir", { exact: true })).toBeVisible({ timeout: 15_000 });
  await tocar(page, page.getByRole("link", { name: "Volver a «Mi hoja»" }));
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible();
}

const deTipo = (eventos: { tipo: string; bulto_id: string | null }[], tipo: string) => eventos.filter((e) => e.tipo === tipo);

test("1. con la hoja ABIERTA, «Iniciar ruta» avisa que la salida no ha llegado y no bloquea (WR-03)", async ({ browser }) => {
  test.setTimeout(240_000);
  ruta = await prepararEntregaSinRed(admin.page, cred);
  telefono = await entrarConRuta(browser, cred, ruta);
  const { page, contexto } = telefono;

  // Recibe los 2 bultos con señal: la salida exige bultos en poder del repartidor.
  for (const codigo of ruta.asignados) {
    await escribirCodigo(page, codigo);
    await esperarEstado(page, codigo, "Recibido");
  }

  // La hoja es una por repartidor y día (D-05): solo la primera corrida del día la ve ABIERTA de verdad.
  const abierta = (await hojaPorApi(admin.page, ruta.hojaId)).estado === "ABIERTA";
  test.info().annotations.push({ type: "hoja", description: abierta ? "ABIERTA real" : "ABIERTA simulada (salida ya registrada hoy)" });
  if (!abierta) await simularHojaAbierta(contexto, page);

  // WR-03: la copia del teléfono puede ser vieja; el botón avisa y el servidor decide (HOJA_SIN_SALIDA).
  await expect(botonIniciar(page)).toBeEnabled({ timeout: 20_000 });
  await expect(
    page.getByText("Tu teléfono aún no tiene la salida de bodega. Si ya saliste, inicia igual: se confirma al tener señal.", { exact: true }),
  ).toBeVisible();
  await contexto.setOffline(false);
});

test("2. sin red inicia la ruta y entrega 1 de 2 bultos; con red todo sube una vez (A2, evidencias, 0 duplicados)", async ({ request }) => {
  test.setTimeout(300_000);
  const r = ruta!;
  const { page, contexto } = telefono!;

  await registrarSalida(admin.page, r.hojaId);
  await actualizar(page);
  await expect(botonIniciar(page)).toBeEnabled({ timeout: 20_000 });
  await contexto.setGeolocation(GPS);

  await contexto.setOffline(true);
  await tocar(page, botonIniciar(page));
  for (const codigo of r.asignados) await esperarEstado(page, codigo, "En ruta · por subir", 10_000);

  await abrirEntrega(page, r.envioId);
  // Entrega parcial: se desmarca el segundo bulto.
  await tocar(page, page.getByRole("checkbox", { name: new RegExp(`^${r.asignados[1]} · bulto`) }));
  await expect(page.getByText("Entrega parcial: 1 de 2 bultos. Los demás siguen contigo.")).toBeVisible();
  await completarEntrega(page, "Receptor Prueba Parcial");
  await esperarEstado(page, r.asignados[0]!, "Entregado · por subir", 10_000);
  await esperarEstado(page, r.asignados[1]!, "En ruta · por subir", 10_000);

  // Vuelve la señal: se guardan los lotes que sube el teléfono para reenviarlos después.
  const lotes: Request[] = [];
  const alPedir = (req: Request) => {
    if (new URL(req.url()).pathname === RUTA_SYNC && req.method() === "POST") lotes.push(req);
  };
  page.on("request", alPedir);
  await contexto.setOffline(false);
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  page.off("request", alPedir);

  // La API: un RUTA_INICIADA por bulto y un INTENTO_EXITOSO, una sola vez; el envío queda ENTREGADO_PARCIAL (A2).
  const eventos = await eventosDelEnvio(admin.page, r.envioId);
  const iniciadas = deTipo(eventos, "RUTA_INICIADA");
  expect(iniciadas, "un RUTA_INICIADA por bulto").toHaveLength(2);
  expect(new Set(iniciadas.map((e) => e.bulto_id))).toEqual(new Set(r.bultos));
  expect(deTipo(eventos, "INTENTO_EXITOSO"), "un INTENTO_EXITOSO").toHaveLength(1);
  expect(await estadoDelEnvio(admin.page, r.envioId)).toBe("ENTREGADO_PARCIAL");

  // La prueba de entrega: el bulto entregado, la foto y la firma subidas y el documento enmascarado.
  const entregas = await entregasDelEnvio(admin.page, r.envioId);
  expect(entregas).toHaveLength(1);
  const [entrega] = entregas;
  expect(entrega!.bultos).toEqual([r.bultos[0]]);
  expect(entrega!.receptor_tipo).toBe("DESTINATARIO");
  expect(entrega!.evidencias_pendientes, "evidencias por subir").toBe(0);
  expect(entrega!.evidencias.map((e) => e.clase).sort()).toEqual(["FIRMA", "FOTO"]);
  expect(entrega!.evidencias.every((e) => e.subida)).toBe(true);
  expect(entrega!.documento).toMatch(/^CC •+3040$/);
  expect(entrega!.documento).not.toContain(DOCUMENTO);

  // Reenviar cada lote con otra clave: todos los ítems «duplicado» y ningún evento nuevo (D-08).
  expect(lotes.length, "el teléfono subió al menos un lote").toBeGreaterThan(0);
  for (const req of lotes) {
    const lote = req.postDataJSON() as { lote_id: string; items: unknown[] };
    const h = await req.allHeaders();
    const nuevo = randomUUID();
    const respuesta = await request.post(req.url(), {
      headers: {
        authorization: h["authorization"]!,
        "x-dispositivo-id": h["x-dispositivo-id"]!,
        "content-type": "application/json",
        "idempotency-key": nuevo,
      },
      data: JSON.stringify({ ...lote, lote_id: nuevo }),
    });
    expect(respuesta.status(), "reenvío del lote").toBe(200);
    const items = ((await respuesta.json()) as { items: { resultado: string }[] }).items;
    expect(items).toHaveLength(lote.items.length);
    expect(items.every((i) => i.resultado === "duplicado"), "todos los ítems reenviados son duplicado").toBe(true);
  }
  expect((await eventosDelEnvio(admin.page, r.envioId)).length, "0 duplicados").toBe(eventos.length);
});

test("3. la segunda entrega del bulto restante deja el envío ENTREGADO", async () => {
  test.setTimeout(240_000);
  const r = ruta!;
  const { page } = telefono!;

  await abrirEntrega(page, r.envioId);
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await completarEntrega(page, "Receptor Prueba Final");
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  await esperarEstado(page, r.asignados[1]!, "Entregado");

  await expect.poll(() => estadoDelEnvio(admin.page, r.envioId), { timeout: 20_000 }).toBe("ENTREGADO");
  const eventos = await eventosDelEnvio(admin.page, r.envioId);
  expect(deTipo(eventos, "INTENTO_EXITOSO")).toHaveLength(2);
  expect(deTipo(eventos, "RUTA_INICIADA")).toHaveLength(2);
  const entregas = await entregasDelEnvio(admin.page, r.envioId);
  expect(entregas).toHaveLength(2);
  expect(entregas.every((e) => e.evidencias_pendientes === 0)).toBe(true);
  expect(entregas.flatMap((e) => e.bultos).sort()).toEqual([...r.bultos].sort());
});
