import type { BrowserContext, Page } from "@playwright/test";
import { expect } from "./bypass";
import {
  entrega,
  estadoDelBulto,
  lecturaDeAsignacion,
  novedadAusente,
  prepararCierre,
  repartidorLibre,
  subirComoRepartidor,
  type Cierre,
  type RepartidorCierre,
} from "./cierre-ruta-datos";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import { crearHojaPorApi, fechaBogota, limpiarRutas } from "./rutas-datos";
import { ARCHIVO_SESION } from "./sesion";

// Compuerta del cierre de ruta de la fase 3.4 en la consola (R34, R44, D-09..D-15; plan 19). local y dev (e2e-dev).
// Por API: una cuenta DIRECTO E2E-CIE propia con intentos_max 1 y recaudo, 3 envíos de 1 bulto en la hoja de HOY de un
// repartidor del grupo _9/_10/_11 (Pitfall 8), la salida y la cola del teléfono por `/sync/eventos`: uno entregado con
// su recaudo COBRADO, uno con NOVEDAD AUSENTE (queda agotado) y uno sin resolver, avisando 1 ítem sin subir. Por la
// consola, en orden: el aviso del teléfono; el retorno por escaneo del de la novedad («intentos agotados»); el regreso
// deshabilitado con 1 sin resolver; el faltante con observación; la legalización; el regreso con km → CERRADA. Después:
// la cola tardía se rechaza HOJA_CERRADA, el faltante vuelve por escaneo (RETORNO_BODEGA de esta hoja; como su envío
// no agotó intentos, el mismo escaneo lo deja disponible para la próxima hoja, D-16), y en «Novedades» el intento extra
// deja asignable el envío agotado. La API decide todo (regla 5). Sin capturas, trazas ni video
// (T-3.4-67); los títulos no llevan datos personales.

const api = process.env.BASE_URL_API;
const KM_REGRESO = 12_345;

test.use({ screenshot: "off", trace: "off", video: "off" });

