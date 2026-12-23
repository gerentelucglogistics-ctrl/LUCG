import fs from "node:fs";
import path from "node:path";
import { chromium, webkit, type Browser, type BrowserContext, type Page, type Request } from "@playwright/test";
import { cookiesDeBypass, expect as expectBase, test } from "./bypass";
import {
  anotar,
  bultosDe,
  ENVIOS,
  envioDetalle,
  exigir,
  hecho,
  leerCorrida,
  mismoDia,
  salida,
  type ClaveEnvio,
  type Telefono,
  type TelefonoH3,
} from "./compuerta-3-5-datos";
import { conflictoDelEnvio, detalleConflicto } from "./conflicto-datos";
import { firmar, fotoSintetica, tintaDelLienzo } from "./driver-entrega-datos";
import { contextosWebKit, dispositivoDe, escribirCodigo, esperarEstado, sesionDe, tocar } from "./driver-sesion";
import { abrirAdmin, custodiasDe, destino, esperarServiceWorker, eventosDelEnvio } from "./driver-sin-red-datos";
import type { Credenciales } from "./rutas-datos";
import { claveSesion, sesionPorApi } from "./sesion";

// Compuerta H3 de la fase 3.5 con TELÉFONOS EMULADOS (plan 23; decisión del desarrollador del 2026-12-22 en nombre de
// LUCG: no hay teléfonos; D-13 queda sustituida para esta compuerta). Juega los tramos A, B y C de `03.5-H3-GUIA.md`
// contra la PWA de dev con los repartidores del simulacro: A = Pixel 7 en Chromium (proyecto compuerta-dev-3-5-a),
// B = iPhone 15 en WebKit (compuerta-dev-3-5-b). NO forma parte de e2e:dev ni de CI: lo corre el agente con
// `scripts/compuerta-3-5.sh <tramo-a|tramo-b|tramo-c> <salida>` sobre la corrida que dejó `preparar`:
//
//   preparar → tramo-a → salida → tramo-b → cerrar → tramo-c → verificar → aplicar
//
//   tramo-a  con red entra y registra el teléfono (ruta descargada); sin red (context.setOffline) recibe sus 5 bultos
//            escribiendo los códigos de corrida.json; cierra y reabre la página sin red (siguen por subir); con red
//            «Todo subido»; «Reenviar lo último» (lista guiada) vuelve todo duplicado sin eventos nuevos.
//   tramo-b  tras la salida, con red «Mi hoja» en curso; sin red el guion: iniciar ruta, E1 completa con foto y firma, E2
//            parcial (1 de 2), E3 novedad AUSENTE con foto y fecha acordada y segunda visita con el cobro; con red sube
//            todo; otra vez sin red, E4 con cobro, foto y firma, y el teléfono se apaga SIN subirla.
//   tramo-c  tras el cierre, con red: la ENTREGA de E4 se rechaza HOJA_CERRADA, «No se pudo subir» dice «El coordinador
//            lo revisa», las fotos suben igual y «Entendido» solo quita el aviso.
//
// El estado del teléfono entre invocaciones (sesión, service worker y la cola de Dexie con E4 sin subir) vive en un
// perfil persistente (`launchPersistentContext`) en `<salida>/perfil-a` y `<salida>/perfil-b` (700): storageState no
// guarda IndexedDB. El script corre los dos proyectos con --workers=1 (uno tras otro: corrida.json se escribe por paso).
// Lo que un teléfono emulado no puede probar (modelo real, persist() real, cámara, cierre forzado desde recientes, abrir
// Maps/marcador/WhatsApp, lista guiada marcada a mano) queda en 03.5-HUMAN-UAT.md y `verificar` lo anota como sustituido.
// Sin capturas, trazas ni video; ninguna clave ni correo se imprime; nunca prod (lo guarda el script). En WebKit los
// toques van con `tap` (`tocar`), nunca `page.mouse`.

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const TRAMOS = ["tramo-a", "tramo-b", "tramo-c"];
/** El ciclo sube al volver la red y, si algo quedó, cada 2 min (disparadores de la skill pwa-offline). */
const SUBIDA_MS = 180_000;
const RUTA_SYNC = "/api/v1/sync/eventos";
const LO_REVISA = "El coordinador lo revisa. No tienes que hacer nada más.";
/** Posición en Apartadó con buena precisión (la del proyecto solo trae lat/lon). */
const GPS = { latitude: 7.8839, longitude: -76.6273, accuracy: 12 };
const RECIBIR = 5;

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

