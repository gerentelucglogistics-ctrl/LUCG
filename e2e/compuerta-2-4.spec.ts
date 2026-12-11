import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect as expectBase } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test, tokenDePagina } from "./consola";
import { fueraDelRepo } from "./fuera-del-repo";
import { escribir, hoyBogota } from "./recepcion-datos";

// Compuerta de la fase 2.4 (D-10) contra la consola de dev con la sesión del coordinador del simulacro. NO forma parte de
// e2e:dev ni de CI (proyecto `compuerta-dev-2-4`): se corre a mano con `scripts/compuerta-2-4.sh`, que entre pasos lee
// cada PDF con zxing (`apps/api/scripts/leer_etiquetas.py`) y deja en la salida `leidos-<pdf>.txt`.
//
//   COMPUERTA_PASO=preparar   cuenta DIRECTO «Simulacro H2» (creada o reutilizada por API); sube por la consola dos
//                             relaciones .csv sintéticas: A con un envío de 2 bultos sin código, uno con el rótulo
//                             genérico GEN-<sufijo> y uno que quedará faltante; B con otro envío con el mismo GEN-<sufijo>.
//                             Comprueba que el resolvedor da AMBIGUO para GEN-<sufijo>; pide por API el PDF por defecto de
//                             A, el PDF a pedido del bulto GEN de A y crea por API un envío de formulario sin la caja con
//                             su PDF. Deja cada PDF con `esperados-<pdf>.txt` y `simulacro-2-4.json` (ids).
//   COMPUERTA_PASO=escanear   en la recepción de A escribe en el campo del lector los códigos que leyó zxing
//                             (`leidos-a-*.txt`, no los esperados) y comprueba RECIBIDO; el código a pedido resuelve con
//                             nivel `etiqueta`; lee SOBR-<sufijo>, registra el sobrante, «Crear envío» con 1 bulto y
//                             guarda el PDF de «Imprimir etiquetas» (`sobrante.pdf` y sus esperados).
//   COMPUERTA_PASO=verificar  el código del sobrante leído por zxing da YA_RECIBIDO; en la recepción de la relación de
//                             captura, los códigos del envío de formulario dan RECIBIDO; cierra la recepción de A sin leer
//                             el faltante y comprueba el acta (FALTANTE, SOBRANTE con guía LUCG, RECIBIDO, huella).
//                             Escribe `resumen-2-4.txt` con conteos, número de acta y resultado por paso.
//
// Datos personales (T-2.4-46, T-2.4-47): todo es sintético; el proyecto corre sin capturas, trazas ni video y la salida va
// fuera del repo con permisos 700/600. Títulos, mensajes y resumen llevan solo códigos, conteos, estados e ids.

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["preparar", "escanear", "verificar"];
const API = process.env.BASE_URL_API ?? "";
const NOMBRE_CUENTA = "Simulacro H2";
const ARCHIVO_IDS = "simulacro-2-4.json";
const ARCHIVO_RESUMEN = "resumen-2-4.txt";

// ---------------------------------------------------------------------------------------------------------------
// Entradas y salida privada
// ---------------------------------------------------------------------------------------------------------------

function exigir(condicion: boolean, mensaje: string): void {
  if (!condicion) throw new Error(mensaje);
}

/** Carpeta de salida privada: existe y está fuera del repo (PDF, códigos e ids nunca se versionan). */
function salida(): string {
  const carpeta = process.env.SIMULACRO_SALIDA?.trim();
  exigir(Boolean(carpeta), "falta SIMULACRO_SALIDA");
  exigir(fueraDelRepo(carpeta!), "SIMULACRO_SALIDA debe estar fuera del repo");
  fs.mkdirSync(carpeta!, { recursive: true, mode: 0o700 });
  return carpeta!;
}

const escribirPrivado = (carpeta: string, nombre: string, contenido: string | Buffer) =>
  fs.writeFileSync(path.join(carpeta, nombre), contenido, { mode: 0o600 });

