import fs from "node:fs";
import path from "node:path";
import { devices, type Browser, type Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import {
  comprobar,
  crearCuentaEnsayo,
  detalleDia,
  esperar,
  estadoDia,
  exigir,
  guardar,
  leer,
  mediciones,
  salida,
  terminarPaso,
} from "./compuerta-4-4-datos";
import { diaAtras, importar, nuevaMarca, type Cuenta, type Fila } from "./cruce-datos";
import { firmar, fotoSintetica } from "./driver-entrega-datos";
import { entrar, escribirCodigo, esperarEstado, tocar, type DestinoDriver } from "./driver-sesion";
import { escribir, hoyBogota } from "./recepcion-datos";
import {
  asegurarFicha,
  asignarPorApi,
  crearHojaPorApi,
  crearVehiculo,
  fechaBogota,
  type CorridaRutas,
  type Credenciales,
} from "./rutas-datos";

// Registros propios contra los archivos de IMILE (fase 4.4, D-06), en dos días. Lo corre `scripts/compuerta-4-4.sh`; NO
// entra a dev, e2e:dev ni CI. En días pasados no se puede probar (las hojas rechazan fechas pasadas y hoy no se mide):
//
//   jornada    HOY: llega ayer el archivo con A, B y F; bodega clasifica A y B; A sale en la hoja del repartidor de
//              prueba y la entrega en la app con un teléfono emulado. B se queda en bodega.
//   contraste  otro día: D en espera; con archivos sin A, exactamente una diferencia (APP_SIN_ARCHIVO); con A, ninguna.
//
// Todo envío nace de la importación: en una cuenta de IMILE la API no deja crearlos por relación ni por captura, así que
// VISTO_SIN_ARCHIVO no se ensaya aquí (solo en test_medicion.py).

const PASO = process.env.COMPUERTA_PASO;
/** Cada medición espera al worker y, el día siguiente, a su barrido de cada 15 minutos. */
const MINUTOS = 20;

type Jornada = { dia: string; cuenta: Cuenta; guias: { a: string; b: string; f: string } };

test.use({ screenshot: "off", trace: "off", video: "off" });
test.describe.configure({ mode: "serial", retries: 0 });
test.setTimeout(70 * 60_000);

test.beforeEach(async ({ page }) => {
  test.skip(PASO !== "jornada" && PASO !== "contraste", "se corre con scripts/compuerta-4-4.sh");
  expect(haySesion(), "el proyecto setup dejó la sesión de administrador").toBe(true);
  await page.goto("/consola");
});

const diaDe = (hora: string) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date(hora));

type Envio = {
  id: string;
  municipio_codigo: string | null;
  bultos: { id: string; codigo: string; estado: string }[];
  eventos: { tipo: string; actor_tipo: string; hora_servidor: string; hora_dispositivo: string | null }[];
};

const envio = (page: Page, id: string) => apiConSesion<Envio>(page, "GET", `/api/v1/envios/${id}`);

async function idDeGuia(page: Page, guia: string): Promise<string> {
  const r = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
    page,
    "GET",
    `/api/v1/envios/resolver?ref=${encodeURIComponent(guia)}`,
  );
  if (r.resultado !== "ENCONTRADO") throw new Error("la guía de la llegada no quedó como envío");
  return r.candidatos[0]!.envio_id;
}

async function clasificar(page: Page, id: string): Promise<void> {
  const e = await envio(page, id);
  const z = await apiConSesion<{ zona_propuesta: { id: string } | null }>(page, "GET", `/api/v1/bodega/envios/${id}/zona`);
  const zonas = await apiConSesion<{ id: string; municipio_codigo: string }[]>(page, "GET", "/api/v1/bodega/zonas");
  const zona = z.zona_propuesta?.id ?? zonas.find((x) => x.municipio_codigo === e.municipio_codigo)?.id;
  exigir(Boolean(zona), "el municipio del envío tiene una zona activa");
  await escribir(page, "POST", "/api/v1/bodega/clasificaciones", {
    bulto_id: e.bultos[0]!.id,
    zona_id: zona,
    hora_dispositivo: new Date().toISOString(),
  });
}