/** Teléfono del proyecto: `compuerta-dev-3-5-a` → A (Android), `compuerta-dev-3-5-b` → B (iPhone). */
function telefonoDelProyecto(): Telefono {
  const nombre = test.info().project.name;
  exigir(/-[ab]$/.test(nombre), `proyecto ${nombre}: se esperaba compuerta-dev-3-5-a o -b`);
  return nombre.endsWith("-a") ? "A" : "B";
}

const credencial = (t: Telefono): Credenciales => {
  const email = process.env[`SIMULACRO_USER_${t}`];
  const password = process.env[`SIMULACRO_PASS_${t}`];
  exigir(email && password, `faltan SIMULACRO_USER_${t}/SIMULACRO_PASS_${t} (repartidor del simulacro)`);
  return { email, password };
};

/** Carpeta del perfil persistente del teléfono, dentro de la salida privada (700). */
function perfil(carpeta: string, t: Telefono): string {
  const dir = path.join(carpeta, `perfil-${t.toLowerCase()}`);
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  fs.chmodSync(dir, 0o700);
  return dir;
}

type Telefonillo = { contexto: BrowserContext; page: Page };

/**
 * Abre el teléfono emulado sobre su perfil persistente con el dispositivo del proyecto (Pixel 7 con cámara falsa y GPS,
 * o iPhone 15 con GPS), la cookie de bypass del driver y, en WebKit, la app «instalada» (`navigator.standalone`).
 */
async function abrirTelefono(dir: string, navegador: string): Promise<Telefonillo> {
  const { use } = test.info().project;
  const d = destino();
  const tipo = navegador === "webkit" ? webkit : chromium;
  const contexto = await tipo.launchPersistentContext(dir, {
    ...d.dispositivo,
    ...(use.launchOptions ?? {}),
    baseURL: d.baseURL,
    permissions: use.permissions,
    geolocation: GPS,
  });
  if (navegador === "webkit") {
    contextosWebKit.add(contexto);
    await contexto.addInitScript(() => Object.defineProperty(navigator, "standalone", { get: () => true }));
  }
  if (d.bypass) await contexto.addCookies(await cookiesDeBypass(d.baseURL, d.bypass));
  const page = contexto.pages()[0] ?? (await contexto.newPage());
  return { contexto, page };
}

const titulo = (page: Page) => page.getByRole("heading", { name: "Mi hoja de hoy" });
const contador = (page: Page, texto: string | RegExp) =>
  page.getByRole("status").filter({ hasText: typeof texto === "string" ? new RegExp(`^${texto}$`) : texto });
const botonIniciar = (page: Page) => page.getByRole("button", { name: /^Iniciar ruta/ });

async function abrirMiHoja(page: Page) {
  await page.goto("/");
  await expect(titulo(page)).toBeVisible({ timeout: 30_000 });
}

/**
 * Primer ingreso en el perfil (tramo A): la sesión de Supabase del repartidor va por API al almacenamiento local, nunca
 * por el formulario, con el id de teléfono estable del usuario (`dispositivoDe`); luego «Registrar este teléfono» si hace
 * falta y «Mi hoja de hoy» con la ruta descargada.
 */