/** Un código por línea, sin vacíos ni repetidos (Code128 y QR de una etiqueta dan el mismo texto). */
function codigosDe(carpeta: string, nombre: string): string[] {
  const ruta = path.join(carpeta, nombre);
  exigir(fs.existsSync(ruta), `falta ${nombre} en la salida (¿corrió el paso leer?)`);
  return [...new Set(fs.readFileSync(ruta, "utf8").split("\n").map((l) => l.trim()).filter(Boolean))];
}

/** PDF y sus códigos esperados (`<guía>-NN`, calculados con las respuestas de la API). */
function guardarPdf(carpeta: string, nombre: string, pdf: Buffer, esperados: string[]) {
  escribirPrivado(carpeta, `${nombre}.pdf`, pdf);
  escribirPrivado(carpeta, `esperados-${nombre}.txt`, esperados.join("\n") + "\n");
}

type Ids = {
  cuenta_id: string;
  sufijo: string;
  relacion_a: string;
  relacion_b: string;
  relacion_captura: string;
  envio_formulario: string;
  generico: string;
  faltante: string;
  sobrante: string;
  /** Códigos de bulto que la recepción de A debe dar como RECIBIDO (los sintéticos de A1 y el genérico de A2). */
  recibidos_a: string[];
  guia_sobrante?: string;
};

const leerIds = (carpeta: string) => JSON.parse(fs.readFileSync(path.join(carpeta, ARCHIVO_IDS), "utf8")) as Ids;
const guardarIds = (carpeta: string, ids: Ids) => escribirPrivado(carpeta, ARCHIVO_IDS, JSON.stringify(ids, null, 2) + "\n");

/** Una línea por paso en el resumen (sin datos personales). */
const anotar = (carpeta: string, linea: string) =>
  fs.appendFileSync(path.join(carpeta, ARCHIVO_RESUMEN), `${new Date().toISOString()} ${linea}\n`, { mode: 0o600 });

// ---------------------------------------------------------------------------------------------------------------
// Datos sintéticos
// ---------------------------------------------------------------------------------------------------------------

type Envio = { referencia: string; bultos: number; codigos: string[] };
type Simulacro = { sufijo: string; prefijo: string; a: Envio[]; b: Envio[]; generico: string; faltante: string; sobrante: string };

/** Mismo cálculo que `plantilla.codigos_de_bultos` (D-05): sin códigos, la referencia o `{referencia}#{i}`. */
const sinteticos = (referencia: string, n: number) =>
  n === 1 ? [referencia] : Array.from({ length: n }, (_, i) => `${referencia}#${i + 1}`);

function nuevoSimulacro(): Simulacro {
  const sufijo = `${Date.now().toString(36).slice(-5)}${randomUUID().slice(0, 2)}`.toUpperCase();
  const prefijo = `SIM24-${sufijo}`;
  const generico = `GEN-${sufijo}`;
  const faltante = `${prefijo}-F01`;
  return {
    sufijo,
    prefijo,
    generico,
    faltante,
    sobrante: `SOBR-${sufijo}`,
    a: [
      { referencia: `${prefijo}-A1`, bultos: 2, codigos: [] }, // sin código: etiqueta LUCG por defecto
      { referencia: `${prefijo}-A2`, bultos: 1, codigos: [generico] }, // rótulo genérico: etiqueta a pedido
      { referencia: `${prefijo}-A3`, bultos: 1, codigos: [faltante] }, // nunca se lee: FALTANTE
    ],
    b: [{ referencia: `${prefijo}-B1`, bultos: 1, codigos: [generico] }],
  };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`), con destinatarios, teléfonos y direcciones de prueba. */
function csv(envios: Envio[], grupo: string): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...envios.map((e, i) => {
      const n = i + 1;
      const codigos = e.codigos.length > 1 ? `"${e.codigos.join(";")}"` : (e.codigos[0] ?? "");
      return `${e.referencia};${e.bultos};${codigos};Destinatario Simulacro ${grupo}${n};300000000${n};Calle ${n} # ${n}-${n};Apartadó;50000;0;Simulacro 2.4`;
    }),
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

// ---------------------------------------------------------------------------------------------------------------
// API con la sesión de la página (el token nunca se imprime)
// ---------------------------------------------------------------------------------------------------------------

