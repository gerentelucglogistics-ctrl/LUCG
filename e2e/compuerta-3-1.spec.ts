import fs from "node:fs";
import path from "node:path";
import { devices, type Page } from "@playwright/test";
import { expect as expectBase } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test } from "./consola";
import { entrar, escribirCodigo, esperarEstado, type DestinoDriver } from "./driver-sesion";
import { fueraDelRepo } from "./fuera-del-repo";
import { hoyBogota } from "./recepcion-datos";
import {
  crearHojaPorApi,
  crearVehiculoEnConsola,
  elegir,
  fechaBogota,
  leerConLector,
  prepararRutas,
  type Credenciales,
} from "./rutas-datos";
import { claveSesion } from "./sesion";

// Compuerta de la fase 3.1 (CONTEXT «Specific Ideas») contra la consola, el driver y la API de dev, con la sesión del
// coordinador del simulacro y dos repartidores PROPIOS (A y B, llavero lucg-dev-simulacro-repartidor-a/-b): no son los de
// e2e, que corren el mismo día en los ciclos 1 y 2 y no deben gastar sus hojas. NO forma parte de e2e:dev ni de CI
// (proyecto `compuerta-dev-3-1`): se corre a mano con `scripts/compuerta-3-1.sh`. El estado queda en
// `<salida>/compuerta-3-1.json`.
//
//   COMPUERTA_PASO=preparar    por API: cuenta DIRECTO nueva con un envío de 2 bultos recibidos y clasificados, fichas de
//                              A y B (LICENCIA A2 vigente, municipio Apartadó) y un vehículo apto para B. Por la consola:
//                              el vehículo apto de A (capacidad 1: el segundo bulto da el aviso CAPACIDAD_SUPERADA, que no
//                              bloquea) y uno con SOAT vencido.
//   COMPUERTA_PASO=hoja        por la consola, la hoja de HOY de A con el vehículo de SOAT vencido: rechazo VEHICULO_NO_APTO
//                              con SOAT_VENCIDO y «Requisito legal» (D-15; la aptitud va antes de la unicidad). Luego
//                              obtener-o-crear por API la hoja de hoy de A con su vehículo apto y la de B (ante 409
//                              HOJA_YA_EXISTE se usa la existente y se anota `hoja_reusada`; si sigue ABIERTA,
//                              `crearHojaPorApi` le pone el vehículo apto de la corrida).
//   COMPUERTA_PASO=asignar     por la consola, los 2 bultos a la hoja de A con el lector (D-09), con sus avisos.
//   COMPUERTA_PASO=recibir     A en el driver de dev: ve los 2 bultos por recibir, los escribe y quedan recibidos (D-02).
//   COMPUERTA_PASO=transferir  B en el driver: escribe el bulto 2, ve «Lo tiene <A>» y lo recibe (D-03). Después, en la
//                              consola, la salida de la hoja de A (D-17); si la hoja reusada ya estaba EN_CURSO, se
//                              verifica la salida existente (responsable y hora) en vez de fallar.
//   COMPUERTA_PASO=verificar   por API: estado, custodia y hoja vigente de cada bulto; ASIGNADO, CUSTODIA_REPARTIDOR y
//                              TRANSFERENCIA con `hoja_ruta_id` y `vehiculo_id` (y `entrega_repartidor_id` = A); salida con
//                              responsable; escribe `<salida>/resumen.md`. El script corre luego `just custodia-dev comparar`.
//
// Datos personales: todo es sintético; sin capturas, trazas ni video y la salida va fuera del repo con permisos 700/600.
// Títulos, mensajes y resumen llevan solo códigos sintéticos, estados e ids; los correos y claves nunca salen del entorno.

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["preparar", "hoja", "asignar", "recibir", "transferir", "verificar"];
const API = process.env.BASE_URL_API ?? "";
const DRIVER = process.env.BASE_URL_DRIVER ?? "";
const ARCHIVO_ESTADO = "compuerta-3-1.json";
const ARCHIVO_RESUMEN = "resumen.md";
const NOMBRES = ["Simulacro Repartidor A", "Simulacro Repartidor B"] as const;

