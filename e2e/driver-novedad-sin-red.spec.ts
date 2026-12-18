import { randomUUID } from "node:crypto";
import type { BrowserContext, Page, Request } from "@playwright/test";
import { expect, test } from "./bypass";
import { entregasDelEnvio, estadoDelEnvio, fotoSintetica, limpiarEntrega, registrarSalida } from "./driver-entrega-datos";
import { credencialesNovedad, estadosDeBultos, itemsEnCola, novedadesDelEnvio, prepararNovedadSinRed } from "./driver-novedad-datos";
import { escribirCodigo, esperarEstado, tocar } from "./driver-sesion";
import { abrirAdmin, entrarConRuta, eventosDelEnvio, type RutaSinRed } from "./driver-sin-red-datos";
import { fechaBogota, type Credenciales } from "./rutas-datos";

// Compuerta de novedad de la fase 3.4 (R43, R44, D-01, D-02, D-03, D-08): el repartidor reporta sin red que no pudo
// entregar, con foto y fecha acordada, en Chromium (local-driver, dev-driver: Pixel 7, repartidor _7) y WebKit
// (local-driver-webkit, dev-driver-webkit: iPhone 15, repartidor _8). Las pruebas van en serie sobre una misma corrida
// (envío de 1 bulto en una cuenta E2E-NOV propia): (1) sin red, la causa OTRO sin observación muestra el error junto al
// campo y no encola nada; (2) sin red, AUSENTE con foto, ubicación y «Acordé otra fecha» (mañana); con red sube una vez
// (INTENTO_FALLIDO y REPROGRAMADO), la foto queda subida y reenviar los lotes no crea eventos; (3) segunda visita del
// mismo día: «Entregar» deja el envío ENTREGADO con el INTENTO_FALLIDO en el historial (D-03). La API decide (regla 5).
// Sin capturas, trazas ni video (T-3.4-63). En WebKit los toques van con `tap` (`tocar`), nunca con `page.mouse`.

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

const SUBIDA_MS = 60_000;
const RUTA_SYNC = "/api/v1/sync/eventos";
const GPS = { latitude: 7.8839, longitude: -76.6273, accuracy: 12 };

let cred: Credenciales;
let admin: { contexto: BrowserContext; page: Page };
let ruta: RutaSinRed | undefined;
let telefono: { contexto: BrowserContext; page: Page } | undefined;

test.beforeAll(async ({ browser }) => {
  cred = credencialesNovedad();
  admin = await abrirAdmin(browser);
});

// Limpieza al final de la serie (como driver-entrega-sin-red): las tres pruebas comparten la corrida y el teléfono.
test.afterAll(async () => {
  await telefono?.contexto.close();
  if (ruta) await limpiarEntrega(admin.page, ruta);
  await admin?.contexto.close();
});

const contador = (page: Page, texto: string) => page.getByRole("status").filter({ hasText: new RegExp(`^${texto}$`) });
const botonIniciar = (page: Page) => page.getByRole("button", { name: /^Iniciar ruta/ });
const actualizar = (page: Page) => tocar(page, page.getByRole("button", { name: "Actualizar", exact: true }));
const causa = (page: Page, nombre: RegExp) => page.getByRole("radiogroup", { name: "¿Por qué no se entregó?" }).getByRole("radio", { name: nombre });
const deTipo = <E extends { tipo: string }>(eventos: E[], tipo: string) => eventos.filter((e) => e.tipo === tipo);

/** Abre la parada del envío desde «Mi hoja» y toca `accion` («Entregar» o «Reportar novedad»). */
async function abrirDesdeParada(page: Page, envioId: string, accion: "Entregar" | "Reportar novedad") {
  await tocar(page, page.locator(`a[href="/parada/${envioId}"]`));
  await tocar(page, page.getByRole("link", { name: accion, exact: true }));
  await expect(page.getByRole("heading", { name: accion, exact: true })).toBeVisible();
}

/** Vuelve a «Mi hoja» desde la parada (flecha de la cabecera). */
async function volverAMiHoja(page: Page) {
  await tocar(page, page.getByRole("link", { name: "Volver a «Mi hoja»" }));
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible();
}