/** Repartidor A o, si su hoja de hoy ya salió, cerró o tiene bultos, B: cada uno con su ficha, vehículo y hoja. */
async function hojaLibre(page: Page, vehiculos: string[]) {
  const candidatos = ["A", "B"]
    .map((t) => ({ email: process.env[`SIMULACRO_USER_${t}`], password: process.env[`SIMULACRO_PASS_${t}`], t }))
    .filter((c): c is Credenciales & { t: string } => Boolean(c.email && c.password));
  for (const cred of candidatos) {
    const ficha = await asegurarFicha(page, cred, `Ensayo Repartidor ${cred.t}`);
    const vehiculo = await crearVehiculo(page, { vehiculos } as unknown as CorridaRutas, {
      conductor: ficha.repartidorId,
      soatVence: fechaBogota(730),
    });
    const hojaId = await crearHojaPorApi(page, {
      repartidorId: ficha.repartidorId,
      fecha: hoyBogota(),
      vehiculoId: vehiculo.id,
    });
    const hoja = await apiConSesion<{ estado: string; asignados: unknown[]; recibidos: unknown[] }>(
      page,
      "GET",
      `/api/v1/hojas-ruta/${hojaId}`,
    );
    if (hoja.estado === "ABIERTA" && hoja.asignados.length + hoja.recibidos.length === 0) return { cred, hojaId };
  }
  return null;
}

/** El teléfono emulado: Pixel 7 con ubicación en Apartadó. */
function telefono(): DestinoDriver {
  const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices["Pixel 7"]!;
  return {
    baseURL: process.env.BASE_URL_DRIVER!,
    bypass: process.env.VERCEL_BYPASS_DRIVER || undefined,
    dispositivo: {
      viewport,
      userAgent,
      deviceScaleFactor,
      isMobile,
      hasTouch,
      locale: "es-CO",
      timezoneId: "America/Bogota",
      permissions: ["geolocation"],
      geolocation: { latitude: 7.8839, longitude: -76.6273, accuracy: 10 },
    },
  };
}

