import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "./bypass";
import { ESTADOS_PANTALLA, PANTALLAS_PWA } from "./pantallas-pwa";

// Prueba emulada de la PWA del repartidor (D-05, D-12, D-14, D-03): sin red, compresión, escáner, estados y accesibilidad.
// Las credenciales salen de variables de entorno y nunca se imprimen. La prueba real en teléfonos es de campo.
const FOTO = "e2e/fixtures/foto-exif6.jpg";

function credenciales(): { usuario: string; clave: string; supabaseUrl: string; apikey: string } | null {
  const usuario = process.env.E2E_USER_REPARTIDOR ?? process.env.E2E_USER_ADMIN;
  const clave = process.env.E2E_PASS_REPARTIDOR ?? process.env.E2E_PASS_ADMIN;
  const supabaseUrl = process.env.E2E_SUPABASE_URL;
  const apikey = process.env.E2E_SUPABASE_PUBLISHABLE_KEY;
  return usuario && clave && supabaseUrl && apikey ? { usuario, clave, supabaseUrl, apikey } : null;
}

test.beforeEach(() => {
  test.skip(!credenciales(), "faltan E2E_USER_REPARTIDOR/E2E_PASS_REPARTIDOR (o E2E_USER_ADMIN/E2E_PASS_ADMIN) y E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY");
});

/**
 * Obtiene la sesión de Supabase por API y la deja en el almacenamiento local de la PWA, como el resto de los e2e
 * (auth.setup.ts): así la contraseña no pasa por una acción de página y no queda en el reporte (T-00.3-47).
 * Luego registra el teléfono y espera la ruta descargada.
 */
async function entrarYDescargar(page: Page): Promise<void> {
  const c = credenciales()!;
  const r = await page.request.post(`${c.supabaseUrl}/auth/v1/token?grant_type=password`, {
    headers: { apikey: c.apikey },
    data: { email: c.usuario, password: c.clave },
  });
  if (!r.ok()) throw new Error(`login por API: HTTP ${r.status()}`);
  const sesion = await r.json();
  sesion.expires_at ??= Math.floor(Date.now() / 1000) + sesion.expires_in;
  const llave = `sb-${new URL(c.supabaseUrl).hostname.split(".")[0]}-auth-token`;
  await page.goto("/prototipo/ingreso");
  // El service worker se activa antes de tocar nada: así no recarga la página en medio del flujo.
  await esperarServiceWorker(page);
  await page.evaluate(([k, v]) => localStorage.setItem(k, v), [llave, JSON.stringify(sesion)]);
  await page.goto("/prototipo/dispositivo");
  await page.getByRole("button", { name: "Registrar este teléfono" }).click();
  await page.getByRole("button", { name: "Ir a mi ruta de hoy" }).click();
  await expect(page.getByRole("heading", { name: "Mi ruta de hoy" })).toBeVisible();
  await expect(page.getByText(/10 paradas · 12 bultos/)).toBeVisible({ timeout: 20_000 });
}

/** Espera el service worker activo controlando la página; recarga con red si hace falta. */
async function esperarServiceWorker(page: Page): Promise<void> {
  // En WebKit `ready` a veces no resuelve en la primera carga: se acota y se recarga una vez con red.
  const listo = () =>
    page.evaluate(() => Promise.race([navigator.serviceWorker.ready.then(() => true), new Promise<boolean>((ok) => setTimeout(() => ok(false), 10_000))]));
  if (!(await listo())) {
    await page.reload();
    await listo();
  }
  if (!(await page.evaluate(() => navigator.serviceWorker.controller !== null))) await page.reload();
  expect(await page.evaluate(() => navigator.serviceWorker.controller !== null)).toBe(true);
}

/** Abre la parada `indice` desde «Mi ruta de hoy» (navegación dentro de la app, sirve sin red). */
async function abrirParada(page: Page, indice: number): Promise<void> {
  await expect(page.getByRole("heading", { name: "Mi ruta de hoy" })).toBeVisible();
  await page.locator('a[href*="/prototipo/parada/"]').nth(indice).click();
  await expect(page.getByRole("button", { name: "Entregar", exact: true })).toBeVisible();
}

