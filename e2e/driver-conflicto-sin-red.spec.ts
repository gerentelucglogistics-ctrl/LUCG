import { randomUUID } from "node:crypto";
import type { APIRequestContext, BrowserContext, Page, Request } from "@playwright/test";
import { expect, test } from "./bypass";
import type { RepartidorCierre } from "./cierre-ruta-datos";
import {
  cerrarConFaltante,
  conflictoDelEnvio,
  detalleConflicto,
  prepararConflicto,
  repartidorDelConflicto,
  variablesDelConflicto,
  type Conflicto,
} from "./conflicto-datos";
import { entregasDelEnvio, estadoDelEnvio, firmar, fotoSintetica, limpiarEntrega, registrarSalida, tintaDelLienzo } from "./driver-entrega-datos";
import { escribirCodigo, esperarEstado, tocar } from "./driver-sesion";
import { abrirAdmin, entrarConRuta, eventosDelEnvio, type RutaSinRed } from "./driver-sin-red-datos";
import { escribir } from "./recepcion-datos";

// Compuerta del conflicto sin red de la fase 3.5 (R43, D-02, D-03, D-06, D-09, D-10; plan 15), el caso guía de la fase,
// en Chromium (local-driver, dev-driver: Pixel 7) y WebKit (local-driver-webkit: iPhone 15). No corre en
// dev-driver-webkit: cada corrida cierra la hoja de hoy de un repartidor del grupo _12, _13, _14 (Pitfall 9).
// En serie sobre una corrida (envío de 1 bulto en una cuenta E2E-CONF propia): (1) con red el repartidor recibe e inicia
// la ruta y espera «Todo subido» (la RUTA_INICIADA queda aceptada antes del cierre y no se vuelve un segundo conflicto);
// sin red entrega con receptor, foto y firma; con el teléfono aún sin red el coordinador confirma el FALTANTE y registra
// el regreso (hoja CERRADA). (2) Al volver la red la ENTREGA se rechaza HOJA_CERRADA y va a la bandeja: exactamente un
// conflicto del envío, tipo ENTREGA; «No se pudo subir» dice «El coordinador lo revisa», las fotos suben igual y
// «Entendido» solo quita el aviso (el ítem queda visto; se purga con el día: planes 13 y 14). (3) El coordinador lo
// aplica por la API (D-06) y el envío queda ENTREGADO con su prueba y las fotos; reenviar el mismo lote devuelve la
// respuesta guardada y el mismo ítem en otro lote suma `veces`, sin eventos ni conflictos nuevos (D-03). La API decide
// (regla 5). Sin capturas, trazas ni video (T-3.5-51). En WebKit los toques van con `tap` (`tocar`), nunca `page.mouse`.

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

const SUBIDA_MS = 60_000;
const RUTA_SYNC = "/api/v1/sync/eventos";
const GPS = { latitude: 7.8839, longitude: -76.6273, accuracy: 12 };
const LO_REVISA = "El coordinador lo revisa. No tienes que hacer nada más.";

let repartidor: RepartidorCierre;
let admin: { contexto: BrowserContext; page: Page };
let ruta: RutaSinRed | undefined;
let telefono: { contexto: BrowserContext; page: Page } | undefined;
/** El lote del teléfono que llevó la ENTREGA y la respuesta que recibió. */
let loteEntrega: { req: Request; cuerpo: unknown } | undefined;
let conflicto: Conflicto | undefined;

test.beforeAll(async ({ browser }) => {
  variablesDelConflicto();
  admin = await abrirAdmin(browser);
  repartidor = await repartidorDelConflicto(admin.page);
});

// Limpieza al final de la serie (como driver-novedad-sin-red): las pruebas comparten la corrida y el teléfono. La hoja
// queda CERRADA (no se borra, D-05).
test.afterAll(async () => {
  await telefono?.contexto.close();
  if (ruta) await limpiarEntrega(admin.page, ruta);
  await admin?.contexto.close();
});