async function ingresar(page: Page, cred: Credenciales) {
  const sesion = await sesionDe((r) => sesionPorApi(r, cred));
  await page.goto("/diagnostico");
  // En WebKit, navegar mientras el service worker se instala lo deja «installing» para siempre: se espera antes.
  await page.evaluate(() =>
    Promise.race([navigator.serviceWorker.ready, new Promise((ok) => setTimeout(ok, 30_000))]),
  );
  await page.evaluate(
    ([clave, valor, dispositivo]) => {
      localStorage.setItem(clave!, valor!);
      localStorage.setItem("lucg.dispositivo_id", dispositivo!);
    },
    [claveSesion(process.env.E2E_SUPABASE_URL!), JSON.stringify(sesion), dispositivoDe(sesion)],
  );
  await page.goto("/ingreso");
  await page.goto("/");
  const registrar = page.getByRole("button", { name: "Registrar este teléfono", exact: true });
  await expect(titulo(page).or(registrar)).toBeVisible({ timeout: 30_000 });
  if (await registrar.isVisible()) await tocar(page, registrar);
  await expect(titulo(page)).toBeVisible({ timeout: 30_000 });
}

/** «Instala la app para trabajar» en Safari sin instalar (03.2-HUMAN-UAT 2, emulado): contexto aparte, sin sesión. */
async function iphoneSinInstalarBloquea(browser: Browser) {
  const d = destino();
  const contexto = await browser.newContext({ ...d.dispositivo, baseURL: d.baseURL });
  try {
    if (d.bypass) await contexto.addCookies(await cookiesDeBypass(d.baseURL, d.bypass));
    const page = await contexto.newPage();
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Instala la app para trabajar", exact: true })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole("button", { name: "Entrar" })).toHaveCount(0);
  } finally {
    await contexto.close();
  }
}

const codigosDe = (tel: TelefonoH3) => bultosDe(tel).map((b) => b.codigo);
const eventosDeLaCorrida = async (admin: Page, tel: TelefonoH3) => {
  let n = 0;
  for (const k of ENVIOS) n += (await eventosDelEnvio(admin, tel.envios[k].envio_id)).length;
  return n;
};

/** Abre la parada del envío desde «Mi hoja» y toca la acción. */
async function abrirDesdeParada(page: Page, envioId: string, accion: "Entregar" | "Reportar novedad") {
  await tocar(page, page.locator(`a[href="/parada/${envioId}"]`).first());
  await tocar(page, page.getByRole("link", { name: accion, exact: true }));
  await expect(page.getByRole("heading", { name: accion, exact: true })).toBeVisible();
}

async function volverAMiHoja(page: Page) {
  await tocar(page, page.getByRole("link", { name: "Volver a «Mi hoja»" }));
  await expect(titulo(page)).toBeVisible();
}

/** La foto: la guía previa y la «cámara» (el selector de archivos en la emulación). */
async function tomarFoto(page: Page, guia: string) {
  await tocar(page, page.getByRole("button", { name: "Tomar foto", exact: true }));
  await expect(page.getByText(guia)).toBeVisible();
  const camara = page.waitForEvent("filechooser");
  await tocar(page, page.getByRole("button", { name: "Entendido, tomar foto", exact: true }));
  const selector = await camara;
  // «Cámara sin galería» (emulado): el campo pide captura de cámara; en un teléfono real abre la cámara (HUMAN-UAT).
  expect(await selector.element().getAttribute("capture"), "el campo de la foto pide la cámara").not.toBeNull();
  await selector.setFiles(fotoSintetica());
  await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });
}