type Cuenta = { id: string; nombre: string };
type Contrato = { estado: string };
type Relacion = { id: string; estado: string; envios_creados: number; filas_error: number };
type Candidato = { envio_id: string; guia_lucg: string; bulto_id: string | null };
type Resolucion = { resultado: string; nivel: string; candidatos: Candidato[] };
type Captura = { id: string; guia_lucg: string; relacion_id: string; recibido: boolean; bultos: { codigo_etiqueta: string }[] };
type EnvioDetalle = { bultos: { id: string; codigo: string }[] };
type Pagina<T> = { total: number; items: T[] };
type Renglon = { tipo: string; codigo_bulto: string | null; guia_lucg?: string | null };
type Acta = {
  id: string;
  numero: number;
  huella_verificada: boolean;
  totales: { esperados: number; recibidos: number; faltantes: number; sobrantes: number; danados: number };
  renglones: Renglon[];
};

const leer = <T>(page: Page, ruta: string) => apiConSesion<T>(page, "GET", ruta);
const resolver = (page: Page, ref: string) => leer<Resolucion>(page, `/api/v1/envios/resolver?ref=${encodeURIComponent(ref)}`);

/** PDF de `POST /api/v1/etiquetas` con su propia Idempotency-Key; el error solo lleva el código del problema. */
async function pedirPdf(page: Page, pedido: Record<string, unknown>): Promise<Buffer> {
  const r = await page.request.fetch(`${API}/api/v1/etiquetas`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    data: pedido,
  });
  if (!r.ok()) {
    const cuerpo = (await r.json().catch(() => ({}))) as { title?: string };
    throw new Error(`POST /api/v1/etiquetas: HTTP ${r.status()} ${cuerpo.title ?? ""}`.trim());
  }
  expect(r.headers()["content-type"]).toMatch(/^application\/pdf/);
  return r.body();
}

/** Crea la cuenta del simulacro o la reutiliza (con contrato vigente y operador responsable: la impresión lo exige). */
async function prepararCuenta(page: Page): Promise<string> {
  const cuentas = await leer<Cuenta[]>(page, "/api/v1/cuentas?tipo=DIRECTO");
  const iguales = cuentas.filter((c) => c.nombre === NOMBRE_CUENTA);
  exigir(iguales.length <= 1, `hay ${iguales.length} cuentas «${NOMBRE_CUENTA}»`);
  const cuenta =
    iguales[0] ??
    (await escribir<Cuenta>(page, "POST", "/api/v1/cuentas", {
      tipo: "DIRECTO",
      nombre: NOMBRE_CUENTA,
      contrato_inicial: {
        vigente_desde: hoyBogota(),
        modalidad_legal: "SUBCONTRATISTA",
        operador_responsable: { razon_social: "Simulacro H2 Operador", nit: "900000000-1" },
      },
    }));
  const contratos = await leer<Contrato[]>(page, `/api/v1/cuentas/${cuenta.id}/contratos`);
  exigir(contratos.some((c) => c.estado === "VIGENTE"), "la cuenta del simulacro no tiene contrato vigente");
  return cuenta.id;
}

/** Envío de una referencia de la relación (resolvedor, nivel referencia): id y guía. */
async function envioDe(page: Page, referencia: string): Promise<Candidato> {
  const r = await resolver(page, referencia);
  exigir(r.resultado === "ENCONTRADO" && r.candidatos.length === 1, `la referencia ${referencia} no resolvió a un envío`);
  return r.candidatos[0]!;
}

// ---------------------------------------------------------------------------------------------------------------
// Pantallas
// ---------------------------------------------------------------------------------------------------------------

const cifra = (page: Page, clave: string) => page.getByTestId(`cifra-${clave}`);