const contador = (page: Page, texto: string) => page.getByRole("status").filter({ hasText: new RegExp(`^${texto}$`) });
const botonIniciar = (page: Page) => page.getByRole("button", { name: /^Iniciar ruta/ });
const actualizar = (page: Page) => tocar(page, page.getByRole("button", { name: "Actualizar", exact: true }));
const deTipo = <E extends { tipo: string }>(eventos: E[], tipo: string) => eventos.filter((e) => e.tipo === tipo);

type Lote = { lote_id: string; items: { id: string; tipo: string }[] };
type RespuestaLote = { items: { id: string; resultado: string; motivo: string | null; conflicto?: boolean }[] };

/** Cuántos eventos y conflictos tiene el envío (para comprobar que un reenvío no crea nada). */
async function conteos(envioId: string) {
  return { eventos: (await eventosDelEnvio(admin.page, envioId)).length, conflictos: (await conflictoDelEnvio(admin.page, envioId)).length };
}

/** `veces` del conflicto de la prueba, releído por la API. */
const vecesDelConflicto = async (id: string) => (await detalleConflicto(admin.page, id)).veces;

/** Reenvía `datos` a /sync/eventos con las cabeceras del teléfono y la `Idempotency-Key` dada. */
async function reenviar(request: APIRequestContext, req: Request, clave: string, datos: string) {
  const h = await req.allHeaders();
  const r = await request.post(req.url(), {
    headers: {
      authorization: h["authorization"]!,
      "x-dispositivo-id": h["x-dispositivo-id"]!,
      "content-type": "application/json",
      "idempotency-key": clave,
    },
    data: datos,
  });
  expect(r.status(), "reenvío del lote").toBe(200);
  return (await r.json()) as RespuestaLote;
}

test("1. con red inicia la ruta; sin red entrega con foto y firma y el coordinador cierra la hoja con el FALTANTE", async ({ browser }) => {
  test.setTimeout(300_000);
  ruta = await prepararConflicto(admin.page, repartidor);
  telefono = await entrarConRuta(browser, repartidor.cred, ruta);
  const { page, contexto } = telefono;
  const codigo = ruta.asignados[0]!;

  // Con red: recibe el bulto, bodega registra la salida y el repartidor inicia la ruta. La RUTA_INICIADA sube y queda
  // aceptada ANTES del cierre: si no, el cierre la rechazaría y sería un segundo conflicto (como en la compuerta H3).
  await escribirCodigo(page, codigo);
  await esperarEstado(page, codigo, "Recibido");
  await registrarSalida(admin.page, ruta.hojaId);
  await actualizar(page);
  await expect(botonIniciar(page)).toBeEnabled({ timeout: 20_000 });
  await contexto.setGeolocation(GPS);
  await tocar(page, botonIniciar(page));
  await esperarEstado(page, codigo, "En ruta");
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
  expect(deTipo(await eventosDelEnvio(admin.page, ruta.envioId), "RUTA_INICIADA"), "RUTA_INICIADA aceptada antes de cortar la red").toHaveLength(1);

  // Sin red: «Entregar» con el receptor del contrato (destinatario), documento, una foto tras la guía y la firma.
  await contexto.setOffline(true);
  await tocar(page, page.locator(`a[href="/parada/${ruta.envioId}"]`));
  await tocar(page, page.getByRole("link", { name: "Entregar", exact: true }));
  await expect(page.getByRole("heading", { name: "Entregar", exact: true })).toBeVisible();
  await tocar(page, page.getByRole("radiogroup", { name: "¿Quién recibe?" }).getByRole("radio").first());
  await page.getByLabel("Nombre de quien recibe", { exact: true }).fill("Receptor Prueba Conflicto");
  await tocar(page, page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }));
  await page.getByLabel("Número de documento", { exact: true }).fill("10203040");
  await tocar(page, page.getByRole("button", { name: "Tomar foto", exact: true }));
  await expect(page.getByText("Fotografía el bulto y la puerta. Sin rostros ni documentos.")).toBeVisible();
  const camara = page.waitForEvent("filechooser");
  await tocar(page, page.getByRole("button", { name: "Entendido, tomar foto", exact: true }));
  await (await camara).setFiles(fotoSintetica());
  await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });
  const lienzo = page.getByRole("heading", { name: "Firma", exact: true }).locator("xpath=..").locator("canvas");
  await firmar(page, lienzo);
  await expect.poll(() => tintaDelLienzo(lienzo), { message: "el trazo no dejó tinta en el lienzo de firma" }).toBeGreaterThan(0);
  await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 10_000 });
  await tocar(page, page.getByRole("button", { name: "Guardar entrega", exact: true }));
  await expect(page.getByText("Entregada · por subir", { exact: true })).toBeVisible({ timeout: 15_000 });
  await tocar(page, page.getByRole("link", { name: "Volver a «Mi hoja»" }));
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible();
  await esperarEstado(page, codigo, "Entregado · por subir", 10_000);

  // Con el teléfono aún sin red, el coordinador confirma el FALTANTE y registra el regreso: la hoja queda CERRADA.
  await cerrarConFaltante(admin.page, ruta.hojaId, ruta.bultos[0]!);
  expect(deTipo(await eventosDelEnvio(admin.page, ruta.envioId), "INTENTO_EXITOSO"), "la entrega aún no llegó").toHaveLength(0);
});