/** En la app: recibe A, sale a ruta (la salida la registra bodega) y lo entrega. */
async function entregarEnLaApp(browser: Browser, admin: Page, cred: Credenciales, hojaId: string, envioId: string) {
  const codigo = (await envio(admin, envioId)).bultos[0]!.codigo;
  const { contexto, page } = await entrar(browser, cred, telefono());
  try {
    await esperarEstado(page, codigo, "Por recibir");
    await escribirCodigo(page, codigo);
    await esperarEstado(page, codigo, "Recibido", 60_000);
    await escribir(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/salida`, { hora_dispositivo: new Date().toISOString() });
    await tocar(page, page.getByRole("button", { name: "Actualizar", exact: true }));
    const iniciar = page.getByRole("button", { name: /^Iniciar ruta/ });
    await expect(iniciar).toBeEnabled({ timeout: 30_000 });
    await tocar(page, iniciar);
    await esperarEstado(page, codigo, "En ruta", 60_000);

    await tocar(page, page.locator(`a[href="/parada/${envioId}"]`).first());
    await tocar(page, page.getByRole("link", { name: "Entregar", exact: true }));
    await tocar(page, page.getByRole("radiogroup", { name: "¿Quién recibe?" }).getByRole("radio").first());
    await page.getByLabel("Nombre de quien recibe", { exact: true }).fill("Receptor de ensayo");
    await tocar(
      page,
      page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }),
    );
    await page.getByLabel("Número de documento", { exact: true }).fill("10203040");
    // La foto y la firma las pide el contrato: se ponen las que el formulario muestre.
    const foto = page.getByRole("button", { name: "Tomar foto", exact: true });
    if (await foto.isVisible()) {
      await tocar(page, foto);
      const camara = page.waitForEvent("filechooser");
      await tocar(page, page.getByRole("button", { name: "Entendido, tomar foto", exact: true }));
      await (await camara).setFiles(fotoSintetica());
      await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });
    }
    const firma = page.getByRole("heading", { name: "Firma", exact: true });
    if (await firma.isVisible()) await firmar(page, firma.locator("xpath=..").locator("canvas"));
    await expect(page.getByText(/^Ubicación ± \d+ m$/)).toBeVisible({ timeout: 20_000 });
    await tocar(page, page.getByRole("button", { name: "Guardar entrega", exact: true }));
    await esperar("la entrega de la app subió a la plataforma", "ENTREGADO", async () =>
      (await envio(admin, envioId)).bultos[0]!.estado,
    3);
  } finally {
    await contexto.close();
  }
}

test.describe("jornada: registros propios de hoy (D-06)", () => {
  test.skip(PASO !== "jornada", "otro paso");

  test("bodega clasifica y un repartidor entrega en la app", async ({ page, browser }) => {
    // Una jornada anterior a medias no puede pasar por esta.
    fs.rmSync(path.join(salida(), "jornada.json"), { force: true });
    const marca = nuevaMarca();
    const dia = hoyBogota();
    const cuenta = await crearCuentaEnsayo(page, marca, " Registros");
    // Las guías terminadas en múltiplo de 4 son de Apartadó (libros_imile.py).
    const guias = { a: `EN${marca}-4`, b: `EN${marca}-8`, f: `EN${marca}-12` };
    await importar(
      page,
      cuenta,
      "llegada",
      Object.values(guias).map((g, i): Fila => [g, `${diaAtras(1)} 05:0${i}:00`]),
    );
    const a = await idDeGuia(page, guias.a);
    const b = await idDeGuia(page, guias.b);
    const f = await idDeGuia(page, guias.f);
    comprobar(new Set([a, b, f]).size === 3, "A, B y F son tres envíos nacidos del archivo de llegada de ayer");

    await clasificar(page, a);
    await clasificar(page, b);

    const vehiculos: string[] = [];
    try {
      const libre = await hojaLibre(page, vehiculos);
      exigir(libre !== null, "hay un repartidor de prueba con la hoja de hoy libre");
      await asignarPorApi(page, libre!.hojaId, (await envio(page, a)).bultos[0]!.id);
      await entregarEnLaApp(browser, page, libre!.cred, libre!.hojaId, a);
    } finally {
      for (const id of vehiculos) await escribir(page, "PATCH", `/api/v1/vehiculos/${id}`, { activo: false });
    }

    const [deA, deB] = [await envio(page, a), await envio(page, b)];
    const propios = [...deA.eventos, ...deB.eventos].filter((e) => e.actor_tipo !== "CONECTOR");
    comprobar(
      propios.length > 0 && propios.every((e) => diaDe(e.hora_dispositivo ?? e.hora_servidor) === dia),
      `los ${propios.length} eventos de bodega y de la app tienen hora de D`,
    );
    comprobar(
      deA.eventos.some((e) => e.tipo === "INTENTO_EXITOSO"),
      "A quedó entregado en la app",
    );
    comprobar(
      deB.bultos[0]!.estado === "DISPONIBLE_ASIGNACION",
      `B sigue en bodega (${deB.bultos[0]!.estado})`,
    );
    guardar("jornada.json", { dia, cuenta, guias } satisfies Jornada);
    terminarPaso();
  });
});

type Diferencia = { guia: string; situacion: string };

test.describe("contraste: los registros contra los archivos, otro día", () => {
  test.skip(PASO !== "contraste", "otro paso");

  test("en espera, una diferencia sin A y ninguna con A", async ({ page }) => {
    const { dia, cuenta, guias } = leer<Jornada>("jornada.json");
    const ver = () => estadoDia(page, cuenta.id, dia);

    const deA = await envio(page, await idDeGuia(page, guias.a));
    const deB = await envio(page, await idDeGuia(page, guias.b));
    comprobar(
      [deA, deB].every((e) =>
        e.eventos.some((x) => x.actor_tipo !== "CONECTOR" && diaDe(x.hora_dispositivo ?? x.hora_servidor) === dia),
      ),
      "D tuvo operación: registros de bodega y de la app",
    );
    await esperar("D en espera: faltan los dos archivos", "EN_ESPERA:ENTREGAS+LLEGADA", ver, MINUTOS);

    // Llegan otras guías y se entrega F; A no está en entregas.
    const marca = cuenta.marca;
    await importar(page, cuenta, "llegada", [
      [`EN${marca}-16`, `${dia} 05:00:00`],
      [`EN${marca}-20`, `${dia} 05:01:00`],
    ]);
    await importar(page, cuenta, "entregas", [[guias.f, `${dia} 09:00:00`]]);
    await esperar("D por explicar con una sola diferencia", "POR_EXPLICAR:1", ver, MINUTOS);
    const { items } = await apiConSesion<{ items: Diferencia[] }>(
      page,
      "GET",
      `/api/v1/cruce/dias/${dia}/diferencias?cuenta_id=${cuenta.id}`,
    );
    comprobar(
      items.length === 1 && items[0]!.situacion === "APP_SIN_ARCHIVO" && items[0]!.guia === guias.a,
      `la diferencia es APP_SIN_ARCHIVO de A; B no sale (${items.map((d) => d.situacion).join()})`,
    );
    const conDiferencia = (await detalleDia(page, cuenta.id, dia))!;
    comprobar(conDiferencia.entregas_sin_hoja === 1, `F cuenta aparte, sin hoja de ruta (${conDiferencia.entregas_sin_hoja})`);

    await importar(page, cuenta, "entregas", [[guias.a, `${dia} 18:00:00`]]);
    await esperar("D sin diferencias al llegar A en entregas", "SIN_DIFERENCIAS:0", ver, MINUTOS);
    // Puede haber más de una medición en espera: se mira el orden de los resultados, no cuántas son.
    const historia = mediciones((await detalleDia(page, cuenta.id, dia))!).map((m) => m.resultado);
    const orden = historia.filter((r, i) => r !== historia[i - 1]).join(" → ");
    comprobar(
      orden === "EN_ESPERA → POR_EXPLICAR → SIN_DIFERENCIAS",
      `el historial conserva lo que decía antes (${orden})`,
    );
    terminarPaso();
  });
});
