import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion } from "./consola";
import { crearCuentaCruce, diaAtras, esperarDias, guiaLarga, importar, nuevaMarca, type Cuenta, type Fila } from "./cruce-datos";
import { claveSesion, sesionPorApi } from "./sesion";

// Cruce diario de punta a punta por la consola, con API, worker y base reales (N07, D-09; plan 04.4-21). Cada corrida usa
// su propia cuenta «IMILE E2E Cruce <corrida>» (T-4.4-46). Quien coordina es el usuario E2E_USER_COORDINADOR; sin sus
// variables (en dev no hay ese usuario) hace sus pasos el administrador y la prueba de lo que el coordinador no ve se
// salta. El caso de volumen corre solo en local.

const api = process.env.BASE_URL_API;
const correo = process.env.E2E_USER_COORDINADOR;
const clave = process.env.E2E_PASS_COORDINADOR;
const hayCoordinador = Boolean(correo && clave);
const ANCHOS = [360, 412, 1024, 1440];

/** Fecha corta como la escribe la consola: «23 dic 2026». */
const fecha = (dia: string) => {
  const [a, m, d] = dia.split("-").map(Number);
  return `${d} ${["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"][m! - 1]} ${a}`;
};

/** La página de quien coordina, con su propia sesión. */
const test = testConSesion.extend<{ coordinacion: Page }>({
  coordinacion: async ({ page, browser, baseURL, request }, use) => {
    if (!hayCoordinador) {
      await use(page);
      return;
    }
    const sesion = await sesionPorApi(request, { email: correo!, password: clave! });
    const contexto = await browser.newContext({
      baseURL,
      storageState: {
        cookies: [],
        origins: [
          {
            origin: new URL(baseURL!).origin,
            localStorage: [{ name: claveSesion(process.env.E2E_SUPABASE_URL!), value: JSON.stringify(sesion) }],
          },
        ],
      },
    });
    await use(await contexto.newPage());
    await contexto.close();
  },
});

test.use({ screenshot: "off", trace: "off", video: "off" });
test.setTimeout(240_000);

test.beforeEach(() => {
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  if (test.info().project.name === "dev") expect(api, "falta BASE_URL_API en el proyecto dev").toBeTruthy();
  test.skip(!api, "falta BASE_URL_API");
});

const lista = (page: Page, cuenta: Cuenta) => page.goto(`/consola/imile/cruce?cuenta=${cuenta.id}`);
const detalle = (page: Page, cuenta: Cuenta, dia: string) => page.goto(`/consola/imile/cruce/${dia}?cuenta=${cuenta.id}`);
const titulo = (page: Page, nombre: string) => page.getByRole("heading", { level: 1, name: nombre, exact: true });
/** El texto, dentro del contenido (el menú y los filtros repiten algunos). */
const texto = (page: Page, t: string | RegExp) => page.getByRole("main").getByText(t, { exact: true });
const filaDeDia = (page: Page, dia: string) =>
  page.getByRole("table", { name: "Días del cruce" }).getByRole("row").filter({ hasText: fecha(dia) });
const enfocado = (page: Page) => page.locator(":focus");

/** Ni la página ni el contenido se desplazan a lo ancho. */
async function sinDesplazamiento(page: Page, donde: string) {
  const sobra = await page.evaluate(() =>
    [document.documentElement, document.querySelector("main")!].map((e) => e.scrollWidth - e.clientWidth),
  );
  expect(sobra, `${donde}: píxeles de más a lo ancho (página, contenido)`).toEqual([0, 0]);
}