async function subirRelacion(page: Page, archivo: string, contenido: Buffer, esperados: number): Promise<string> {
  await page.goto("/consola/relaciones");
  await expect(page.getByRole("heading", { name: "Relaciones de llegada" })).toBeVisible();
  await page.getByRole("main").getByLabel("Cuenta de la relación", { exact: true }).click();
  await page.getByRole("option", { name: NOMBRE_CUENTA, exact: true }).click();
  await page.getByLabel("Fecha anunciada de llegada").fill(hoyBogota());
  await page.locator('input[type="file"]').setInputFiles({ name: archivo, mimeType: "text/csv", buffer: contenido });
  await expect(page.getByTestId("archivo-nombre")).toHaveText(archivo);
  await page.getByRole("button", { name: "Subir relación", exact: true }).click();
  await expect(page).toHaveURL(/\/consola\/relaciones\/[0-9a-f-]{36}/);
  const id = new URL(page.url()).pathname.split("/").pop()!;
  await expect(page.getByText(/Estado:\s*Abierta/)).toBeVisible({ timeout: 90_000 });
  await expect(cifra(page, "esperados")).toHaveText(String(esperados));
  const relacion = await leer<Relacion>(page, `/api/v1/relaciones/${id}`);
  expect(relacion).toMatchObject({ estado: "ABIERTA", filas_error: 0 });
  return id;
}

async function abrirRecepcion(page: Page, relacionId: string) {
  await page.goto(`/consola/recepcion/${relacionId}`);
  await expect(page.getByRole("heading", { name: `Recepción de ${NOMBRE_CUENTA}` })).toBeVisible();
}

/** Lector en modo teclado: escribe el código y envía Enter en el campo del lector. */
async function leerConLector(page: Page, codigo: string) {
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

/** Lee `codigo` y espera el aviso del resultado (texto de la consola por tipo de resultado). */
async function leerYEsperar(page: Page, codigo: string, aviso: RegExp) {
  await leerConLector(page, codigo);
  await expect(page.getByText(aviso).first()).toBeVisible();
}

// ---------------------------------------------------------------------------------------------------------------
// Pruebas
// ---------------------------------------------------------------------------------------------------------------

test.describe.configure({ mode: "serial" });

test.beforeEach(() => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  exigir(PASOS.includes(PASO ?? ""), "COMPUERTA_PASO debe ser preparar, escanear o verificar");
  exigir(API !== "", "falta BASE_URL_API");
  exigir(Boolean(process.env.E2E_SUPABASE_URL), "falta E2E_SUPABASE_URL");
});

test.describe("preparar: relaciones A y B, AMBIGUO del genérico, PDF por defecto, a pedido y de formulario", () => {
  test.skip(PASO !== "preparar", "otro paso");

  test("dos relaciones abiertas y tres PDF con sus códigos esperados", async ({ page }) => {
    test.setTimeout(5 * 60_000);
    const carpeta = salida();
    await page.goto("/consola");
    const cuentaId = await prepararCuenta(page);
    const s = nuevoSimulacro();

    const relacionA = await subirRelacion(page, `${s.prefijo}-A.csv`, csv(s.a, "A"), 4);
    const relacionB = await subirRelacion(page, `${s.prefijo}-B.csv`, csv(s.b, "B"), 1);

    // El rótulo genérico está en las dos relaciones: el resolvedor no puede elegir (D-08).
    const generico = await resolver(page, s.generico);
    expect(generico.resultado, "resolvedor del rótulo genérico").toBe("AMBIGUO");

    // PDF por defecto de A: solo los bultos sin código propio (los 2 de A1).
    const a1 = await envioDe(page, s.a[0]!.referencia);
    guardarPdf(carpeta, "a-defecto", await pedirPdf(page, { relacion_id: relacionA }), [`${a1.guia_lucg}-01`, `${a1.guia_lucg}-02`]);

    // PDF a pedido del bulto genérico de A2 (D-08: salida al AMBIGUO).
    const a2 = await envioDe(page, s.a[1]!.referencia);
    const bultoGen = (await leer<EnvioDetalle>(page, `/api/v1/envios/${a2.envio_id}`)).bultos.find((b) => b.codigo === s.generico);
    exigir(bultoGen !== undefined, "el envío A2 no tiene el bulto genérico");
    guardarPdf(
      carpeta,
      "a-pedido",
      await pedirPdf(page, { envio_id: a2.envio_id, bulto_ids: [bultoGen!.id], a_pedido: true }),
      [`${a2.guia_lucg}-01`],
    );

    // Envío de formulario sin la caja (D-03): queda en la relación de captura por recibir.
    const captura = await escribir<Captura>(page, "POST", "/api/v1/capturas", {
      cuenta_id: cuentaId,
      caja_aqui: false,
      bultos: 2,
      referencia: `${s.prefijo}-FORM`,
      destinatario: "Destinatario Simulacro Formulario",
      telefono: "3000000009",
      direccion: "Calle 9 # 9-9",
      municipio: "Turbo",
      hora_dispositivo: new Date().toISOString(),
    });
    expect(captura.recibido, "el envío de formulario sin la caja queda por recibir").toBe(false);
    guardarPdf(
      carpeta,
      "formulario",
      await pedirPdf(page, { envio_id: captura.id }),
      captura.bultos.map((b) => b.codigo_etiqueta),
    );

    guardarIds(carpeta, {
      cuenta_id: cuentaId,
      sufijo: s.sufijo,
      relacion_a: relacionA,
      relacion_b: relacionB,
      relacion_captura: captura.relacion_id,
      envio_formulario: captura.id,
      generico: s.generico,
      faltante: s.faltante,
      sobrante: s.sobrante,
      recibidos_a: [...sinteticos(s.a[0]!.referencia, 2), s.generico],
    });
    escribirPrivado(carpeta, ARCHIVO_RESUMEN, `# Compuerta 2.4 (D-10): resumen sin datos personales\n`);
    anotar(carpeta, `preparar: OK relacion_a=${relacionA} relacion_b=${relacionB} captura=${captura.relacion_id} generico=AMBIGUO pdf=3`);
  });
});