/** Una entrega completa: receptor, nombre, firma dibujada y foto. Termina con el aviso de guardado y la vuelta a la ruta. */
async function hacerEntrega(page: Page, indice: number, conFoto: boolean): Promise<void> {
  await abrirParada(page, indice);
  await page.getByRole("button", { name: "Entregar", exact: true }).click();
  await page.getByRole("radio", { name: "Destinatario", exact: true }).click();
  await page.getByLabel("Nombre de quien recibe").fill(`Receptor de prueba ${indice + 1}`);
  const lienzo = page.locator("canvas");
  await lienzo.scrollIntoViewIfNeeded();
  const caja = (await lienzo.boundingBox())!;
  await page.mouse.move(caja.x + 30, caja.y + 120);
  await page.mouse.down();
  await page.mouse.move(caja.x + 90, caja.y + 60, { steps: 6 });
  await page.mouse.move(caja.x + 150, caja.y + 130, { steps: 6 });
  await page.mouse.move(caja.x + 220, caja.y + 70, { steps: 6 });
  await page.mouse.up();
  if (conFoto) {
    await page.locator('input[type="file"]').setInputFiles(FOTO);
    await expect(page.getByText("1 foto", { exact: true })).toBeVisible();
  }
  await page.getByRole("button", { name: "Confirmar entrega" }).click();
  await expect(page.getByText(/Entrega guardada/)).toBeVisible();
  // Éxito: la app vuelve sola a la ruta a los 2,5 s; se espera ese regreso antes de seguir.
  await expect(page.getByRole("heading", { name: "Mi ruta de hoy" })).toBeVisible({ timeout: 10_000 });
}

test.describe("PWA: escáner sin red", () => {
  test.skip(({ browserName }) => browserName !== "chromium", "la cámara falsa es de Chromium");

  test("escaner sin red", async ({ page, context }) => {
    const pedidas: string[] = [];
    page.on("request", (r) => pedidas.push(r.url()));
    await entrarYDescargar(page);
    await esperarServiceWorker(page);
    await context.setOffline(true);
    await page.getByRole("button", { name: "Recibir bultos" }).click();
    await expect(page.getByText("Bulto recibido", { exact: true })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText("1 de 12 bultos recibidos")).toBeVisible();
    await context.setOffline(false);
    expect(pedidas.filter((u) => u.includes("jsdelivr"))).toEqual([]);
  });
});

test.describe("PWA: entregas sin red", () => {
  test("entregas sin red y sincronización", async ({ page, context, browserName }) => {
    test.setTimeout(180_000);
    await entrarYDescargar(page);
    await esperarServiceWorker(page);
    await context.setOffline(true);
    for (let i = 0; i < 3; i++) await hacerEntrega(page, i, true);

    // Sobrevive a una recarga sin red.
    await page.reload();
    await expect(page.getByRole("heading", { name: "Mi ruta de hoy" })).toBeVisible();
    await expect(page.getByTestId("contador-pendientes")).toContainText("3 por sincronizar");

    // Al volver la red se sincroniza sin duplicados.
    await context.setOffline(false);
    await page.getByTestId("contador-pendientes").click();
    await expect(page.getByRole("heading", { name: "Sincronización" })).toBeVisible();
    await page.getByRole("button", { name: "Sincronizar ahora" }).click();
    await expect(page.getByText("Todo sincronizado.", { exact: true })).toBeVisible({ timeout: 40_000 });
    await expect(page.getByText("Fotos por subir", { exact: true }).locator("xpath=preceding-sibling::dd")).toHaveText("0", { timeout: 40_000 });
    await expect(page.getByTestId("contador-pendientes")).toContainText("Todo sincronizado");

    // Reenvío de los últimos 10 eventos: el servidor responde duplicado.
    await page.goto("/prototipo/prueba");
    await expect(page.getByRole("heading", { name: "Prueba de campo" })).toBeVisible();
    await page.getByRole("button", { name: "Reenviar los últimos 10 eventos", exact: true }).click();
    await page.getByRole("button", { name: "Reenviar 10 eventos" }).click();
    await expect(page.getByText(/3 duplicado · 0 aceptado/)).toBeVisible({ timeout: 20_000 });
    test.info().annotations.push({ type: "navegador", description: browserName });
  });
});

test.describe("PWA: compresión de fotos", () => {
  test("compresion", async ({ page, context }) => {
    test.setTimeout(120_000);
    await entrarYDescargar(page);
    await esperarServiceWorker(page);
    await context.setOffline(true);
    await hacerEntrega(page, 0, true);
    const foto = await page.evaluate(async () => {
      const base = await new Promise<IDBDatabase>((ok, mal) => {
        const r = indexedDB.open("lucg-driver");
        r.onsuccess = () => ok(r.result);
        r.onerror = () => mal(r.error);
      });
      const filas = await new Promise<{ clase: string; datos: ArrayBuffer; bytes: number }[]>((ok, mal) => {
        const r = base.transaction("fotos_pendientes").objectStore("fotos_pendientes").getAll();
        r.onsuccess = () => ok(r.result);
        r.onerror = () => mal(r.error);
      });
      const f = filas.filter((x) => x.clase === "foto").at(-1)!;
      const bytes = new Uint8Array(f.datos);
      let tieneExif = false;
      for (let i = 0; i < bytes.length - 3; i++) {
        if (bytes[i] === 0x45 && bytes[i + 1] === 0x78 && bytes[i + 2] === 0x69 && bytes[i + 3] === 0x66) tieneExif = true;
      }
      const imagen = await createImageBitmap(new Blob([f.datos], { type: "image/jpeg" }));
      return { bytes: f.bytes, ancho: imagen.width, alto: imagen.height, jpeg: bytes[0] === 0xff && bytes[1] === 0xd8, tieneExif };
    });
    expect(foto.jpeg).toBe(true);
    expect(foto.bytes).toBeLessThanOrEqual(307200);
    expect(Math.max(foto.ancho, foto.alto)).toBeLessThanOrEqual(1600);
    // La foto original es apaisada (2400x1600) con orientación 6: aplicada, queda vertical.
    expect(foto.alto).toBeGreaterThan(foto.ancho);
    expect(foto.tieneExif).toBe(false);
    await context.setOffline(false);
  });
});