/** Receptor, documento, foto, firma (con «Borrar firma» y firmar de nuevo), cobro opcional y guardar. */
async function completarEntrega(page: Page, nombre: string, cobro: boolean) {
  await tocar(page, page.getByRole("radiogroup", { name: "¿Quién recibe?" }).getByRole("radio").first());
  await page.getByLabel("Nombre de quien recibe", { exact: true }).fill(nombre);
  await tocar(page, page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }));
  await page.getByLabel("Número de documento", { exact: true }).fill("10203040");
  await tomarFoto(page, "Fotografía el bulto y la puerta. Sin rostros ni documentos.");

  const lienzo = page.getByRole("heading", { name: "Firma", exact: true }).locator("xpath=..").locator("canvas");
  await firmar(page, lienzo);
  await expect.poll(() => tintaDelLienzo(lienzo), { message: "el trazo no dejó tinta en el lienzo de firma" }).toBeGreaterThan(0);
  await tocar(page, page.getByRole("button", { name: "Borrar firma", exact: true }));
  await expect.poll(() => tintaDelLienzo(lienzo), { message: "«Borrar firma» no limpió el lienzo" }).toBe(0);
  await firmar(page, lienzo);
  await expect.poll(() => tintaDelLienzo(lienzo), { message: "la segunda firma no dejó tinta" }).toBeGreaterThan(0);

  if (cobro) await tocar(page, page.getByRole("checkbox", { name: /^Recibí .*25\.000 en efectivo$/ }));
  await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 20_000 });
  await tocar(page, page.getByRole("button", { name: "Guardar entrega", exact: true }));
  await expect(page.getByText("Entregada · por subir", { exact: true })).toBeVisible({ timeout: 15_000 });
  await volverAMiHoja(page);
}