const credencial = (x: "A" | "B"): Credenciales | null => {
  const email = process.env[`SIMULACRO_USER_${x}`];
  const password = process.env[`SIMULACRO_PASS_${x}`];
  return email && password ? { email, password } : null;
};
const repartidorA = credencial("A");
const repartidorB = credencial("B");

// Teléfono del driver: el perfil de dev-driver sin la cámara (aquí se escribe el código).
const { viewport, userAgent, deviceScaleFactor, isMobile, hasTouch } = devices["Pixel 7"];
const destino = (): DestinoDriver => ({
  baseURL: DRIVER,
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
    geolocation: { latitude: 7.8839, longitude: -76.6273 },
  },
});

// ---------------------------------------------------------------------------------------------------------------
// Estado y salida privada
// ---------------------------------------------------------------------------------------------------------------

function exigir(condicion: unknown, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

/** Carpeta de salida privada: existe y está fuera del repo (ids y códigos nunca se versionan). */
function salida(): string {
  const carpeta = process.env.SIMULACRO_SALIDA?.trim();
  exigir(carpeta, "falta SIMULACRO_SALIDA");
  exigir(fueraDelRepo(carpeta), "SIMULACRO_SALIDA debe estar fuera del repo");
  fs.mkdirSync(carpeta, { recursive: true, mode: 0o700 });
  return carpeta;
}

const escribirPrivado = (carpeta: string, nombre: string, contenido: string) =>
  fs.writeFileSync(path.join(carpeta, nombre), contenido, { mode: 0o600 });

type RepartidorSim = { usuario_id: string; repartidor_id: string; nombre: string };
type VehiculoSim = { id: string; placa: string };

type Estado = {
  fecha: string;
  cuenta_id: string;
  envio_id: string;
  prefijo: string;
  // El envío de la corrida trae 2 bultos (CorridaRutas admite 1 desde la compuerta de novedad 3.4).
  codigos: [string, ...string[]];
  bultos: [string, ...string[]];
  coordinador_id: string;
  a: RepartidorSim;
  b: RepartidorSim;
  vehiculo_apto_a: VehiculoSim;
  vehiculo_vencido_a: VehiculoSim;
  vehiculo_b: string;
  hoja_a?: string;
  hoja_b?: string;
  hoja_reusada?: { a: boolean; b: boolean };
  avisos_asignacion?: string[][];
  salida?: "REGISTRADA" | "EXISTENTE";
  pasos: string[];
};

const leerEstado = (carpeta: string): Estado => {
  const ruta = path.join(carpeta, ARCHIVO_ESTADO);
  exigir(fs.existsSync(ruta), `falta ${ARCHIVO_ESTADO} en la salida (¿corrió preparar?)`);
  return JSON.parse(fs.readFileSync(ruta, "utf8")) as Estado;
};
const guardarEstado = (carpeta: string, e: Estado) =>
  escribirPrivado(carpeta, ARCHIVO_ESTADO, JSON.stringify(e, null, 2) + "\n");

/** Marca el paso como hecho con una línea sin datos personales (el resumen final las reúne). */
function anotar(carpeta: string, e: Estado, linea: string) {
  guardarEstado(carpeta, { ...e, pasos: [...e.pasos, `${new Date().toISOString()} ${linea}`] });
}

/** La hoja de hoy de las pruebas se fija en preparar: si el día cambió en Bogotá, se repite desde preparar. */
function mismoDia(e: Estado) {
  exigir(e.fecha === hoyBogota(), `la corrida es del ${e.fecha}: en otro día se repite desde preparar`);
}

// ---------------------------------------------------------------------------------------------------------------
// API con la sesión de la página (el token nunca se imprime)
// ---------------------------------------------------------------------------------------------------------------

type HojaVigente = { id: string; numero: number };
type Bulto = {
  id: string;
  codigo: string;
  estado: string;
  custodia_tipo: string;
  custodia_id: string | null;
  hoja_ruta: HojaVigente | null;
};
type Evento = { tipo: string; actor_id: string | null; bulto_id: string | null; payload: Record<string, unknown> };
type Envio = { id: string; bultos: Bulto[]; eventos: Evento[] };
type Hoja = {
  id: string;
  numero: number;
  estado: string;
  repartidor_id: string;
  vehiculo_id: string;
  salida_en: string | null;
  salida_autorizada_por: string | null;
};
type HojaResumen = { id: string; estado: string; repartidor_id: string };
type Lectura = { resultado: string; avisos: string[] };

const leer = <T>(page: Page, ruta: string) => apiConSesion<T>(page, "GET", ruta);
const hoja = (page: Page, id: string) => leer<Hoja>(page, `/api/v1/hojas-ruta/${id}`);

/** Id del usuario de la sesión de la consola (el coordinador del simulacro), leído del almacenamiento local. */
async function usuarioDePagina(page: Page): Promise<string> {
  const crudo = await page.evaluate((k) => localStorage.getItem(k), claveSesion(process.env.E2E_SUPABASE_URL!));
  const id = crudo ? (JSON.parse(crudo) as { user?: { id?: string } }).user?.id : undefined;
  exigir(id, "la consola no tiene sesión");
  return id;
}

// ---------------------------------------------------------------------------------------------------------------
// Pruebas
// ---------------------------------------------------------------------------------------------------------------

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  exigir(PASOS.includes(PASO ?? ""), `COMPUERTA_PASO debe ser uno de: ${PASOS.join(", ")}`);
  exigir(API !== "", "falta BASE_URL_API");
  exigir(DRIVER !== "", "falta BASE_URL_DRIVER");
  exigir(process.env.E2E_SUPABASE_URL, "falta E2E_SUPABASE_URL");
  exigir(repartidorA && repartidorB, "faltan SIMULACRO_USER_A/B o SIMULACRO_PASS_A/B (repartidores del simulacro)");
});