test("1. sin red, la causa OTRO sin observación muestra el error junto al campo y no encola la novedad (D-02)", async ({ browser }) => {
  test.setTimeout(300_000);
  ruta = await prepararNovedadSinRed(admin.page, cred);
  telefono = await entrarConRuta(browser, cred, ruta);
  const { page, contexto } = telefono;
  const codigo = ruta.asignados[0]!;

  // Recibe el bulto con señal y bodega registra la salida (la hoja puede venir EN_CURSO de una corrida anterior de hoy).
  await escribirCodigo(page, codigo);
  await esperarEstado(page, codigo, "Recibido");
  await registrarSalida(admin.page, ruta.hojaId);
  await actualizar(page);
  await expect(botonIniciar(page)).toBeEnabled({ timeout: 20_000 });
  await contexto.setGeolocation(GPS);

  // Sin red: inicia la ruta y abre «Reportar novedad».
  await contexto.setOffline(true);
  await tocar(page, botonIniciar(page));
  await esperarEstado(page, codigo, "En ruta · por subir", 10_000);
  await abrirDesdeParada(page, ruta.envioId, "Reportar novedad");

  await tocar(page, causa(page, /^Otras novedades/));
  const observacion = page.getByLabel("Observación", { exact: true });
  await expect(observacion).toBeVisible();
  await tocar(page, page.getByRole("button", { name: "Guardar novedad", exact: true }));
  await expect(page.getByText("Escribe la observación.", { exact: true })).toBeVisible();
  await expect(observacion).toHaveAttribute("aria-invalid", "true");
  await expect(observacion).toHaveAttribute("aria-describedby", /.+/);
  await expect(page.getByText("Novedad guardada.", { exact: true })).toHaveCount(0);
  expect(await itemsEnCola(page, "NOVEDAD"), "la novedad inválida no se encola").toBe(0);
  expect(await itemsEnCola(page, "REPROGRAMADO")).toBe(0);
});

test("2. sin red, AUSENTE con foto y fecha acordada; con red sube una vez y reenviar no duplica (D-01, D-08, R43)", async ({ request }) => {
  test.setTimeout(300_000);
  const r = ruta!;
  const { page, contexto } = telefono!;
  const codigo = r.asignados[0]!;
  const manana = fechaBogota(1);

  // Sigue sin red, en la pantalla de la novedad: AUSENTE pide foto de la fachada tras la guía.
  await tocar(page, causa(page, /^Destinatario ausente/));
  await expect(page.getByLabel("Observación (opcional)", { exact: true })).toBeVisible();
  await tocar(page, page.getByRole("button", { name: "Tomar foto", exact: true }));
  await expect(page.getByText("Toma la fachada o la puerta, sin rostros ni documentos.")).toBeVisible();
  const camara = page.waitForEvent("filechooser");
  await tocar(page, page.getByRole("button", { name: "Entendido, tomar foto", exact: true }));
  await (await camara).setFiles(fotoSintetica());
  await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 10_000 });

  // «Acordé otra fecha» con mañana (D-08).
  await tocar(page, page.getByRole("checkbox", { name: "Acordé otra fecha" }));
  await page.getByLabel("Fecha acordada", { exact: true }).fill(manana);
  await tocar(page, page.getByRole("button", { name: "Guardar novedad", exact: true }));
  await expect(page.getByText("Novedad guardada.", { exact: true })).toBeVisible({ timeout: 15_000 });
  expect(await itemsEnCola(page, "NOVEDAD")).toBe(1);
  expect(await itemsEnCola(page, "REPROGRAMADO")).toBe(1);
  // La pantalla vuelve sola a la parada a los 2,5 s.
  await expect(page.getByRole("heading", { name: "Parada", exact: true })).toBeVisible({ timeout: 10_000 });
  await volverAMiHoja(page);
  await esperarEstado(page, codigo, "Novedad · por subir", 10_000);

  // Vuelve la señal: se guardan los lotes que sube el teléfono para reenviarlos después.
  const lotes: Request[] = [];
  const alPedir = (req: Request) => {
    if (new URL(req.url()).pathname === RUTA_SYNC && req.method() === "POST") lotes.push(req);
  };
  page.on("request", alPedir);
  await contexto.setOffline(false);
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  page.off("request", alPedir);
  await esperarEstado(page, codigo, "Reprogramado");

  // La API: un INTENTO_FALLIDO (la NOVEDAD) y un REPROGRAMADO del bulto, una sola vez; el bulto queda REPROGRAMADO.
  const eventos = await eventosDelEnvio(admin.page, r.envioId);
  const fallidos = deTipo(eventos, "INTENTO_FALLIDO");
  const reprogramados = deTipo(eventos, "REPROGRAMADO");
  expect(fallidos, "un INTENTO_FALLIDO").toHaveLength(1);
  expect(reprogramados, "un REPROGRAMADO").toHaveLength(1);
  expect(fallidos[0]!.bulto_id).toBe(r.bultos[0]);
  expect(reprogramados[0]!.bulto_id).toBe(r.bultos[0]);
  expect(reprogramados[0]!.payload.fecha_acordada).toBe(manana);
  expect(deTipo(eventos, "RUTA_INICIADA"), "un RUTA_INICIADA").toHaveLength(1);
  expect(await estadosDeBultos(admin.page, r.envioId)).toEqual(["REPROGRAMADO"]);

  // La prueba de la novedad: causa AUSENTE, la foto subida y nada pendiente.
  await expect.poll(async () => (await novedadesDelEnvio(admin.page, r.envioId))[0]?.evidencias_pendientes, { timeout: 20_000 }).toBe(0);
  const novedades = await novedadesDelEnvio(admin.page, r.envioId);
  expect(novedades).toHaveLength(1);
  expect(novedades[0]!.causa).toBe("AUSENTE");
  expect(novedades[0]!.bultos).toEqual([r.bultos[0]]);
  expect(novedades[0]!.evidencias.map((e) => e.clase)).toEqual(["FOTO"]);
  expect(novedades[0]!.evidencias.every((e) => e.subida)).toBe(true);

  // Reenviar cada lote con otra clave: todos los ítems «duplicado» y ningún evento nuevo (R43, D-08 de 3.3).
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