/** Suma `dias` a una fecha AAAA-MM-DD (UTC, sin zona). */
const sumarDias = (fecha: string, dias: number) => {
  const d = new Date(`${fecha}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dias);
  return d.toISOString().slice(0, 10);
};

/**
 * E3: novedad «Destinatario ausente» con foto y «Acordé otra fecha». Con fecha máxima, comprueba que un día después del
 * máximo no se acepta y elige mañana (o el máximo si es antes); sin fecha máxima la decide el coordinador. Devuelve qué vio.
 */
async function novedadConFecha(page: Page, envioId: string): Promise<string> {
  await abrirDesdeParada(page, envioId, "Reportar novedad");
  await tocar(page, page.getByRole("radiogroup", { name: "¿Por qué no se entregó?" }).getByRole("radio", { name: /^Destinatario ausente/ }));
  await tomarFoto(page, "Toma la fachada o la puerta, sin rostros ni documentos.");
  await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 20_000 });
  await tocar(page, page.getByRole("checkbox", { name: "Acordé otra fecha" }));

  const campo = page.getByLabel("Fecha acordada", { exact: true });
  const decide = page.getByText("La nueva fecha la decide el coordinador.");
  await expect(campo.or(decide)).toBeVisible();
  let visto = "fecha=la decide el coordinador";
  if (await campo.isVisible()) {
    const min = (await campo.getAttribute("min"))!;
    const max = (await campo.getAttribute("max"))!;
    exigir(min && max, "el calendario de «Fecha acordada» no trae mínimo y máximo");
    await campo.fill(sumarDias(max, 1));
    await tocar(page, page.getByRole("button", { name: "Guardar novedad", exact: true }));
    await expect(campo, "un día después del máximo no se acepta").toHaveAttribute("aria-invalid", "true");
    const manana = sumarDias(min, 1);
    const elegida = manana <= max ? manana : max;
    await campo.fill(elegida);
    visto = `fecha_maxima=${max} elegida=${elegida}`;
  }
  await tocar(page, page.getByRole("button", { name: "Guardar novedad", exact: true }));
  await expect(page.getByText("Novedad guardada.", { exact: true })).toBeVisible({ timeout: 15_000 });
  await expect(page.getByRole("heading", { name: "Parada", exact: true })).toBeVisible({ timeout: 10_000 });
  await volverAMiHoja(page);
  return visto;
}

/** «Todo subido» exacto en la cabecera: sin ítems ni fotos o firmas por subir («N por subir · M fotos por subir»). */
async function todoSubido(page: Page) {
  await expect(contador(page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });
}

// ---------------------------------------------------------------------------------------------------------------

test.beforeEach(() => {
  exigir(TRAMOS.includes(PASO ?? ""), `COMPUERTA_PASO debe ser uno de: ${TRAMOS.join(", ")}`);
  exigir(process.env.BASE_URL_API, "falta BASE_URL_API");
  exigir(process.env.E2E_SUPABASE_URL && process.env.E2E_SUPABASE_PUBLISHABLE_KEY, "faltan E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY");
  exigir(process.env.E2E_USER_ADMIN && process.env.E2E_PASS_ADMIN, "faltan E2E_USER_ADMIN/E2E_PASS_ADMIN (coordinador del simulacro)");
});

test.describe("tramo-a: instalar, recibir sin señal y dejar todo subido", () => {
  test.skip(PASO !== "tramo-a", "otro paso");

  test("recepción de los 5 bultos sin red, reapertura, «Todo subido» y reenvío duplicado", async ({ browser, browserName }) => {
    test.setTimeout(15 * 60_000);
    const t = telefonoDelProyecto();
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, "preparar"), "falta el paso preparar");
    exigir(!hecho(c, "salida"), "la salida ya se registró: el tramo A va antes de `salida`");
    exigir(!hecho(c, `tramo-a ${t}`), `el tramo A del teléfono ${t} ya se hizo`);
    mismoDia(c);
    const tel = c.telefonos[t];
    const codigos = codigosDe(tel);
    exigir(codigos.length === RECIBIR, `el teléfono ${t} no trae ${RECIBIR} bultos`);

    const admin = await abrirAdmin(browser);
    let telefono: Telefonillo | undefined;
    try {
      // iPhone sin instalar: solo pide instalar (en Android no aplica).
      if (browserName === "webkit") await iphoneSinInstalarBloquea(browser);

      // Con red: entra, registra el teléfono y baja la ruta (los 5 bultos «Por recibir»).
      telefono = await abrirTelefono(perfil(carpeta, t), browserName);
      await ingresar(telefono.page, credencial(t));
      for (const codigo of codigos) await esperarEstado(telefono.page, codigo, "Por recibir");
      await esperarServiceWorker(telefono.page);
      await expect(contador(telefono.page, "Todo subido")).toBeVisible({ timeout: SUBIDA_MS });

      // Enlaces de la parada E1 (R41, emulado): solo que existan; abrir Maps/marcador/WhatsApp es de un teléfono real.
      await tocar(telefono.page, telefono.page.locator(`a[href="/parada/${tel.envios.E1.envio_id}"]`).first());
      await expect(telefono.page.getByRole("heading", { name: "Parada", exact: true })).toBeVisible();
      await expect(telefono.page.locator('a[href^="tel:"]').first()).toBeVisible();
      await expect(telefono.page.locator('a[href^="https://wa.me/"]').first()).toBeVisible();
      await expect(telefono.page.getByRole("link", { name: /Cómo llegar/ }).first()).toBeVisible();
      await volverAMiHoja(telefono.page);

      // Sin red: recibe sus 5 bultos escribiendo los códigos (la cámara real escanea Code128: HUMAN-UAT).
      await telefono.contexto.setOffline(true);
      for (const codigo of codigos) {
        await escribirCodigo(telefono.page, codigo);
        await esperarEstado(telefono.page, codigo, "Recibido (por subir)", 15_000);
      }
      await expect(contador(telefono.page, `${RECIBIR} por subir`)).toBeVisible();

      // «Cierre forzado» emulado: se cierra la página y se abre otra, todavía sin red (sale del service worker).
      await telefono.page.close();
      telefono.page = await telefono.contexto.newPage();
      await abrirMiHoja(telefono.page);
      await expect(contador(telefono.page, `${RECIBIR} por subir`)).toBeVisible();
      for (const codigo of codigos) await esperarEstado(telefono.page, codigo, "Recibido (por subir)", 15_000);

      // Con red: «Todo subido» y una recepción por bulto en la API.
      await telefono.contexto.setOffline(false);
      await todoSubido(telefono.page);
      for (const codigo of codigos) await esperarEstado(telefono.page, codigo, "Recibido", SUBIDA_MS);
      for (const b of bultosDe(tel)) {
        expect(custodiasDe(await eventosDelEnvio(admin.page, b.envio_id), b.id), `${t} ${b.codigo}: una recepción`).toHaveLength(1);
      }

      // «Reenviar lo último» (lista guiada, solo dev): todo vuelve duplicado y no hay eventos nuevos.
      const antes = await eventosDeLaCorrida(admin.page, tel);
      await telefono.page.goto("/lista-guiada");
      await expect(telefono.page.getByRole("heading", { name: "Prueba guiada" })).toBeVisible({ timeout: 20_000 });
      await tocar(telefono.page, telefono.page.getByRole("button", { name: "Reenviar lo último", exact: true }));
      await expect(telefono.page.getByText(`Resultado: ${RECIBIR} duplicado · 0 aceptado · 0 rechazado`, { exact: true })).toBeVisible({
        timeout: SUBIDA_MS,
      });
      expect(await eventosDeLaCorrida(admin.page, tel), `${t}: el reenvío no crea eventos`).toBe(antes);
      const persistente = await telefono.page.evaluate(async () => (await navigator.storage?.persisted?.()) ?? null);

      anotar(
        carpeta,
        leerCorrida(carpeta),
        `tramo-a ${t}: OK emulado=${browserName} recepciones=${RECIBIR} reapertura_sin_red=si todo_subido=si ` +
          `reenvio=${RECIBIR}_duplicado persist_emulado=${persistente}`,
      );
    } finally {
      await telefono?.contexto.close();
      await admin.contexto.close();
    }
  });
});

test.describe("tramo-b: el guion sin señal y E4 sin sincronizar", () => {
  test.skip(PASO !== "tramo-b", "otro paso");

  test("iniciar, E1 completa, E2 parcial, E3 novedad y segunda visita con cobro; sube todo; E4 queda en el teléfono", async ({
    browser,
    browserName,
  }) => {
    test.setTimeout(20 * 60_000);
    const t = telefonoDelProyecto();
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, `tramo-a ${t}`), `falta el tramo A del teléfono ${t}`);
    exigir(hecho(c, "salida"), "falta el paso salida");
    exigir(!hecho(c, "cerrar"), "las hojas ya se cerraron: el tramo B va antes de `cerrar`");
    exigir(!hecho(c, `tramo-b ${t}`), `el tramo B del teléfono ${t} ya se hizo`);
    mismoDia(c);
    const tel = c.telefonos[t];
    const env = (k: ClaveEnvio) => tel.envios[k];

    const admin = await abrirAdmin(browser);
    let telefono: Telefonillo | undefined;
    try {
      // E4 no puede estar entregado: si lo estuviera no habría conflicto.
      const e4 = await envioDetalle(admin.page, env("E4").envio_id);
      exigir(e4.bultos.every((b) => b.estado !== "ENTREGADO"), `teléfono ${t}: E4 ya está entregado`);

      // Con red: «Mi hoja» con la hoja en curso (la salida la registró `salida`).
      telefono = await abrirTelefono(perfil(carpeta, t), browserName);
      const { page, contexto } = telefono;
      await abrirMiHoja(page);
      await tocar(page, page.getByRole("button", { name: "Actualizar", exact: true }));
      await expect(botonIniciar(page)).toBeEnabled({ timeout: 30_000 });
      await todoSubido(page);
      await esperarServiceWorker(page);

      // Sin red: el guion.
      await contexto.setOffline(true);
      await tocar(page, botonIniciar(page));
      for (const codigo of codigosDe(tel)) await esperarEstado(page, codigo, "En ruta · por subir", 15_000);

      // E1: entrega completa con foto y firma.
      await abrirDesdeParada(page, env("E1").envio_id, "Entregar");
      await completarEntrega(page, "Receptor Simulacro E1", false);
      await esperarEstado(page, env("E1").bultos[0]!.codigo, "Entregado · por subir", 15_000);

      // E2: parcial, se desmarca el segundo bulto.
      const [e2a, e2b] = env("E2").bultos;
      await abrirDesdeParada(page, env("E2").envio_id, "Entregar");
      await tocar(page, page.getByRole("checkbox", { name: new RegExp(`^${e2b!.codigo} · bulto`) }));
      await expect(page.getByText("Entrega parcial: 1 de 2 bultos. Los demás siguen contigo.")).toBeVisible();
      await completarEntrega(page, "Receptor Simulacro E2", false);
      await esperarEstado(page, e2a!.codigo, "Entregado · por subir", 15_000);
      await esperarEstado(page, e2b!.codigo, "En ruta · por subir", 15_000);

      // E3: novedad con foto y fecha acordada; después, segunda visita con el cobro.
      const fecha = await novedadConFecha(page, env("E3").envio_id);
      await esperarEstado(page, env("E3").bultos[0]!.codigo, "Novedad · por subir", 15_000);
      await abrirDesdeParada(page, env("E3").envio_id, "Entregar");
      await completarEntrega(page, "Receptor Simulacro E3", true);
      await esperarEstado(page, env("E3").bultos[0]!.codigo, "Entregado · por subir", 15_000);

      // Con red: sube todo lo anterior (incluida la RUTA_INICIADA de E4), sin fotos por subir.
      await contexto.setOffline(false);
      await todoSubido(page);
      for (const k of ["E1", "E3"] as const) {
        await expect.poll(async () => (await envioDetalle(admin.page, env(k).envio_id)).estado_operativo, { timeout: SUBIDA_MS }).toBe("ENTREGADO");
      }
      await expect.poll(async () => (await envioDetalle(admin.page, env("E2").envio_id)).estado_operativo, { timeout: SUBIDA_MS }).toBe("ENTREGADO_PARCIAL");
      const iniciadaE4 = (await envioDetalle(admin.page, env("E4").envio_id)).eventos.filter((e) => e.tipo === "RUTA_INICIADA");
      expect(iniciadaE4.length, `${t} E4: la RUTA_INICIADA subió antes del cierre`).toBeGreaterThanOrEqual(1);

      // Otra vez sin red: E4 con cobro, foto y firma, y NO se sube.
      await contexto.setOffline(true);
      await abrirDesdeParada(page, env("E4").envio_id, "Entregar");
      await completarEntrega(page, "Receptor Simulacro E4", true);
      await esperarEstado(page, env("E4").bultos[0]!.codigo, "Entregado · por subir", 15_000);
      // La cabecera dice «1 por subir · N fotos por subir»: la ENTREGA de E4 y su foto y firma siguen en el teléfono.
      await expect(contador(page, /^1 por subir\b/)).toBeVisible();
      // El teléfono se apaga sin red: la cola con E4 queda en el perfil hasta el tramo C.
      await contexto.close();
      telefono = undefined;

      const e4Despues = await envioDetalle(admin.page, env("E4").envio_id);
      expect(e4Despues.eventos.filter((e) => e.tipo === "INTENTO_EXITOSO"), `${t} E4: la entrega no subió`).toHaveLength(0);
      anotar(
        carpeta,
        leerCorrida(carpeta),
        `tramo-b ${t}: OK emulado=${browserName} E1=ENTREGADO E2=ENTREGADO_PARCIAL E3=novedad+segunda_visita+cobro ${fecha} ` +
          "firma_borrada_y_repetida=si E4=en_cola_sin_subir",
      );
    } finally {
      await telefono?.contexto.close();
      await admin.contexto.close();
    }
  });
});

test.describe("tramo-c: volver la señal y ver el conflicto", () => {
  test.skip(PASO !== "tramo-c", "otro paso");

  test("E4 rechazada HOJA_CERRADA: «El coordinador lo revisa», las fotos suben y «Entendido» solo quita el aviso", async ({
    browser,
    browserName,
  }) => {
    test.setTimeout(12 * 60_000);
    const t = telefonoDelProyecto();
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, `tramo-b ${t}`), `falta el tramo B del teléfono ${t}`);
    exigir(hecho(c, "cerrar"), "falta el paso cerrar");
    exigir(!hecho(c, `tramo-c ${t}`), `el tramo C del teléfono ${t} ya se hizo`);
    const tel = c.telefonos[t];
    const e4 = tel.envios.E4;
    const codigoE4 = e4.bultos[0]!.codigo;

    const admin = await abrirAdmin(browser);
    let telefono: Telefonillo | undefined;
    try {
      // Con red: el teléfono se abre y sube la cola; se guarda la respuesta del lote que lleva la ENTREGA.
      telefono = await abrirTelefono(perfil(carpeta, t), browserName);
      const { page } = telefono;
      const lotes: Request[] = [];
      page.on("request", (req) => {
        if (new URL(req.url()).pathname === RUTA_SYNC && req.method() === "POST") lotes.push(req);
      });
      await abrirMiHoja(page);
      const aviso = page.getByRole("button", { name: /no se pudo subir|no se pudieron subir/ });
      await expect(aviso).toBeVisible({ timeout: SUBIDA_MS });

      const conEntrega = lotes.filter((req) => (req.postDataJSON() as { items: { tipo: string }[] }).items.some((i) => i.tipo === "ENTREGA"));
      expect(conEntrega.length, `${t}: el teléfono subió el lote con la ENTREGA de E4`).toBeGreaterThanOrEqual(1);
      const respuesta = await conEntrega[0]!.response();
      const cuerpo = (await respuesta!.json()) as { items: { id: string; resultado: string; motivo: string | null; conflicto?: boolean }[] };
      const item = (conEntrega[0]!.postDataJSON() as { items: { id: string; tipo: string }[] }).items.find((i) => i.tipo === "ENTREGA")!;
      expect(cuerpo.items.find((i) => i.id === item.id)).toMatchObject({ resultado: "rechazado", motivo: "HOJA_CERRADA", conflicto: true });

      // Un conflicto del envío, y sus fotos suben igual (0 pendientes).
      const conflictos = await conflictoDelEnvio(admin.page, e4.envio_id);
      expect(conflictos, `${t} E4: un conflicto`).toHaveLength(1);
      const cf = conflictos[0]!;
      expect(`${cf.tipo}:${cf.motivo}:${cf.estado}`).toBe("ENTREGA:HOJA_CERRADA:ABIERTO");
      await expect.poll(async () => (await detalleConflicto(admin.page, cf.id)).evidencias_pendientes, { timeout: SUBIDA_MS }).toBe(0);

      // «No se pudo subir»: el aviso de E4 dice que lo revisa el coordinador; «Entendido» solo lo quita.
      await tocar(page, aviso);
      const seccion = page.getByRole("region", { name: "No se pudo subir" });
      await expect(seccion).toBeVisible();
      await expect(seccion.getByRole("status").filter({ hasText: LO_REVISA })).toBeVisible();
      await tocar(page, seccion.getByRole("button", { name: `Entendido ${codigoE4}` }));
      await expect(page.getByText(LO_REVISA, { exact: true })).toHaveCount(0);
      await expect(page.getByRole("button", { name: /no se pudo subir|no se pudieron subir/ })).toHaveCount(0);
      await todoSubido(page);

      anotar(
        carpeta,
        leerCorrida(carpeta),
        `tramo-c ${t}: OK emulado=${browserName} E4=rechazado_HOJA_CERRADA conflicto=${cf.id} lo_revisa=si fotos_pendientes=0 entendido=si`,
      );
    } finally {
      await telefono?.contexto.close();
      await admin.contexto.close();
    }
  });
});