test.describe("escanear: códigos leídos por zxing en la recepción de A y sobrante convertido en envío", () => {
  test.skip(PASO !== "escanear", "otro paso");

  test("RECIBIDO por etiqueta, nivel etiqueta del código a pedido y PDF del sobrante", async ({ page }) => {
    test.setTimeout(5 * 60_000);
    const carpeta = salida();
    const ids = leerIds(carpeta);
    const leidos = [...codigosDe(carpeta, "leidos-a-defecto.txt"), ...codigosDe(carpeta, "leidos-a-pedido.txt")];
    const [aPedido] = codigosDe(carpeta, "leidos-a-pedido.txt");

    await page.goto("/consola");
    await abrirRecepcion(page, ids.relacion_a);
    for (const codigo of leidos) await leerYEsperar(page, codigo, /^Recibido: /);
    await expect(cifra(page, "recibidos")).toHaveText(String(leidos.length));

    const etiqueta = await resolver(page, aPedido!);
    expect(etiqueta, "resolvedor del código a pedido").toMatchObject({ resultado: "ENCONTRADO", nivel: "etiqueta" });

    // Sobrante: un código que no está en la relación abre el diálogo; se convierte en envío con 1 bulto (D-02).
    await leerConLector(page, ids.sobrante);
    const sobrante = page.getByRole("dialog", { name: "Registrar sobrante" });
    await expect(sobrante.getByLabel("Código leído")).toHaveValue(ids.sobrante);
    await sobrante.getByRole("button", { name: "Registrar sobrante" }).click();
    await expect(sobrante).toBeHidden();
    const lista = page.locator("section").filter({ has: page.getByRole("heading", { name: "Sobrantes de la sesión" }) });
    await lista.getByRole("button", { name: `Crear envío de ${ids.sobrante}` }).click();
    const dialogo = page.getByRole("dialog", { name: "Crear envío del sobrante" });
    await dialogo.getByLabel("Bultos presentes", { exact: true }).fill("1");
    await dialogo.getByLabel("Destinatario", { exact: true }).fill("Destinatario Simulacro Sobrante");
    await dialogo.getByLabel("Teléfono", { exact: true }).fill("3000000008");
    await dialogo.getByLabel("Dirección", { exact: true }).fill("Calle 8 # 8-8");
    await dialogo.getByLabel("Municipio", { exact: true }).fill("Apartadó");
    await dialogo.getByRole("button", { name: "Crear envío", exact: true }).click();
    const creado = dialogo.getByText(/^Envío creado: guía LUCG LUCG\d{9}$/);
    await expect(creado).toBeVisible();
    const guia = (await creado.textContent())!.match(/LUCG\d{9}/)![0];

    const respuesta = page.waitForResponse((r) => r.url().endsWith("/api/v1/etiquetas") && r.request().method() === "POST");
    await dialogo.getByRole("button", { name: "Imprimir etiquetas" }).click();
    const r = await respuesta;
    expect(r.status(), "PDF del sobrante").toBe(200);
    guardarPdf(carpeta, "sobrante", await r.body(), [`${guia}-01`]);
    await dialogo.getByRole("button", { name: "Listo" }).click();
    await expect(lista.getByText(`Guía ${guia}`)).toBeVisible();

    guardarIds(carpeta, { ...ids, guia_sobrante: guia });
    anotar(carpeta, `escanear: OK recibidos_por_etiqueta=${leidos.length} a_pedido=etiqueta sobrante_con_guia=1`);
  });
});