test.describe("preparar: envío clasificado, fichas de A y B y vehículos apto y con SOAT vencido", () => {
  test.skip(PASO !== "preparar", "otro paso");

  test("datos de la corrida por API y vehículos de A por la consola", async ({ page }) => {
    test.setTimeout(6 * 60_000);
    const carpeta = salida();
    await page.goto("/consola");
    const d = await prepararRutas(page, [repartidorA!, repartidorB!], NOMBRES);
    const [a, b] = d.repartidores as [(typeof d.repartidores)[number], (typeof d.repartidores)[number]];

    await page.goto("/consola/rutas/vehiculos");
    await expect(page.getByRole("heading", { name: "Vehículos", exact: true })).toBeVisible();
    const apto = await crearVehiculoEnConsola(page, d.c, { conductor: a.nombre, soatVence: fechaBogota(730), capacidad: 1 });
    const vencido = await crearVehiculoEnConsola(page, d.c, { conductor: a.nombre, soatVence: fechaBogota(-1) });
    const fila = page.getByRole("table", { name: "Vehículos" }).getByRole("row").filter({ hasText: vencido.placa });
    await expect(fila.getByText(/SOAT vencido/)).toBeVisible();

    const estado: Estado = {
      fecha: hoyBogota(),
      cuenta_id: d.cuentaId,
      envio_id: d.envioId,
      prefijo: d.c.prefijo,
      codigos: d.c.codigos,
      bultos: d.bultos,
      coordinador_id: await usuarioDePagina(page),
      a: { usuario_id: a.usuarioId, repartidor_id: a.repartidorId, nombre: a.nombre },
      b: { usuario_id: b.usuarioId, repartidor_id: b.repartidorId, nombre: b.nombre },
      vehiculo_apto_a: apto,
      vehiculo_vencido_a: vencido,
      vehiculo_b: b.vehiculoId,
      pasos: [],
    };
    anotar(carpeta, estado, `preparar: OK envio=${d.envioId} bultos=2 fichas=2 vehiculos_consola=2`);
  });
});