test.describe("PWA: cierre de ruta y lista guiada", () => {
  test.skip(({ browserName }) => browserName !== "chromium", "solo Chromium");

  test("cierre de ruta con faltantes y paso de la lista guiada llegan a dev", async ({ page }) => {
    test.setTimeout(120_000);
    await entrarYDescargar(page);
    await page.goto("/prototipo/prueba");
    await expect(page.getByRole("heading", { name: "Prueba de campo" })).toBeVisible();
    await page.getByRole("button", { name: "Marcar paso como hecho" }).click();
    await expect(page.getByRole("checkbox", { name: /Activar modo avión · \d{2}:\d{2}/ })).toBeChecked();
    await page.getByRole("button", { name: "Sí", exact: true }).click();
    await expect(page.getByText(/Respuesta guardada a las/)).toBeVisible();

    await page.goto("/prototipo/cierre");
    await expect(page.getByRole("heading", { name: "Cerrar ruta", level: 1 })).toBeVisible();
    // La cámara falsa lee LUCG-PRUEBA-01-1: queda 1 devuelto y 11 sin escanear.
    await expect(page.getByText("1 de 12 escaneados")).toBeVisible({ timeout: 20_000 });
    await page.getByRole("button", { name: "Cerrar ruta", exact: true }).click();
    const dialogo = page.getByRole("dialog");
    await expect(dialogo.getByText("¿Marcar 11 bultos como faltantes?")).toBeVisible();
    await dialogo.getByRole("button", { name: "Marcar como faltante" }).click();
    await expect(page.getByText("Ruta cerrada.", { exact: true })).toBeVisible();

    // PASO_PRUEBA, la respuesta del sol y CIERRE_RUTA salen de la cola.
    await page.goto("/prototipo/cola");
    await page.getByRole("button", { name: "Sincronizar ahora" }).click();
    await expect(page.getByText("Todo sincronizado.", { exact: true })).toBeVisible({ timeout: 30_000 });
    await expect(page.getByTestId("contador-pendientes")).toContainText("Todo sincronizado");
  });
});

test.describe("PWA: estados de pantalla (D-03)", () => {
  test.skip(({ browserName }) => browserName !== "chromium", "solo Chromium");

  for (const pantalla of PANTALLAS_PWA) {
    for (const estado of ESTADOS_PANTALLA) {
      const celda = pantalla.estados[estado];
      if (!celda || celda === "N/A") continue;
      test(`estados de pantalla: ${pantalla.id} ${estado}`, async ({ page }) => {
        test.setTimeout(90_000);
        await entrarYDescargar(page);
        const id = (await page.locator('a[href*="/prototipo/parada/"]').first().getAttribute("href"))!.split("/").pop()!;
        await page.goto(`${pantalla.ruta.replace(":id", id)}?demo=${estado}`);
        const texto = page.getByText(celda.texto).first();
        if (estado === "cargando") await expect(texto).toBeAttached();
        else await expect(texto).toBeVisible();
        if (estado === "sin-conexion") {
          // Entrega, novedad y recepción siguen activas sin red.
          const accion = { entrega: "Confirmar entrega", novedad: "Guardar novedad", recepcion: "Terminar recepción", cola: "Sincronizar ahora", cierre: "Cerrar ruta", prueba: "Marcar paso como hecho" }[pantalla.id];
          if (accion) await expect(page.getByRole("button", { name: accion })).toBeEnabled();
        }
      });
    }
  }
});

test.describe("PWA: accesibilidad", () => {
  test.skip(({ browserName }) => browserName !== "chromium", "solo Chromium");

  test("accesibilidad", async ({ page }) => {
    test.setTimeout(180_000);
    await entrarYDescargar(page);
    const id = (await page.locator('a[href*="/prototipo/parada/"]').first().getAttribute("href"))!.split("/").pop()!;
    const graves: string[] = [];
    for (const pantalla of PANTALLAS_PWA) {
      await page.goto(pantalla.ruta.replace(":id", id));
      await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
      const r = await new AxeBuilder({ page }).analyze();
      for (const v of r.violations) {
        if (v.impact === "serious" || v.impact === "critical") graves.push(`${pantalla.id}: ${v.id} (${v.impact}) ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`);
      }
    }
    expect(graves).toEqual([]);
  });
});