test("2. al volver la red la ENTREGA va a la bandeja: un conflicto, «El coordinador lo revisa» y las fotos suben (D-09, D-10)", async () => {
  test.setTimeout(240_000);
  const r = ruta!;
  const { page, contexto } = telefono!;
  const codigo = r.asignados[0]!;

  // Vuelve la señal: se guarda el lote que lleva la ENTREGA y la respuesta que recibió el teléfono.
  const lotes: Request[] = [];
  const alPedir = (req: Request) => {
    if (new URL(req.url()).pathname === RUTA_SYNC && req.method() === "POST") lotes.push(req);
  };
  page.on("request", alPedir);
  await contexto.setOffline(false);
  const aviso = page.getByRole("button", { name: /1 no se pudo subir/ });
  await expect(aviso).toBeVisible({ timeout: SUBIDA_MS });
  page.off("request", alPedir);

  const conEntrega = lotes.filter((req) => (req.postDataJSON() as Lote).items.some((i) => i.tipo === "ENTREGA"));
  expect(conEntrega, "un lote con la ENTREGA").toHaveLength(1);
  const respuesta = await conEntrega[0]!.response();
  expect(respuesta, "el teléfono recibió la respuesta del lote").not.toBeNull();
  const cuerpo = (await respuesta!.json()) as RespuestaLote;
  loteEntrega = { req: conEntrega[0]!, cuerpo };
  const itemEntrega = (conEntrega[0]!.postDataJSON() as Lote).items.find((i) => i.tipo === "ENTREGA")!;
  const resultado = cuerpo.items.find((i) => i.id === itemEntrega.id)!;
  expect(resultado).toMatchObject({ resultado: "rechazado", motivo: "HOJA_CERRADA", conflicto: true });

  // Exactamente UN conflicto del envío: la ENTREGA rechazada HOJA_CERRADA (ninguno de la RUTA_INICIADA).
  const conflictos = await conflictoDelEnvio(admin.page, r.envioId);
  expect(conflictos, "exactamente 1 conflicto del envío").toHaveLength(1);
  conflicto = conflictos[0]!;
  expect(conflicto).toMatchObject({ tipo: "ENTREGA", motivo: "HOJA_CERRADA", estado: "ABIERTO", veces: 1 });
  expect(conflicto.acciones_permitidas).toContain("APLICAR");

  // Las fotos de un rechazado con conflicto suben igual (D-09): foto y firma, 0 pendientes.
  await expect.poll(async () => (await detalleConflicto(admin.page, conflicto!.id)).evidencias_pendientes, { timeout: SUBIDA_MS }).toBe(0);
  const detalle = await detalleConflicto(admin.page, conflicto.id);
  expect(detalle.evidencias.map((e) => e.clase).sort()).toEqual(["FIRMA", "FOTO"]);
  expect(detalle.evidencias.every((e) => e.subida)).toBe(true);

  // «No se pudo subir»: un solo ítem, con el aviso del coordinador (role status, no alert).
  await tocar(page, aviso);
  const seccion = page.getByRole("region", { name: "No se pudo subir" });
  await expect(seccion).toBeVisible();
  await expect(seccion.getByRole("listitem")).toHaveCount(1);
  await expect(seccion.getByRole("status").filter({ hasText: LO_REVISA })).toBeVisible();
  await expect(seccion.getByRole("alert")).toHaveCount(0);

  // «Entendido» solo marca visto (planes 13 y 14): el aviso desaparece y la ENTREGA sigue en la cola hasta la purga.
  await tocar(page, seccion.getByRole("button", { name: `Entendido ${codigo}` }));
  await expect(page.getByText(LO_REVISA, { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: /no se pudo subir/ })).toHaveCount(0);
  await expect(contador(page, "Todo subido")).toBeVisible();
});