test.describe("hoja: rechazo legal por SOAT vencido y hojas de hoy de A y B", () => {
  test.skip(PASO !== "hoja", "otro paso");

  test("VEHICULO_NO_APTO con SOAT_VENCIDO y obtener-o-crear las hojas", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    mismoDia(e);

    // Rechazo legal en la consola, en la fecha de hoy (la aptitud se evalúa antes de la unicidad: sale aunque A ya
    // tenga hoja hoy).
    await page.goto(`/consola/rutas/hojas?fecha=${e.fecha}`);
    await expect(page.getByRole("heading", { name: "Hojas de ruta", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Nueva hoja", exact: true }).click();
    const dialogo = page.getByRole("dialog", { name: "Nueva hoja de ruta" });
    await elegir(page, dialogo, "Repartidor", e.a.nombre);
    await expect(dialogo.getByLabel("Fecha", { exact: true })).toHaveValue(e.fecha);
    await elegir(page, dialogo, "Vehículo", new RegExp(`^${e.vehiculo_vencido_a.placa} · `));
    const respuesta = page.waitForResponse(
      (r) => new URL(r.url()).pathname === "/api/v1/hojas-ruta" && r.request().method() === "POST",
    );
    await dialogo.getByRole("button", { name: "Crear hoja", exact: true }).click();
    const r = await respuesta;
    expect(r.status(), "rechazo por aptitud").toBe(409);
    const problema = (await r.json()) as { title?: string; extra?: { motivos?: string[] } };
    expect(problema.title, "código del rechazo").toBe("VEHICULO_NO_APTO");
    expect(problema.extra?.motivos, "motivo legal").toContain("SOAT_VENCIDO");
    await expect(dialogo.getByText("SOAT vencido · Requisito legal")).toBeVisible();
    await page.keyboard.press("Escape");
    await expect(dialogo).toHaveCount(0);

    // Obtener-o-crear (409 HOJA_YA_EXISTE → la existente; si sigue ABIERTA se le pone el vehículo apto de la corrida).
    const antes = await leer<HojaResumen[]>(page, `/api/v1/hojas-ruta?fecha=${e.fecha}`);
    const reusada = {
      a: antes.some((h) => h.repartidor_id === e.a.repartidor_id),
      b: antes.some((h) => h.repartidor_id === e.b.repartidor_id),
    };
    const hojaA = await crearHojaPorApi(page, {
      repartidorId: e.a.repartidor_id,
      fecha: e.fecha,
      vehiculoId: e.vehiculo_apto_a.id,
    });
    const hojaB = await crearHojaPorApi(page, { repartidorId: e.b.repartidor_id, fecha: e.fecha, vehiculoId: e.vehiculo_b });
    const [ha, hb] = [await hoja(page, hojaA), await hoja(page, hojaB)];
    expect(ha.repartidor_id, "hoja de A").toBe(e.a.repartidor_id);
    expect(hb.repartidor_id, "hoja de B").toBe(e.b.repartidor_id);
    // Una hoja ABIERTA queda con el vehículo apto de la corrida; una EN_CURSO conserva el de su salida.
    if (ha.estado === "ABIERTA") expect(ha.vehiculo_id, "vehículo de la hoja de A").toBe(e.vehiculo_apto_a.id);
    if (hb.estado === "ABIERTA") expect(hb.vehiculo_id, "vehículo de la hoja de B").toBe(e.vehiculo_b);

    anotar(
      carpeta,
      { ...e, hoja_a: hojaA, hoja_b: hojaB, hoja_reusada: reusada },
      `hoja: OK rechazo=VEHICULO_NO_APTO/SOAT_VENCIDO hoja_a=${ha.numero}(${ha.estado}) hoja_b=${hb.numero}(${hb.estado}) hoja_reusada=a:${reusada.a},b:${reusada.b}`,
    );
  });
});

test.describe("asignar: los 2 bultos a la hoja de A con el lector", () => {
  test.skip(PASO !== "asignar", "otro paso");

  test("asignación por escaneo con avisos que no bloquean", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    exigir(e.hoja_a, "falta el paso hoja");
    mismoDia(e);

    await page.goto(`/consola/rutas/hojas/${e.hoja_a}`);
    const lecturas = new RegExp(`/api/v1/hojas-ruta/${e.hoja_a}/lecturas$`);
    const avisos: string[][] = [];
    for (const [i, codigo] of e.codigos.entries()) {
      const respuesta = page.waitForResponse((r) => lecturas.test(new URL(r.url()).pathname) && r.request().method() === "POST");
      await leerConLector(page, codigo);
      const l = (await (await respuesta).json()) as Lectura;
      expect(l.resultado, `lectura del bulto ${i + 1}`).toBe("ASIGNABLE");
      avisos.push(l.avisos);
      await expect(page.getByText("Bulto asignado a esta hoja.")).toBeVisible();
      await expect(page.getByText(`${i + 1} de 2 bultos del envío en esta hoja`)).toBeVisible();
    }
    // Capacidad 1 en el vehículo apto de A: el segundo bulto la supera y se asigna igual (D-10).
    expect(avisos[1], "aviso de capacidad en el segundo bulto").toContain("CAPACIDAD_SUPERADA");

    const envio = await leer<Envio>(page, `/api/v1/envios/${e.envio_id}`);
    for (const id of e.bultos) {
      const b = envio.bultos.find((x) => x.id === id)!;
      expect(`${b.estado}:${b.hoja_ruta?.id}`, "bulto asignado a la hoja de A").toBe(`ASIGNADO:${e.hoja_a}`);
    }
    anotar(
      carpeta,
      { ...e, avisos_asignacion: avisos },
      `asignar: OK asignados=2 avisos=${avisos.map((x) => x.join("+") || "ninguno").join("|")}`,
    );
  });
});

test.describe("recibir: A recibe sus bultos en el driver de dev", () => {
  test.skip(PASO !== "recibir", "otro paso");

  test("por recibir → recibidos (D-02)", async ({ browser }) => {
    test.setTimeout(3 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    exigir(e.avisos_asignacion, "falta el paso asignar");
    mismoDia(e);

    const { contexto, page } = await entrar(browser, repartidorA!, destino());
    try {
      // Desde 3.2 «Mi hoja» se dibuja de la ruta descargada: cada bulto pasa de «Por recibir» a «Recibido» cuando la
      // cola sube la recepción.
      for (const codigo of e.codigos) {
        await esperarEstado(page, codigo, "Por recibir");
        await escribirCodigo(page, codigo);
        await esperarEstado(page, codigo, "Recibido");
      }
    } finally {
      await contexto.close();
    }
    anotar(carpeta, e, "recibir: OK recibidos_por_a=2");
  });
});

test.describe("transferir: B recibe de A el bulto 2 y salida de la hoja de A", () => {
  test.skip(PASO !== "transferir", "otro paso");

  test("transferencia con «Lo tiene A» (D-03) y salida con responsable (D-17)", async ({ browser, page }) => {
    test.setTimeout(4 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    exigir(e.hoja_a && e.pasos.some((p) => p.includes("recibir: OK")), "falta el paso recibir");
    mismoDia(e);

    const codigo = e.codigos[1];
    const sesionB = await entrar(browser, repartidorB!, destino());
    try {
      await escribirCodigo(sesionB.page, codigo);
      await expect(sesionB.page.getByText(`Lo tiene ${e.a.nombre}`)).toBeVisible();
      await sesionB.page.getByRole("button", { name: "Recibir", exact: true }).click();
      await expect(sesionB.page.getByText(/^Recibido: /)).toBeVisible();
      await esperarEstado(sesionB.page, codigo, "Recibido");
    } finally {
      await sesionB.contexto.close();
    }

    // Salida de la hoja de A: A conserva el bulto 1. Una hoja reusada que ya salió se verifica en lugar de fallar.
    await page.goto(`/consola/rutas/hojas/${e.hoja_a}`);
    const antes = await hoja(page, e.hoja_a!);
    let salidaHoja: Estado["salida"];
    if (antes.estado === "EN_CURSO") {
      exigir(e.hoja_reusada?.a, "la hoja de A salió sin que la compuerta la registrara");
      expect(antes.salida_autorizada_por, "responsable de la salida existente").toBeTruthy();
      expect(antes.salida_en, "hora de la salida existente").toBeTruthy();
      salidaHoja = "EXISTENTE";
    } else {
      expect(antes.estado, "hoja de A antes de la salida").toBe("ABIERTA");
      await page.getByRole("button", { name: "Registrar salida", exact: true }).click();
      await page
        .getByRole("dialog", { name: "Registrar salida" })
        .getByRole("button", { name: "Registrar salida", exact: true })
        .click();
      const confirmar = page
        .getByRole("alertdialog", { name: "¿Registrar la salida?" })
        .or(page.getByRole("dialog", { name: "¿Registrar la salida?" }));
      await confirmar.getByRole("button", { name: "Registrar salida", exact: true }).click();
      const hecha = page.getByRole("dialog", { name: "Salida registrada" });
      await expect(hecha.getByText(`La hoja ${antes.numero} quedó en curso.`)).toBeVisible();
      await hecha.getByRole("button", { name: "Listo" }).click();
      salidaHoja = "REGISTRADA";
    }
    anotar(carpeta, { ...e, salida: salidaHoja }, `transferir: OK transferidos=1 salida_hoja_a=${salidaHoja}`);
  });
});

test.describe("verificar: estados, custodia, hoja vigente, payloads de ruta y salida", () => {
  test.skip(PASO !== "verificar", "otro paso");

  test("cada bulto en poder de su repartidor con su hoja y los eventos con vehículo", async ({ page }) => {
    const carpeta = salida();
    const e = leerEstado(carpeta);
    exigir(e.hoja_a && e.hoja_b && e.salida, "faltan los pasos hoja y transferir");
    await page.goto("/consola");

    const [ha, hb] = [await hoja(page, e.hoja_a), await hoja(page, e.hoja_b)];
    const envio = await leer<Envio>(page, `/api/v1/envios/${e.envio_id}`);
    const bulto = (id: string) => envio.bultos.find((b) => b.id === id)!;
    const eventos = (tipo: string, bultoId: string) => envio.eventos.filter((x) => x.tipo === tipo && x.bulto_id === bultoId);

    // Bulto 1 con A en su hoja; bulto 2 con B en la suya (la transferencia mueve la hoja vigente).
    const esperado = [
      { id: e.bultos[0], usuario: e.a.usuario_id, hoja: e.hoja_a },
      { id: e.bultos[1], usuario: e.b.usuario_id, hoja: e.hoja_b },
    ];
    for (const [i, x] of esperado.entries()) {
      const b = bulto(x.id);
      expect(
        { estado: b.estado, custodia: b.custodia_tipo, custodio: b.custodia_id, hoja: b.hoja_ruta?.id },
        `bulto ${i + 1}`,
      ).toEqual({ estado: "EN_PODER_REPARTIDOR", custodia: "REPARTIDOR", custodio: x.usuario, hoja: x.hoja });

      // ASIGNADO y CUSTODIA_REPARTIDOR en la hoja de A con su vehículo (R34).
      const ruta = { hoja_ruta_id: e.hoja_a, vehiculo_id: ha.vehiculo_id };
      const asignado = eventos("ASIGNADO", x.id);
      expect(asignado, `ASIGNADO del bulto ${i + 1}`).toHaveLength(1);
      expect(asignado[0]!.payload, `payload del ASIGNADO del bulto ${i + 1}`).toMatchObject(ruta);
      const recibido = eventos("CUSTODIA_REPARTIDOR", x.id);
      expect(recibido, `CUSTODIA_REPARTIDOR del bulto ${i + 1}`).toHaveLength(1);
      expect(recibido[0]!.actor_id, "recibe A").toBe(e.a.usuario_id);
      expect(recibido[0]!.payload, `payload de la recepción del bulto ${i + 1}`).toMatchObject(ruta);
    }

    // TRANSFERENCIA del bulto 2: la registra B, en su hoja y vehículo, con A como quien entrega.
    const transferencia = eventos("TRANSFERENCIA", e.bultos[1]);
    expect(transferencia, "una TRANSFERENCIA").toHaveLength(1);
    expect(transferencia[0]!.actor_id, "recibe B").toBe(e.b.usuario_id);
    expect(transferencia[0]!.payload, "payload de la TRANSFERENCIA").toMatchObject({
      hoja_ruta_id: e.hoja_b,
      vehiculo_id: hb.vehiculo_id,
      entrega_repartidor_id: e.a.usuario_id,
    });
    expect(eventos("TRANSFERENCIA", e.bultos[0]), "el bulto 1 no se transfirió").toHaveLength(0);

    // Salida de la hoja de A con responsable (la registró el coordinador del simulacro salvo una hoja reusada EN_CURSO).
    expect(ha.estado, "hoja de A").toBe("EN_CURSO");
    expect(ha.salida_en, "hora de la salida").toBeTruthy();
    if (e.salida === "REGISTRADA") expect(ha.salida_autorizada_por, "responsable de la salida").toBe(e.coordinador_id);
    else expect(ha.salida_autorizada_por, "responsable de la salida existente").toBeTruthy();

    const lineas = [
      "# Compuerta 3.1: resumen sin datos personales",
      "",
      `- Cuenta ${e.cuenta_id}; envío ${e.envio_id} (${e.prefijo}), 2 bultos; fecha ${e.fecha}`,
      `- Rechazo legal: VEHICULO_NO_APTO con SOAT_VENCIDO (vehículo ${e.vehiculo_vencido_a.id})`,
      `- Hoja de A N.º ${ha.numero} (${ha.id}): ${ha.estado}, vehículo ${ha.vehiculo_id}, reusada=${e.hoja_reusada?.a}, salida ${e.salida} autorizada por ${ha.salida_autorizada_por}`,
      `- Hoja de B N.º ${hb.numero} (${hb.id}): ${hb.estado}, vehículo ${hb.vehiculo_id}, reusada=${e.hoja_reusada?.b}`,
      `- Avisos de la asignación: ${(e.avisos_asignacion ?? []).map((x) => x.join("+") || "ninguno").join(" | ")}`,
      `- Bulto 1 (${e.bultos[0]}): EN_PODER_REPARTIDOR con A, hoja de A; ASIGNADO y CUSTODIA_REPARTIDOR con hoja y vehículo`,
      `- Bulto 2 (${e.bultos[1]}): EN_PODER_REPARTIDOR con B, hoja de B; TRANSFERENCIA con entrega_repartidor_id = A`,
      "",
      "## Pasos",
      "",
      ...e.pasos.map((p) => `- ${p}`),
      `- ${new Date().toISOString()} verificar: OK (falta la comparación de custodia del script)`,
      "",
    ];
    escribirPrivado(carpeta, ARCHIVO_RESUMEN, lineas.join("\n"));
    guardarEstado(carpeta, { ...e, pasos: [...e.pasos, `${new Date().toISOString()} verificar: OK`] });
  });
});