test("3. segunda visita: «Entregar» deja el envío ENTREGADO y el historial conserva el INTENTO_FALLIDO (D-03)", async () => {
  test.setTimeout(240_000);
  const r = ruta!;
  const { page } = telefono!;
  const codigo = r.asignados[0]!;

  await abrirDesdeParada(page, r.envioId, "Entregar");
  await tocar(page, page.getByRole("radiogroup", { name: "¿Quién recibe?" }).getByRole("radio").first());
  await page.getByLabel("Nombre de quien recibe", { exact: true }).fill("Receptor Prueba Novedad");
  await tocar(page, page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }));
  await page.getByLabel("Número de documento", { exact: true }).fill("10203040");
  await tocar(page, page.getByRole("button", { name: "Tomar foto", exact: true }));
  await expect(page.getByText("Fotografía el bulto y la puerta. Sin rostros ni documentos.")).toBeVisible();
  const camara = page.waitForEvent("filechooser");
  await tocar(page, page.getByRole("button", { name: "Entendido, tomar foto", exact: true }));
  await (await camara).setFiles(fotoSintetica());
  await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 10_000 });
  await tocar(page, page.getByRole("button", { name: "Guardar entrega", exact: true }));
  await expect(page.getByText("Entregada · por subir", { exact: true })).toBeVisible({ timeout: 15_000 });
  await tocar(page, page.getByRole("link", { name: "Volver a «Mi hoja»" }));
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible();

  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  await esperarEstado(page, codigo, "Entregado");
  await expect.poll(() => estadoDelEnvio(admin.page, r.envioId), { timeout: 20_000 }).toBe("ENTREGADO");

  // Historial: el intento fallido sigue, la RUTA_INICIADA previa a la segunda visita se encoló antes y hay una entrega.
  const eventos = await eventosDelEnvio(admin.page, r.envioId);
  expect(deTipo(eventos, "INTENTO_FALLIDO")).toHaveLength(1);
  expect(deTipo(eventos, "REPROGRAMADO")).toHaveLength(1);
  expect(deTipo(eventos, "INTENTO_EXITOSO")).toHaveLength(1);
  const tipos = eventos.map((e) => e.tipo);
  const ultimaIniciada = tipos.lastIndexOf("RUTA_INICIADA");
  expect(deTipo(eventos, "RUTA_INICIADA"), "la segunda visita encola su RUTA_INICIADA").toHaveLength(2);
  expect(ultimaIniciada, "RUTA_INICIADA antes del INTENTO_EXITOSO").toBeLessThan(tipos.indexOf("INTENTO_EXITOSO"));
  expect(ultimaIniciada, "RUTA_INICIADA después del REPROGRAMADO").toBeGreaterThan(tipos.indexOf("REPROGRAMADO"));
  const entregas = await entregasDelEnvio(admin.page, r.envioId);
  expect(entregas).toHaveLength(1);
  expect(entregas[0]!.evidencias_pendientes).toBe(0);
});