/** Lector de código de barras en modo teclado sobre el campo del retorno: escribe el código y envía Enter. */
async function leerRetorno(page: Page, codigo: string) {
  const campo = page.getByLabel("Bulto que vuelve", { exact: true });
  await campo.focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

const seccionCierre = (page: Page) => page.getByRole("region", { name: "Cierre de ruta", exact: true });

test.describe.serial("cierre de ruta: retorno, faltante, legalización, regreso y decisión de intento extra", () => {
  let admin: { contexto: BrowserContext; page: Page } | undefined;
  let repartidor: RepartidorCierre | null = null;
  let d: Cierre | undefined;

  const hojaUrl = () => `/consola/rutas/hojas/${d!.hojaId}`;

  test.beforeAll(async ({ browser }) => {
    test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
    if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
    test.skip(!api, "falta BASE_URL_API");
    // El storageState del setup lleva la sesión y, en dev, la cookie de bypass de Vercel.
    const contexto = await browser.newContext({ storageState: ARCHIVO_SESION, baseURL: test.info().project.use.baseURL });
    const page = await contexto.newPage();
    await page.goto("/consola");
    admin = { contexto, page };
    const eleccion = await repartidorLibre(page);
    repartidor = eleccion.repartidor;
    // WR-09: en dev la compuerta nunca se omite en verde. Sin repartidor libre (secretos que faltan o los tres ya
    // cerraron hoy) falla con la causa; solo en local se omite, con la misma causa como razón.
    if (test.info().project.name === "dev") expect(repartidor, eleccion.motivo).toBeTruthy();
    test.skip(!repartidor, eleccion.motivo ?? "");
  });

  test.afterAll(async () => {
    if (admin && d) {
      // Desasigna lo que siga ASIGNADO de cada envío y desactiva los vehículos de la corrida. Las hojas CERRADA (de hoy
      // y de días anteriores) no se tocan: no se borran (D-05).
      for (const e of d.envios) await limpiarRutas(admin.page, { c: { ...d.c, vehiculos: [] }, envioId: e.envioId });
      await limpiarRutas(admin.page, { c: d.c, envioId: d.envios[0].envioId });
    }
    await admin?.contexto.close();
  });

  test("aviso del teléfono: reportó 1 registro sin subir", async ({ page }) => {
    test.setTimeout(180_000);
    d = await prepararCierre(admin!.page, repartidor!);
    test.info().annotations.push({ type: "hoja", description: d.hojaId }, { type: "repartidor", description: repartidor!.sufijo });

    await page.goto(hojaUrl());
    const cierre = seccionCierre(page);
    await expect(cierre.getByRole("heading", { name: "Cierre de ruta", exact: true })).toBeVisible({ timeout: 20_000 });
    await expect(cierre.getByText(/^El teléfono reportó 1 registro sin subir a las \d{2}:\d{2}\.$/)).toBeVisible();
    await expect(cierre.getByText("Pide al repartidor que abra la app con señal antes de escanear lo que vuelve.")).toBeVisible();
    const sinResolver = cierre.getByRole("table", { name: "Bultos sin resolver" });
    await expect(sinResolver.getByRole("row").filter({ hasText: d.envios[1].guia })).toHaveCount(1);
    await expect(sinResolver.getByRole("row").filter({ hasText: d.envios[2].guia })).toHaveCount(1);
    await expect(sinResolver.getByRole("row").filter({ hasText: d.envios[0].guia })).toHaveCount(0);
  });

  test("retorno por escaneo del bulto con novedad: intentos agotados, espera al coordinador", async ({ page }) => {
    const [, conNovedad] = d!.envios;
    await page.goto(hojaUrl());
    await leerRetorno(page, conNovedad.codigo);
    await expect(page.getByText("Retornado · intentos agotados: espera al coordinador", { exact: true })).toBeVisible();
    await expect(page.getByText(/· Devuelto a bodega$/)).toBeVisible();
    expect(await estadoDelBulto(admin!.page, conNovedad)).toBe("DEVUELTO_BODEGA");
  });

  test("«Registrar regreso» deshabilitado con 1 bulto sin resolver", async ({ page }) => {
    await page.goto(hojaUrl());
    const cierre = seccionCierre(page);
    await expect(cierre.getByText("Falta 1 bulto por resolver.", { exact: true })).toBeVisible({ timeout: 20_000 });
    await expect(cierre.getByRole("button", { name: "Registrar regreso", exact: true })).toBeDisabled();
    const retornados = await apiConSesion<{ retornados: { bulto_id: string }[]; puede_cerrar: boolean }>(
      admin!.page,
      "GET",
      `/api/v1/hojas-ruta/${d!.hojaId}/cierre`,
    );
    expect(retornados.puede_cerrar).toBe(false);
    expect(retornados.retornados.map((b) => b.bulto_id)).toContain(d!.envios[1].bultoId);
  });

  test("«Marcar faltante» con observación deja el bulto faltante", async ({ page }) => {
    const sinResolver = d!.envios[2];
    await page.goto(hojaUrl());
    const fila = page.getByRole("table", { name: "Bultos sin resolver" }).getByRole("row").filter({ hasText: sinResolver.guia });
    await fila.getByRole("button", { name: /^Marcar faltante/ }).click();
    const dialogo = page.getByRole("dialog", { name: "Marcar faltante" });
    await dialogo.getByLabel("Observación", { exact: true }).fill("Se buscó en el vehículo y en bodega; el repartidor no lo encuentra.");
    await dialogo.getByRole("button", { name: "Confirmar faltante", exact: true }).click();
    const hecho = page.getByRole("dialog", { name: "Faltante confirmado" });
    await expect(hecho.getByText(/quedó como faltante\.$/)).toBeVisible();
    await hecho.getByRole("button", { name: "Listo", exact: true }).click();
    await expect(page.getByRole("table", { name: "Bultos faltantes" }).getByRole("row").filter({ hasText: sinResolver.guia })).toHaveCount(1);
    expect(await estadoDelBulto(admin!.page, sinResolver)).toBe("FALTANTE");
  });

  test("legalizar el recaudo cobrado con el total visible", async ({ page }) => {
    const [entregado] = d!.envios;
    await page.goto(hojaUrl());
    await expect(page.getByRole("heading", { name: "Recaudo a legalizar", exact: true })).toBeVisible({ timeout: 20_000 });
    const fila = page.getByRole("table", { name: "Recaudo a legalizar" }).getByRole("row").filter({ hasText: entregado.guia });
    await expect(fila.getByText(/^\$\s25\.000$/)).toBeVisible();
    await expect(page.getByText("Total cobrado en la hoja", { exact: true })).toBeVisible();
    await expect(page.getByText("Total a legalizar", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Legalizar", exact: true }).click();
    // La confirmación sigue aunque, sin nada más por legalizar, la API ya no mande recaudo y la tabla se retire.
    await expect(page.getByText(/^Legalizado: \$\s[\d.]+\. Queda en poder del repartidor por esta hoja: \$\s0\.$/)).toBeVisible();
    await expect(page.getByRole("table", { name: "Recaudo a legalizar" })).toHaveCount(0, { timeout: 20_000 });
    await expect(page.getByText(/^Legalizado: /)).toBeVisible();
    // La cabecera de la hoja muestra $ 0 en poder del repartidor.
    const enPoder = page.getByRole("term").filter({ hasText: /^Recaudo en efectivo en poder$/ }).locator("xpath=following-sibling::dd[1]");
    await expect(enPoder).toHaveText(/^\$\s0$/);
    const envio = await apiConSesion<{ estado_recaudo: string }>(admin!.page, "GET", `/api/v1/envios/${entregado.envioId}`);
    expect(envio.estado_recaudo).toBe("LEGALIZADO");
  });

  test("«Registrar regreso» con km deja la hoja CERRADA con quién recibió, hora y km", async ({ page }) => {
    await page.goto(hojaUrl());
    const boton = page.getByRole("button", { name: "Registrar regreso", exact: true });
    await expect(boton).toBeEnabled({ timeout: 20_000 });
    await boton.click();
    const dialogo = page.getByRole("dialog", { name: "Registrar regreso" });
    await dialogo.getByLabel("Kilometraje (opcional)", { exact: true }).fill(String(KM_REGRESO));
    await dialogo.getByRole("button", { name: "Registrar regreso", exact: true }).click();
    const hecho = page.getByRole("dialog", { name: "Regreso registrado" });
    await expect(hecho.getByText("Regreso registrado. La hoja quedó cerrada.", { exact: true })).toBeVisible();
    await hecho.getByRole("button", { name: "Listo", exact: true }).click();

    await expect(page.getByText("Hoja cerrada", { exact: true })).toBeVisible();
    await expect(page.getByText(new RegExp(`^Recibió .+ · .+ · ${KM_REGRESO} km$`))).toBeVisible();
    const hoja = await apiConSesion<{ estado: string; regreso_km: number | null; regreso_en: string | null }>(
      admin!.page,
      "GET",
      `/api/v1/hojas-ruta/${d!.hojaId}`,
    );
    expect(hoja.estado).toBe("CERRADA");
    expect(hoja.regreso_km).toBe(KM_REGRESO);
    expect(hoja.regreso_en).toBeTruthy();
  });

  test("después del regreso: la cola tardía se rechaza HOJA_CERRADA y el faltante vuelve por escaneo", async ({ page }) => {
    const faltante = d!.envios[2];
    const tardio = await subirComoRepartidor(d!.telefono, [
      novedadAusente(faltante.envioId, faltante.bultoId),
      entrega(faltante.envioId, faltante.bultoId),
    ]);
    expect(tardio.map((x) => `${x.resultado}:${x.motivo}`)).toEqual(["rechazado:HOJA_CERRADA", "rechazado:HOJA_CERRADA"]);
    expect(await estadoDelBulto(admin!.page, faltante)).toBe("FALTANTE");

    // Con la hoja CERRADA el lector sigue para lo que quedó FALTANTE (D-11).
    await page.goto(hojaUrl());
    await leerRetorno(page, faltante.codigo);
    // D-16: el envío no agotó sus intentos, así que el mismo escaneo decide reintentar (DEVUELTO_BODEGA → DISPONIBLE).
    await expect(page.getByText("Retornado · disponible para la próxima hoja", { exact: true })).toBeVisible({ timeout: 20_000 });
    const { eventos } = await apiConSesion<{ eventos: { tipo: string; bulto_id: string | null; payload: Record<string, unknown> }[] }>(
      admin!.page,
      "GET",
      `/api/v1/envios/${faltante.envioId}`,
    );
    const delBulto = (tipo: string) => eventos.filter((e) => e.tipo === tipo && e.bulto_id === faltante.bultoId);
    expect(delBulto("FALTANTE")).toHaveLength(1);
    expect(delBulto("RETORNO_BODEGA").map((e) => e.payload.hoja_ruta_id)).toEqual([d!.hojaId]);
    expect(delBulto("NOVEDAD_DECISION").map((e) => [e.payload.decision, e.payload.automatica])).toEqual([["REINTENTAR", true]]);
    expect(await estadoDelBulto(admin!.page, faltante)).toBe("DISPONIBLE_ASIGNACION");
  });

  test("«Novedades»: «Autorizar intento extra» con motivo deja asignable el envío agotado", async ({ page }) => {
    const [, agotado] = d!.envios;
    // Hoja ABIERTA de mañana del mismo repartidor (obtener-o-crear): solo para la lectura de asignación, que no escribe.
    const manana = await crearHojaPorApi(admin!.page, { repartidorId: d!.repartidorId, fecha: fechaBogota(1), vehiculoId: d!.vehiculoId });
    expect(await lecturaDeAsignacion(admin!.page, manana, agotado.codigo)).toBe("INTENTOS_AGOTADOS");

    await page.goto("/consola/rutas/novedades?agotados=si");
    await expect(page.getByRole("heading", { name: "Novedades", exact: true })).toBeVisible();
    const fila = page.getByRole("table", { name: "Novedades" }).getByRole("row").filter({ hasText: agotado.guia });
    await expect(fila).toHaveCount(1, { timeout: 20_000 });
    await expect(fila.getByText("Destinatario ausente", { exact: true })).toBeVisible();
    await expect(fila.getByText("1 de 1", { exact: true })).toBeVisible();
    await expect(fila.getByText("Intentos agotados", { exact: true })).toBeVisible();
    await expect(fila.getByText("Devuelto a bodega", { exact: true })).toBeVisible();

    await fila.getByRole("button", { name: `Autorizar intento extra ${agotado.guia}`, exact: true }).click();
    const dialogo = page.getByRole("dialog", { name: "Autorizar intento extra" });
    await dialogo.getByRole("button", { name: "Autorizar intento extra", exact: true }).click();
    await expect(dialogo.getByText("Escribe el motivo del intento extra.", { exact: true })).toBeVisible();
    await dialogo.getByLabel("Motivo", { exact: true }).fill("El destinatario confirmó que estará en casa mañana.");
    await dialogo.getByRole("button", { name: "Autorizar intento extra", exact: true }).click();
    await expect(page.getByText(`Intento extra autorizado para el envío ${agotado.guia}.`, { exact: true })).toBeVisible();

    expect(await lecturaDeAsignacion(admin!.page, manana, agotado.codigo)).toBe("ASIGNABLE");
  });
});