test.describe("verificar: YA_RECIBIDO del sobrante, recepción por etiqueta en la captura y acta de A", () => {
  test.skip(PASO !== "verificar", "otro paso");

  test("acta con FALTANTE, SOBRANTE con guía LUCG, RECIBIDO esperados y huella", async ({ page }) => {
    test.setTimeout(5 * 60_000);
    const carpeta = salida();
    const ids = leerIds(carpeta);
    exigir(Boolean(ids.guia_sobrante), "falta la guía del sobrante (¿corrió el paso escanear?)");
    const [sobrante] = codigosDe(carpeta, "leidos-sobrante.txt");
    const formulario = codigosDe(carpeta, "leidos-formulario.txt");

    await page.goto("/consola");
    await abrirRecepcion(page, ids.relacion_a);
    await leerYEsperar(page, sobrante!, /^Este bulto ya estaba recibido: /);

    // Relación de captura (ADR-027): el envío de formulario se recibe al leer su etiqueta.
    await abrirRecepcion(page, ids.relacion_captura);
    await expect(cifra(page, "recibidos")).toHaveText(/^\d+$/);
    const antes = Number(await cifra(page, "recibidos").textContent());
    for (const codigo of formulario) await leerYEsperar(page, codigo, /^Recibido: /);
    await expect(cifra(page, "recibidos")).toHaveText(String(antes + formulario.length));

    // Cierre de A sin leer el faltante.
    await abrirRecepcion(page, ids.relacion_a);
    await page.getByRole("button", { name: "Cerrar recepción y emitir acta" }).click();
    await page.getByRole("alertdialog").or(page.getByRole("dialog")).getByRole("button", { name: "Emitir acta" }).click();
    await expect(page).toHaveURL(/\/consola\/actas\/[0-9a-f-]{36}/);
    const actaId = new URL(page.url()).pathname.split("/").pop()!;
    await expect(page.getByRole("heading", { name: /Acta de recepción N\.º \d+/ })).toBeVisible();

    const acta = await leer<Acta>(page, `/api/v1/actas/${actaId}`);
    const de = (tipo: string) => acta.renglones.filter((r) => r.tipo === tipo);
    expect(acta.huella_verificada, "huella del acta").toBe(true);
    expect(de("FALTANTE").map((r) => r.codigo_bulto), "el bulto no leído es faltante").toContain(ids.faltante);
    const sobrantes = de("SOBRANTE").filter((r) => r.codigo_bulto === ids.sobrante);
    expect(sobrantes, "un sobrante con el código leído").toHaveLength(1);
    expect(sobrantes[0]!.guia_lucg, "el sobrante lleva la guía de su envío").toBe(ids.guia_sobrante);
    const recibidos = de("RECIBIDO").map((r) => r.codigo_bulto);
    for (const codigo of ids.recibidos_a) expect(recibidos, "recibidos por etiqueta").toContain(codigo);
    expect(acta.totales).toMatchObject({ faltantes: de("FALTANTE").length, sobrantes: de("SOBRANTE").length });

    const conteo = ["RECIBIDO", "FALTANTE", "SOBRANTE", "DANADO"].map((t) => `${t}=${de(t).length}`).join(" ");
    anotar(carpeta, `verificar: OK sobrante=YA_RECIBIDO formulario_recibidos=${formulario.length} acta=${acta.numero} ${conteo} huella=verificada`);
  });
});