async function sinInfracciones(page: Page) {
  const { violations } = await new AxeBuilder({ page }).analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(" | ")}`)).toEqual([]);
}

/** Cada ancho de la UI-SPEC, sin desplazamiento de la página y sin infracciones de axe. */
async function revisar(page: Page, pantalla: string, ademas?: () => Promise<void>) {
  const antes = page.viewportSize()!;
  for (const width of ANCHOS) {
    await page.setViewportSize({ width, height: 900 });
    await sinDesplazamiento(page, `${pantalla} a ${width} px`);
    await ademas?.();
    await sinInfracciones(page);
  }
  await page.setViewportSize(antes);
}

/** El diálogo abierto cabe en la pantalla. */
async function cabe(page: Page, nombre: string) {
  const caja = await page.getByRole("dialog", { name: nombre }).boundingBox();
  const vista = page.viewportSize()!;
  expect(caja!.x).toBeGreaterThanOrEqual(0);
  expect(caja!.y).toBeGreaterThanOrEqual(0);
  expect(caja!.x + caja!.width).toBeLessThanOrEqual(vista.width);
  expect(caja!.y + caja!.height).toBeLessThanOrEqual(vista.height);
}

async function elegirCausa(page: Page, nombre: string) {
  await page.getByRole("dialog").getByRole("combobox", { name: "Causa", exact: true }).click();
  await page.getByRole("option", { name: nombre, exact: true }).click();
}

test.describe("cruce diario: un recorrido sobre una cuenta propia", () => {
  test.describe.configure({ mode: "serial" });

  // Tres días pasados: A sin diferencias, B con una guía que el importador rechaza y C sin diferencias.
  const [A, B, C] = [diaAtras(3), diaAtras(2), diaAtras(1)];
  const marca = nuevaMarca();
  const [g1, g2, g3, g4] = [1, 2, 3, 4].map((n) => `CRZ${marca}-${n}`) as [string, string, string, string];
  const rechazada = guiaLarga(`CRZ${marca}-B`);
  const tardia = guiaLarga(`CRZ${marca}-A`);
  let cuenta: Cuenta;

  test("un día sin diferencias, al que se llega desde el menú", async ({ page, coordinacion }) => {
    await page.goto("/consola");
    cuenta = await crearCuentaCruce(page, marca);
    const llegadas: Fila[] = [
      [g1, `${A} 05:00:00`],
      [g2, `${A} 05:01:00`],
      [g3, `${B} 05:00:00`],
      [rechazada, `${B} 05:01:00`],
      [g4, `${C} 05:00:00`],
    ];
    await importar(page, cuenta, "llegada", llegadas);
    await importar(page, cuenta, "entregas", [
      [g1, `${A} 09:00:00`],
      [g2, `${B} 09:00:00`],
      [g3, `${C} 09:00:00`],
    ]);
    await esperarDias(page, cuenta, { [A]: "SIN_DIFERENCIAS:0", [B]: "POR_EXPLICAR:1", [C]: "SIN_DIFERENCIAS:0" });

    await coordinacion.goto(`/consola/imile/importaciones?cuenta=${cuenta.id}`);
    await coordinacion.getByRole("link", { name: "Cruce diario", exact: true }).click();
    await expect(titulo(coordinacion, "Cruce diario")).toBeVisible();
    await expect(coordinacion).toHaveURL(new RegExp(`cuenta=${cuenta.id}`));
    await expect(texto(coordinacion, /^Los diez días aún no empiezan\./)).toBeVisible();
    for (const dia of [A, B, C]) await expect(filaDeDia(coordinacion, dia)).toContainText("Antes del inicio");

    await filaDeDia(coordinacion, A).click();
    await expect(titulo(coordinacion, `Cruce del ${fecha(A)}`)).toBeVisible();
    await expect(texto(coordinacion, "Todo coincide.")).toBeVisible();
    await expect(coordinacion.getByRole("table", { name: "Comparación del día" })).toBeVisible();
    await expect(coordinacion.getByRole("link", { name: `Ver importación de llegada-${marca}.xlsx` })).toBeVisible();
    const sinHoja = "1 entrega llegó en el archivo de IMILE sin recepción en la app. No es una diferencia.";
    await expect(texto(coordinacion, sinHoja)).toBeVisible();
    await expect(coordinacion.getByRole("table", { name: "Diferencias del cruce" })).toHaveCount(0);
    await coordinacion.getByRole("link", { name: "Volver al cruce diario" }).click();
    await expect(titulo(coordinacion, "Cruce diario")).toBeVisible();
  });

  test("una guía más larga que el máximo del importador sale como diferencia", async ({ coordinacion }) => {
    await detalle(coordinacion, cuenta, B);
    await expect(texto(coordinacion, "Falta 1 diferencia por explicar.")).toBeVisible();
    const tabla = coordinacion.getByRole("table", { name: "Diferencias del cruce" });
    const fila = tabla.getByRole("row").filter({ hasText: rechazada });
    await expect(fila).toContainText("Está en el archivo y no en la plataforma");
    await expect(fila).toContainText("Sin causa");
    // No hay envío en la plataforma: la guía no enlaza.
    await expect(fila.getByRole("link")).toHaveCount(0);
    await revisar(coordinacion, "cruce del día con una diferencia");
  });

  test("registrar el inicio y ver «1 de 10»", async ({ coordinacion }) => {
    await lista(coordinacion, cuenta);
    const registrar = coordinacion.getByRole("button", { name: "Registrar inicio", exact: true });
    const dialogo = coordinacion.getByRole("dialog", { name: "Registrar inicio" });
    await registrar.click();
    await dialogo.getByRole("button", { name: "Volver", exact: true }).click();
    await expect(registrar).toBeFocused();
    await registrar.click();
    await dialogo.getByRole("button", { name: "Registrar inicio", exact: true }).click();
    await expect(dialogo.getByText("Elige el primer día.")).toBeVisible();
    await dialogo.getByLabel("Primer día", { exact: true }).fill(A);
    await dialogo.getByRole("button", { name: "Registrar inicio", exact: true }).click();
    await expect(enfocado(coordinacion)).toContainText(`Los diez días empiezan el ${fecha(A)}.`);

    await expect(texto(coordinacion, "1 de 10")).toBeVisible();
    const casillas = coordinacion.getByRole("list", { name: "Avance: 1 de 10 días" });
    const primera = casillas.getByRole("link", { name: `Día 1, ${fecha(A)}, completo` });
    await expect(primera).toBeVisible();
    await expect(casillas.getByRole("listitem")).toHaveCount(10);
    await expect(
      texto(coordinacion, `El ${fecha(B)} tiene 1 diferencia sin causa. Los días no avanzan hasta explicarla.`),
    ).toBeVisible();
    await expect(filaDeDia(coordinacion, A)).toContainText("Día 1");
    await expect(filaDeDia(coordinacion, B)).toContainText("Detiene el avance");
    await expect(filaDeDia(coordinacion, C)).toContainText("Por definir");

    await revisar(coordinacion, "lista del cruce", async () => {
      // La fecha de la casilla va en una sola línea.
      const lineas = await primera.evaluate((e) => {
        const rango = document.createRange();
        rango.selectNodeContents(e.lastChild!);
        return rango.getClientRects().length;
      });
      expect(lineas, "líneas de la fecha de la casilla").toBe(1);
    });
  });

  test("anotar la causa, corregirla y ver subir el avance", async ({ coordinacion }) => {
    await lista(coordinacion, cuenta);
    await coordinacion.getByRole("link", { name: `Ver el día ${fecha(B)}` }).click();
    await expect(titulo(coordinacion, `Cruce del ${fecha(B)}`)).toBeVisible();

    // En un teléfono: las filas son tarjetas y el diálogo cabe.
    await coordinacion.setViewportSize({ width: 360, height: 700 });
    await coordinacion.getByRole("button", { name: `Anotar causa a la guía ${rechazada}` }).click();
    const anotar = coordinacion.getByRole("dialog", { name: "Anotar causa" });
    await cabe(coordinacion, "Anotar causa");
    await anotar.getByRole("button", { name: "Guardar causa" }).click();
    await expect(anotar.getByText("Elige la causa.")).toBeVisible();
    await expect(anotar.getByText("Escribe al menos 10 caracteres.", { exact: true })).toBeVisible();
    await elegirCausa(coordinacion, "Archivo cargado tarde");
    await anotar.getByLabel("Qué pasó").fill("La guía del archivo tiene caracteres de más.");
    await cabe(coordinacion, "Anotar causa");
    await sinInfracciones(coordinacion);
    await anotar.getByRole("button", { name: "Guardar causa" }).click();
    await expect(enfocado(coordinacion)).toContainText("Causa anotada en 1 diferencia.");
    await expect(texto(coordinacion, "Diferencia explicada (1)")).toBeVisible();
    await expect(texto(coordinacion, "La diferencia tiene causa. El día suma.")).toBeVisible();

    await coordinacion.getByRole("button", { name: `Corregir causa de la guía ${rechazada}` }).click();
    const corregir = coordinacion.getByRole("dialog", { name: "Corregir causa" });
    await cabe(coordinacion, "Corregir causa");
    await elegirCausa(coordinacion, "Otra causa");
    await corregir.getByLabel("Motivo de la corrección").fill("No fue la hora de carga del archivo.");
    await corregir.getByRole("button", { name: "Guardar corrección" }).click();
    await expect(enfocado(coordinacion)).toContainText("Causa corregida.");
    await expect(
      texto(coordinacion, `Causa corregida en la guía ${rechazada}: Archivo cargado tarde → Otra causa`),
    ).toBeVisible();
    await sinDesplazamiento(coordinacion, "cruce del día con la causa anotada, a 360 px");

    await coordinacion.setViewportSize({ width: 1440, height: 900 });
    // Una guía muy larga se parte: no aplasta la columna «Causa».
    const celda = coordinacion.getByRole("table", { name: "Diferencias del cruce" }).locator("tbody td").nth(4);
    expect((await celda.boundingBox())!.width, "ancho de la celda «Causa»").toBeGreaterThanOrEqual(200);
    await coordinacion.getByRole("link", { name: "Volver al cruce diario" }).click();
    await expect(texto(coordinacion, "3 de 10")).toBeVisible();
    await expect(coordinacion.getByRole("link", { name: `Día 3, ${fecha(C)}, completo` })).toBeVisible();
    await expect(filaDeDia(coordinacion, B)).toContainText("Diferencia explicada (1)");
  });

  test("un archivo tardío mide otra vez y marca «Cambió después»", async ({ page, coordinacion }) => {
    await page.goto("/consola");
    await importar(page, cuenta, "llegada", [[tardia, `${A} 05:02:00`]]);
    await esperarDias(page, cuenta, { [A]: "POR_EXPLICAR:1", [B]: "EXPLICADO:1", [C]: "SIN_DIFERENCIAS:0" });

    await lista(coordinacion, cuenta);
    await expect(filaDeDia(coordinacion, A)).toContainText("Cambió después");
    await expect(filaDeDia(coordinacion, A)).toContainText("Detiene el avance");
    // La llegada tardía cambia también los pendientes de los días siguientes: B se mide otra vez y queda «Por definir».
    await expect(filaDeDia(coordinacion, B)).toContainText("Por definir");
    await expect(texto(coordinacion, "0 de 10")).toBeVisible();

    await filaDeDia(coordinacion, A).click();
    await expect(texto(coordinacion, "Nueva medición: Por explicar. Antes: Sin diferencias.")).toBeVisible();
    await expect(texto(coordinacion, "Se cargó el archivo de llegada.")).toBeVisible();
  });

  test("con «Error de la plataforma» los días vuelven a empezar", async ({ coordinacion }) => {
    await detalle(coordinacion, cuenta, A);
    await coordinacion.getByRole("button", { name: `Anotar causa a la guía ${tardia}` }).click();
    const anotar = coordinacion.getByRole("dialog", { name: "Anotar causa" });
    await elegirCausa(coordinacion, "Error de la plataforma");
    await expect(
      anotar.getByText("Con esta causa el día no suma y los días vuelven a empezar cuando se corrija."),
    ).toBeVisible();
    await anotar.getByLabel("Qué pasó").fill("El importador rechazó una guía válida de prueba.");
    await anotar.getByRole("button", { name: "Guardar causa" }).click();
    await expect(enfocado(coordinacion)).toContainText("Causa anotada en 1 diferencia.");
    await expect(
      texto(coordinacion, "Hay un error de la plataforma sin corregir. Los días vuelven a empezar cuando se corrija."),
    ).toBeVisible();
    await expect(texto(coordinacion, "Vuelve a empezar")).toBeVisible();
  });

  test("el coordinador no ve «Marcar error corregido»", async ({ coordinacion }) => {
    test.skip(!hayCoordinador, "sin usuario coordinador de e2e");
    await detalle(coordinacion, cuenta, A);
    const fila = coordinacion.getByRole("table", { name: "Diferencias del cruce" }).getByRole("row").filter({ hasText: tardia });
    await expect(fila).toContainText("Error de la plataforma");
    // Sacar una causa de error es de quien puede marcarlo corregido (plan 15): tampoco se le ofrece corregirla.
    await expect(fila.getByRole("button")).toHaveCount(0);
    await expect(coordinacion.getByRole("button", { name: "Marcar error corregido" })).toHaveCount(0);
  });

  test("el superadministrador marca el error como corregido", async ({ page }) => {
    await detalle(page, cuenta, A);
    await expect(page.getByRole("button", { name: `Corregir causa de la guía ${tardia}` })).toBeVisible();
    await page.getByRole("button", { name: "Marcar error corregido" }).click();
    const dialogo = page.getByRole("dialog", { name: "Marcar error corregido" });
    await dialogo.getByLabel("Qué se corrigió").fill("Se corrigió la validación de la guía.");
    await dialogo.getByRole("button", { name: "Marcar corregido" }).click();
    await expect(enfocado(page)).toContainText("Error marcado como corregido. Los días vuelven a empezar.");
    await expect(texto(page, /^El error de la plataforma se corrigió el .+\. Los días volvieron a empezar\.$/)).toBeVisible();
    await expect(texto(page, "Error de la plataforma corregido")).toBeVisible();
    await expect(page.getByRole("button", { name: "Marcar error corregido" })).toHaveCount(0);

    await lista(page, cuenta);
    await expect(texto(page, "0 de 10")).toBeVisible();
    await expect(texto(page, new RegExp(`^Volvió a empezar el .+ El error de la plataforma del ${fecha(A)} `))).toBeVisible();
    await expect(filaDeDia(page, A)).toContainText("Vuelve a empezar");
    await expect(filaDeDia(page, C)).toContainText("No suma");
  });

  test("una fecha que no existe no se consulta", async ({ coordinacion }) => {
    const pedidas: string[] = [];
    coordinacion.on("request", (r) => {
      if (r.url().includes("/cruce/dias/2026-13-40")) pedidas.push(r.url());
    });
    await detalle(coordinacion, cuenta, "2026-13-40");
    await expect(coordinacion.getByText("No encontramos el cruce de ese día.")).toBeVisible();
    await expect(coordinacion.getByRole("link", { name: "Volver al cruce diario" })).toBeVisible();
    expect(pedidas).toEqual([]);
  });
});

test("con 600 diferencias: pagina, la guía queda fija y se anotan en una acción", async ({ page, coordinacion }) => {
  test.skip(test.info().project.name !== "local", "el caso de volumen corre solo contra la base local");
  await page.goto("/consola");
  const marca = nuevaMarca();
  const cuenta = await crearCuentaCruce(page, `${marca}V`);
  const dia = diaAtras(2);
  const buena = `CRZ${marca}-0`;
  const malas: Fila[] = Array.from({ length: 600 }, (_, i) => [`CRZ${marca}-${String(i + 1).padStart(3, "0")}`, null]);
  await importar(page, cuenta, "llegada", [[buena, `${dia} 05:00:00`], ...malas]);
  await importar(page, cuenta, "entregas", [[buena, `${dia} 09:00:00`]]);
  await esperarDias(page, cuenta, { [dia]: "POR_EXPLICAR:600" });

  await detalle(coordinacion, cuenta, dia);
  await expect(coordinacion.getByRole("heading", { name: "Diferencias (600)" })).toBeVisible();
  const paginas = coordinacion.getByRole("navigation", { name: "Paginación" });
  await expect(paginas).toContainText("1–50 de 600");
  await paginas.getByRole("button", { name: "Siguiente" }).click();
  await expect(paginas).toContainText("51–100 de 600");
  await paginas.getByRole("button", { name: "Siguiente" }).click();
  await expect(paginas).toContainText("101–150 de 600");

  // La tabla se desplaza sola y la columna «Guía» no se mueve.
  await coordinacion.setViewportSize({ width: 1024, height: 900 });
  const region = coordinacion.getByRole("region", { name: "Diferencias del cruce" });
  const guia = region.locator("tbody tr").first().locator("td").first();
  const causa = region.locator("tbody tr").first().locator("td").nth(4);
  const [guiaAntes, causaAntes] = [await guia.boundingBox(), await causa.boundingBox()];
  expect(await region.evaluate((e) => ((e.scrollLeft = 300), e.scrollLeft))).toBeGreaterThan(0);
  expect((await guia.boundingBox())!.x).toBeCloseTo(guiaAntes!.x, 0);
  expect((await causa.boundingBox())!.x).toBeLessThan(causaAntes!.x);
  await region.evaluate((e) => (e.scrollLeft = 0));
  await revisar(coordinacion, "cruce del día con 600 diferencias");

  await coordinacion.getByRole("button", { name: "Anotar causa a las 600", exact: true }).click();
  const anotar = coordinacion.getByRole("dialog", { name: "Anotar causa" });
  await expect(anotar.getByText("Se anota la misma causa en 600 diferencias sin causa.")).toBeVisible();
  await elegirCausa(coordinacion, "Error en el archivo de IMILE");
  await anotar.getByLabel("Qué pasó").fill("El archivo de prueba llegó con las horas ilegibles.");
  await anotar.getByRole("button", { name: "Guardar causa" }).click();
  await expect(enfocado(coordinacion)).toContainText("Causa anotada en 600 diferencias.", { timeout: 60_000 });
  await expect(texto(coordinacion, "Diferencias explicadas (600)")).toBeVisible();
  const restantes = await apiConSesion<{ total: number }>(
    page,
    "GET",
    `/api/v1/cruce/dias/${dia}/diferencias?cuenta_id=${cuenta.id}&causa=SIN_CAUSA`,
  );
  expect(restantes.total).toBe(0);
});
