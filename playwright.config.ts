import os from "node:os";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

const web = process.env.BASE_URL_WEB ?? "http://localhost:5173";
const driver = process.env.BASE_URL_DRIVER ?? "http://localhost:5174";

// Urabá: misma geolocalización en todas las pruebas de la PWA.
const geolocalizacion = { latitude: 7.8839, longitude: -76.6273 };
// Cámara falsa de Chromium: reproduce un código de barras Code 128 (fixture del plan 08).
const camaraFalsa = {
  args: [
    "--use-fake-ui-for-media-stream",
    "--use-fake-device-for-media-stream",
    `--use-file-for-fake-video-capture=${path.resolve(__dirname, "e2e/fixtures/codigo128.y4m")}`,
  ],
};

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  retries: process.env.CI ? 2 : 0,
  reporter: [["html", { open: "never" }], ["list"]],
  expect: {
    // Ruta compartida sin {projectName}: sitio-preview compara contra la línea base de sitio-prod.
    toHaveScreenshot: {
      pathTemplate: "{testDir}/__visual__/{testFilePath}/{arg}{ext}",
      maxDiffPixelRatio: 0.01,
      animations: "disabled",
    },
  },
  use: { trace: "off", video: "off", screenshot: "only-on-failure", locale: "es-CO", timezoneId: "America/Bogota" },
  projects: [
    {
      name: "setup",
      testMatch: /auth\.setup\.ts/,
      use: { baseURL: web },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    {
      name: "local",
      dependencies: ["setup"],
      testMatch: [/smoke/, /login/, /worker/, /consola-sesion/, /selector-cuenta\.spec/, /prototipo-consola/, /recepcion\.spec/, /captura-envio\.spec/, /bodega\.spec/, /rutas\.spec/, /cierre-ruta\.spec/, /devoluciones\.spec/, /reportes\.spec/, /pqr\.spec/, /operacion\.spec/, /cruce\.spec/, /tarifas\.spec/],
      use: { ...devices["Desktop Chrome"], baseURL: web },
      metadata: { driver },
    },
    {
      name: "local-driver",
      testMatch: [/driver-offline/, /driver-hoja/, /driver-sin-red\.spec/, /driver-entrega-sin-red\.spec/, /driver-novedad-sin-red\.spec/, /driver-conflicto-sin-red\.spec/],
      use: {
        ...devices["Pixel 7"],
        baseURL: driver,
        permissions: ["camera", "geolocation"],
        geolocation: geolocalizacion,
        launchOptions: camaraFalsa,
      },
    },
    {
      // WebKit con el perfil de iPhone: compuertas sin red de 3.2, de entrega 3.3 y de novedad 3.4 (D-19); la prueba real en el teléfono es de campo (3.5).
      // Los specs fijan navigator.standalone = true (e2e/driver-sesion.ts, Pitfall 3) para pasar la pantalla de instalar.
      name: "local-driver-webkit",
      testMatch: [/driver-sin-red\.spec/, /driver-entrega-sin-red\.spec/, /driver-novedad-sin-red\.spec/, /driver-conflicto-sin-red\.spec/],
      use: { ...devices["iPhone 15"], baseURL: driver, permissions: ["geolocation"], geolocation: geolocalizacion },
    },
    {
      name: "preview",
      dependencies: ["setup"],
      testMatch: [/smoke/, /login/, /consola-sesion/],
      use: { ...devices["Desktop Chrome"], baseURL: web },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    {
      name: "dev",
      dependencies: ["setup"],
      testMatch: [/smoke/, /login/, /worker/, /consola-sesion/, /selector-cuenta\.spec/, /prototipo-consola/, /envios-api/, /importaciones-api/, /seguimiento-api/, /liquidacion-api/, /rls-externos/, /consola-custodia/, /recepcion\.spec/, /captura-envio\.spec/, /bodega\.spec/, /rutas\.spec/, /cierre-ruta\.spec/, /devoluciones\.spec/, /reportes\.spec/, /pqr\.spec/, /operacion\.spec/, /cruce\.spec/, /tarifas\.spec/],
      use: { ...devices["Desktop Chrome"], baseURL: web },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    {
      // chromium: D-13 se prueba en chromium; la prueba real en iPhone es de la fase 0.3.
      name: "dev-driver",
      testMatch: [/driver-offline/, /driver-hoja/, /driver-sin-red\.spec/, /driver-entrega-sin-red\.spec/, /driver-novedad-sin-red\.spec/, /driver-conflicto-sin-red\.spec/],
      use: {
        ...devices["Pixel 7"],
        baseURL: driver,
        permissions: ["camera", "geolocation"],
        geolocation: geolocalizacion,
        launchOptions: camaraFalsa,
      },
      metadata: { bypassEnv: "VERCEL_BYPASS_DRIVER" },
    },
    {
      // Compuerta sin red de 3.2 en WebKit (D-19) contra dev, con su propio repartidor (4, Pitfall 11).
      name: "dev-driver-webkit",
      testMatch: [/driver-sin-red\.spec/, /driver-entrega-sin-red\.spec/, /driver-novedad-sin-red\.spec/],
      use: { ...devices["iPhone 15"], baseURL: driver, permissions: ["geolocation"], geolocation: geolocalizacion },
      metadata: { bypassEnv: "VERCEL_BYPASS_DRIVER" },
    },
    // Consola real de IMILE (fase 1.5): recorre repartidores, liquidación y cierre con datos reales de dev, así que no deja
    // capturas, trazas ni video y la salida de Playwright va fuera del repo (T-01.5-48). Sirve a local y a dev según
    // BASE_URL_WEB; `e2e` y `e2e:dev` lo incluyen.
    {
      name: "consola-imile",
      dependencies: ["setup"],
      testMatch: /consola-imile/,
      outputDir: path.join(os.tmpdir(), "lucg-consola-imile"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta H1 por la consola (plan 1.5-13, D-12): se corre a mano, una vez; NO entra a dev, e2e:dev ni CI (Pitfalls 6 y 7).
    // Capturas, trazas y video apagados y salida de Playwright fuera del repo: ven datos reales (T-01.5-50, T-01.5-62).
    {
      name: "compuerta-dev",
      dependencies: ["setup"],
      testMatch: /compuerta-dev\.spec/,
      timeout: 30 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta de la fase 2.1 (D-22), por pasos con COMPUERTA_PASO: se corre a mano; NO entra a dev, e2e:dev ni CI
    // (T-2.1-77). Correos y token solo por variables privadas; sin capturas, trazas ni video y salida fuera del repo (T-2.1-76).
    {
      name: "compuerta-dev-2-1",
      dependencies: ["setup"],
      testMatch: /compuerta-2-1\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-2-1"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta H2 de la fase 2.3 (D-15), pasos preparar y verificar con COMPUERTA_PASO: se corre a mano con
    // scripts/compuerta-2-3.sh; NO entra a dev, e2e:dev ni CI. La dirección del simulacro solo por SIMULACRO_CORREO; sin
    // capturas, trazas ni video y salida fuera del repo (T-2.3-79).
    {
      name: "compuerta-dev-2-3",
      dependencies: ["setup"],
      testMatch: /compuerta-2-3\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-2-3"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta de la fase 2.4 (D-10), pasos preparar, escanear y verificar con COMPUERTA_PASO: se corre a mano con
    // scripts/compuerta-2-4.sh, que entre pasos lee los PDF con zxing; NO entra a dev, e2e:dev ni CI. Sin capturas,
    // trazas ni video y salida fuera del repo (T-2.4-46).
    {
      name: "compuerta-dev-2-4",
      dependencies: ["setup"],
      testMatch: /compuerta-2-4\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-2-4"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta de la fase 2.5 (D-19): se corre a mano con scripts/compuerta-2-5.sh; NO entra a dev, e2e:dev ni CI. Sin
    // capturas, trazas ni video y salida fuera del repo (T-2.5-58).
    {
      name: "compuerta-dev-2-5",
      dependencies: ["setup"],
      testMatch: /compuerta-2-5\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-2-5"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta de la fase 3.1 (consola, driver y API de dev con dos repartidores del simulacro): se corre a mano con
    // scripts/compuerta-3-1.sh; NO entra a dev, e2e:dev ni CI. El driver va en su propio contexto (BASE_URL_DRIVER,
    // VERCEL_BYPASS_DRIVER). Sin capturas, trazas ni video y salida fuera del repo (T-3.1-72).
    {
      name: "compuerta-dev-3-1",
      dependencies: ["setup"],
      testMatch: /compuerta-3-1\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-3-1"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta H3 de la fase 3.5 (D-11..D-14: consola y API de dev con el coordinador y los repartidores del simulacro,
    // teléfonos reales entre pasos): se corre a mano con scripts/compuerta-3-5.sh; NO entra a dev, e2e:dev ni CI. Sin
    // capturas, trazas ni video y salida fuera del repo (T-3.5-54).
    {
      name: "compuerta-dev-3-5",
      dependencies: ["setup"],
      testMatch: /compuerta-3-5\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-3-5"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Compuerta de la fase 4.4 (cruce diario, D-21): se corre a mano con scripts/compuerta-4-4.sh; NO entra a dev, e2e:dev ni
    // CI. Sin capturas, trazas ni video y salida fuera del repo.
    {
      name: "compuerta-dev-4-4",
      dependencies: ["setup"],
      testMatch: /compuerta-4-4(-jornada)?\.spec/,
      timeout: 10 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-4-4"),
      use: { ...devices["Desktop Chrome"], baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Capturas de las guías en PDF (D-11): SOLO contra la base local con datos ficticios; consola a 1024 px.
    {
      name: "guias-capturas",
      dependencies: ["setup"],
      testMatch: /guias-capturas/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1024, height: 900 }, deviceScaleFactor: 2, baseURL: web },
    },
    // Teléfonos emulados de la compuerta H3 de 3.5 (plan 23; decisión del 2026-12-22: no hay teléfonos reales, D-13
    // sustituida): tramos A, B y C contra el driver de dev con los repartidores del simulacro, A = Pixel 7 (Chromium, cámara
    // falsa y GPS) y B = iPhone 15 (WebKit, GPS). El spec abre su propio contexto persistente en <salida>/perfil-a|b para
    // que la cola de Dexie sobreviva entre pasos. Se corre a mano con scripts/compuerta-3-5.sh tramo-a|tramo-b|tramo-c
    // (--workers=1); NO entra a dev, e2e:dev ni CI. Sin capturas, trazas ni video y salida fuera del repo (T-3.5-54).
    {
      name: "compuerta-dev-3-5-a",
      testMatch: /compuerta-3-5-telefonos\.spec/,
      timeout: 15 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-3-5-a"),
      use: {
        ...devices["Pixel 7"],
        baseURL: driver,
        permissions: ["camera", "geolocation"],
        geolocation: geolocalizacion,
        launchOptions: camaraFalsa,
        screenshot: "off",
        trace: "off",
        video: "off",
      },
      metadata: { bypassEnv: "VERCEL_BYPASS_DRIVER" },
    },
    {
      name: "compuerta-dev-3-5-b",
      testMatch: /compuerta-3-5-telefonos\.spec/,
      timeout: 15 * 60_000,
      outputDir: path.join(os.tmpdir(), "lucg-compuerta-dev-3-5-b"),
      use: {
        ...devices["iPhone 15"],
        baseURL: driver,
        permissions: ["geolocation"],
        geolocation: geolocalizacion,
        screenshot: "off",
        trace: "off",
        video: "off",
      },
      metadata: { bypassEnv: "VERCEL_BYPASS_DRIVER" },
    },
    // Lighthouse de /consola/imile con sesión en dev (D-14): se corre a mano; NO entra a dev, e2e:dev ni CI. El spec lanza
    // su propio Chromium persistente y deja los JSON solo en LIGHTHOUSE_SALIDA_PRIVADA (fuera del repo).
    {
      name: "lighthouse-dev",
      dependencies: ["setup"],
      testMatch: /lighthouse-consola/,
      // Dos corridas de hasta 120 s cada una, más la descarga de lighthouse con dlx y la carga con sesión.
      timeout: 600_000,
      outputDir: path.join(os.tmpdir(), "lucg-lighthouse-dev"),
      use: { baseURL: web, screenshot: "off", trace: "off", video: "off" },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    // Capturas de la consola con fixtures y SOLO contra la base local (D-14); nunca contra dev.
    {
      name: "consola-capturas",
      dependencies: ["setup"],
      testMatch: /consola-capturas/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, baseURL: web },
    },
    {
      name: "consola-capturas-movil",
      // Después del escritorio: ambos preparan los mismos datos en la misma base y no pueden correr a la vez.
      dependencies: ["setup", "consola-capturas"],
      testMatch: /consola-capturas/,
      use: { ...devices["Pixel 7"], baseURL: web },
    },
    // Capturas del acta de la fase 0.3 (no forman parte de e2e:dev).
    {
      name: "acta-consola",
      dependencies: ["setup"],
      testMatch: /acta-pantallas/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 }, baseURL: web, geolocation: geolocalizacion },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    {
      name: "acta-consola-movil",
      dependencies: ["setup"],
      testMatch: /acta-pantallas/,
      use: { ...devices["Pixel 7"], baseURL: web, geolocation: geolocalizacion },
      metadata: { bypassEnv: "VERCEL_BYPASS_WEB" },
    },
    {
      // Línea base visual: sitio público en producción (solo lectura, sin secreto).
      name: "sitio-prod",
      testMatch: /sitio-visual/,
      use: {
        ...devices["Desktop Chrome"],
        baseURL: process.env.BASE_URL_SITE_PROD ?? "https://lucglogistics.com",
        contextOptions: { reducedMotion: "reduce" },
      },
    },
    {
      name: "sitio-preview",
      testMatch: /sitio-visual/,
      use: {
        ...devices["Desktop Chrome"],
        baseURL: process.env.BASE_URL_SITE_PREVIEW ?? "http://localhost:3000",
        contextOptions: { reducedMotion: "reduce" },
      },
      metadata: { bypassEnv: "VERCEL_BYPASS_SITE" },
    },
  ],
});