test("3. el coordinador lo aplica: ENTREGADO con la prueba y las fotos; reenviar no duplica (D-06, D-03)", async ({ request }) => {
  test.setTimeout(180_000);
  const r = ruta!;
  const c = conflicto!;
  const { req, cuerpo } = loteEntrega!;

  // APLICAR con motivo por la API (Idempotency-Key la pone `escribir`).
  const resuelto = await escribir<{ estado: string; accion: string; bultos: { bulto_id: string; estado: string }[] }>(
    admin.page,
    "POST",
    `/api/v1/conflictos/${c.id}/resolucion`,
    { accion: "APLICAR", motivo: "E2E: el repartidor sí entregó; la hoja se cerró antes de que subiera." },
  );
  expect(resuelto).toMatchObject({ estado: "APLICADO", accion: "APLICAR" });
  expect(resuelto.bultos).toEqual([{ bulto_id: r.bultos[0], estado: "ENTREGADO" }]);
  await expect.poll(() => estadoDelEnvio(admin.page, r.envioId), { timeout: 20_000 }).toBe("ENTREGADO");
  const entregas = await entregasDelEnvio(admin.page, r.envioId);
  expect(entregas, "una prueba de entrega").toHaveLength(1);
  expect(entregas[0]!.bultos).toEqual([r.bultos[0]]);
  expect(entregas[0]!.evidencias.map((e) => e.clase).sort()).toEqual(["FIRMA", "FOTO"]);
  expect(entregas[0]!.evidencias_pendientes).toBe(0);

  // (a) El mismo lote con el mismo lote_id y la misma clave: la respuesta guardada, idéntica, y `veces` no cambia.
  const antes = await conteos(r.envioId);
  const veces = await vecesDelConflicto(c.id);
  const h = await req.allHeaders();
  const repetido = await reenviar(request, req, h["idempotency-key"]!, req.postData()!);
  expect(repetido, "la respuesta guardada del lote").toEqual(cuerpo);
  expect(await vecesDelConflicto(c.id), "veces sin cambio").toBe(veces);
  expect(await conteos(r.envioId), "0 eventos y 0 conflictos nuevos").toEqual(antes);

  // (b) El mismo ítem en un lote nuevo (otro lote_id): rechazado con conflicto y `veces` + 1, sin eventos ni conflictos.
  const lote = req.postDataJSON() as Lote;
  const item = lote.items.find((i) => i.tipo === "ENTREGA")!;
  const nuevo = randomUUID();
  const otro = await reenviar(request, req, nuevo, JSON.stringify({ lote_id: nuevo, items: [item] }));
  expect(otro.items).toHaveLength(1);
  expect(otro.items[0]).toMatchObject({ id: item.id, resultado: "rechazado", motivo: "HOJA_CERRADA", conflicto: true });
  expect(await vecesDelConflicto(c.id), "veces + 1").toBe(veces + 1);
  expect(await conteos(r.envioId), "0 eventos y 0 conflictos nuevos").toEqual(antes);
});
