import { execFileSync } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { Page, Response } from "@playwright/test";
import { anularConteosAbiertos } from "./bodega-datos";
import { expect as expectBase } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test } from "./consola";
import { fueraDelRepo } from "./fuera-del-repo";
import { escribir, hoyBogota } from "./recepcion-datos";

// Compuerta de la fase 2.5 (D-19) contra la consola de dev con la sesión del coordinador del simulacro. NO forma parte de
// e2e:dev ni de CI (proyecto `compuerta-dev-2-5`): se corre a mano con `scripts/compuerta-2-5.sh`. Todo pasa en la cuenta
// DIRECTO «Simulacro H2»; el estado de la corrida queda en `<salida>/compuerta-2-5.json`.
//
//   COMPUERTA_PASO=preparar    relación A por la consola (E1 de 2 bultos con código propio, E2 de 1 bulto con el rótulo
//                              genérico ROTULO-<sufijo> y E3 de 1 bulto que no llega) y relación B (E4, 1 bulto con el
//                              mismo rótulo: la plantilla rechaza un código repetido dentro de una relación). Recibe E1 por
//                              sus códigos y E2 y E4 por el rótulo (la relación de la sesión va primero: A → E2, B → E4;
//                              la guía de un envío con código propio da LEER_CODIGO_BULTO, D-05), cierra A con el
//                              faltante E3 (acta) y busca por API un envío IMILE de dev en
//                              RECIBIDO_BODEGA con un solo bulto (A2 de RESEARCH: si no hay, se detiene).
//   COMPUERTA_PASO=clasificar  clasifica el bulto 1 de E1; el rótulo da AMBIGUO con E2 y E4; imprime la etiqueta LUCG de E2,
//                              la lee con zxing (`apps/api/scripts/leer_etiquetas.py`) y la escanea → IDENTIFICADO como el
//                              bulto de E2 y lo clasifica (E4 no se toca); clasifica el envío IMILE por su guía sin que se
//                              ofrezca etiqueta.
//   COMPUERTA_PASO=retener     E4 sigue RECIBIDO_BODEGA y sin zona; se retiene desde su detalle, se ve en Retenidos y se
//                              libera desde ahí con la zona propuesta preseleccionada (D-17).
//   COMPUERTA_PASO=contar      anula los ABIERTO de «Simulacro H2» de corridas anteriores; abre un conteo filtrado por la
//                              cuenta, lee todo lo de la corrida menos el bulto 1 de E1 (DISPONIBLE) y además el bulto
//                              faltante E3; cierra, retiene el no encontrado como no ubicado y descarga el PDF.
//   COMPUERTA_PASO=verificar   por API: grupos del reporte, huella, PDF, NO_UBICADO en Retenidos, zona de E4 y el
//                              `payload.zona_id` del DESBLOQUEADO; escribe `<salida>/resumen.md`.
//
// Datos personales (T-2.5-61): todo es sintético; el proyecto corre sin capturas, trazas ni video y la salida va fuera
// del repo con permisos 700/600. Títulos, mensajes y resumen llevan solo códigos sintéticos, conteos, estados e ids. Del
// envío IMILE solo se guarda el id y la guía (en la salida privada, nunca en el resumen).

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["preparar", "clasificar", "retener", "contar", "verificar"];
const API = process.env.BASE_URL_API ?? "";
const NOMBRE_CUENTA = "Simulacro H2";
const MUNICIPIO = "Apartadó"; // una sola zona activa: la propuesta es determinista
const ARCHIVO_ESTADO = "compuerta-2-5.json";
const ARCHIVO_RESUMEN = "resumen.md";
const RAIZ_API = path.resolve(__dirname, "..", "apps", "api");

// ---------------------------------------------------------------------------------------------------------------
// Entradas y salida privada
// ---------------------------------------------------------------------------------------------------------------

function exigir(condicion: unknown, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

/** Carpeta de salida privada: existe y está fuera del repo (PDF, códigos e ids nunca se versionan). */
function salida(): string {
  const carpeta = process.env.SIMULACRO_SALIDA?.trim();
  exigir(carpeta, "falta SIMULACRO_SALIDA");
  exigir(fueraDelRepo(carpeta), "SIMULACRO_SALIDA debe estar fuera del repo");
  fs.mkdirSync(carpeta, { recursive: true, mode: 0o700 });
  return carpeta;
}

const escribirPrivado = (carpeta: string, nombre: string, contenido: string | Buffer) =>
  fs.writeFileSync(path.join(carpeta, nombre), contenido, { mode: 0o600 });

type EnvioSim = { envio_id: string; guia_lucg: string; bultos: { id: string; codigo: string }[] };

type Estado = {
  cuenta_id: string;
  sufijo: string;
  rotulo: string;
  relacion_a: string;
  relacion_b: string;
  acta_id: string;
  acta_numero: number;
  e1: EnvioSim;
  e2: EnvioSim;
  e3: EnvioSim;
  e4: EnvioSim;
  imile: { envio_id: string; guia: string };
  etiqueta_e2?: string;
  zona_e4?: string;
  conteo_id?: string;
  conteo_numero?: number;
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

// ---------------------------------------------------------------------------------------------------------------
// Datos sintéticos
// ---------------------------------------------------------------------------------------------------------------

type Fila = { referencia: string; bultos: number; codigos: string[] };

function nuevoSimulacro() {
  const sufijo = `${Date.now().toString(36).slice(-5)}${randomUUID().slice(0, 2)}`.toUpperCase();
  const prefijo = `SIM25-${sufijo}`;
  const rotulo = `ROTULO-${sufijo}`;
  const e1: Fila = { referencia: `${prefijo}-E1`, bultos: 2, codigos: [`${prefijo}-E1-1`, `${prefijo}-E1-2`] };
  const e2: Fila = { referencia: `${prefijo}-E2`, bultos: 1, codigos: [rotulo] };
  const e3: Fila = { referencia: `${prefijo}-E3`, bultos: 1, codigos: [`${prefijo}-E3-1`] };
  const e4: Fila = { referencia: `${prefijo}-E4`, bultos: 1, codigos: [rotulo] };
  return { sufijo, prefijo, rotulo, e1, e2, e3, e4 };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`), con destinatarios, teléfonos y direcciones de prueba. */
function csv(filas: Fila[], grupo: string): Buffer {
  const lineas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...filas.map((e, i) => {
      const n = i + 1;
      const codigos = e.codigos.length > 1 ? `"${e.codigos.join(";")}"` : (e.codigos[0] ?? "");
      return `${e.referencia};${e.bultos};${codigos};Destinatario Simulacro ${grupo}${n};300000000${n};Calle ${n} # ${n}-${n};${MUNICIPIO};50000;0;Simulacro 2.5`;
    }),
  ];
  return Buffer.from(`﻿${lineas.join("\r\n")}\r\n`, "utf8");
}

/**
 * Huella del contenido congelado con el criterio de ADR-018 (`json.dumps(sort_keys=True, separators=(",", ":"))`,
 * `ensure_ascii`): claves ordenadas, sin espacios y todo carácter no ASCII como `\uXXXX`.
 */
function huellaDe(valor: unknown): string {
  const canonico = (v: unknown): string => {
    if (Array.isArray(v)) return `[${v.map(canonico).join(",")}]`;
    if (v !== null && typeof v === "object") {
      const o = v as Record<string, unknown>;
      return `{${Object.keys(o)
        .sort()
        .map((k) => `${JSON.stringify(k)}:${canonico(o[k])}`)
        .join(",")}}`;
    }
    return JSON.stringify(v);
  };
  const ascii = canonico(valor).replace(/[\u0080-￿]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);
  return createHash("sha256").update(ascii).digest("hex");
}

// ---------------------------------------------------------------------------------------------------------------
// API con la sesión de la página (el token nunca se imprime)
// ---------------------------------------------------------------------------------------------------------------

type Zona = { id: string; nombre: string };
type Cuenta = { id: string; nombre: string };
type Candidato = { envio_id: string; guia_lucg: string };
type Resolucion = { resultado: string; candidatos: Candidato[] };
type Evento = { tipo: string; payload: Record<string, unknown> };
type Envio = {
  id: string;
  guia_lucg: string;
  estado_operativo: string;
  zona: Zona | null;
  bultos: { id: string; codigo: string; estado: string }[];
  eventos: Evento[];
};
type Pendiente = { envio_id: string; guia: string | null; estado_operativo: string };
type Renglon = { grupo: string; bulto_id: string | null; estado: string | null };
type Conteo = {
  id: string;
  numero: number;
  estado: string;
  huella: string | null;
  contenido: { totales: Record<string, number>; renglones: Renglon[] } | null;
};
type Retenido = { bulto_id: string; motivo: string | null };
type Acta = {
  numero: number;
  huella_verificada: boolean;
  renglones: { tipo: string; codigo_bulto: string | null }[];
};
type LecturaClasificacion = {
  resultado: string;
  bulto_id: string | null;
  envio_id: string | null;
  requiere_confirmar_diferencia: boolean;
  zona_propuesta: Zona | null;
  candidatos: (Candidato & { bulto_id: string; admite_etiqueta: boolean })[];
};

const leer = <T>(page: Page, ruta: string) => apiConSesion<T>(page, "GET", ruta);
const envio = (page: Page, id: string) => leer<Envio>(page, `/api/v1/envios/${id}`);

/** Crea la cuenta del simulacro o la reutiliza (con contrato vigente: la impresión de etiquetas lo exige). */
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
  const contratos = await leer<{ estado: string }[]>(page, `/api/v1/cuentas/${cuenta.id}/contratos`);
  exigir(contratos.some((c) => c.estado === "VIGENTE"), "la cuenta del simulacro no tiene contrato vigente");
  return cuenta.id;
}

/** Envío de una referencia (resolvedor, nivel referencia) con sus bultos. */
async function envioDe(page: Page, referencia: string): Promise<EnvioSim> {
  const r = await leer<Resolucion>(page, `/api/v1/envios/resolver?ref=${encodeURIComponent(referencia)}`);
  exigir(r.resultado === "ENCONTRADO" && r.candidatos.length === 1, `la referencia ${referencia} no resolvió a un envío`);
  const e = await envio(page, r.candidatos[0]!.envio_id);
  return { envio_id: e.id, guia_lucg: e.guia_lucg, bultos: e.bultos.map((b) => ({ id: b.id, codigo: b.codigo })) };
}

/**
 * Un envío IMILE de dev en RECIBIDO_BODEGA, con un solo bulto (su guía lo identifica) y sin zona (A2 de RESEARCH;
 * solo lectura). Si no hay ninguno, la compuerta se detiene con un mensaje claro.
 */
async function envioImile(page: Page): Promise<{ envio_id: string; guia: string }> {
  const cuentas = await leer<Cuenta[]>(page, "/api/v1/cuentas?conector=IMILE");
  for (const cuenta of cuentas) {
    for (let posicion = 0; posicion < 2_000; posicion += 500) {
      const pagina = await leer<{ total: number; items: Pendiente[] }>(
        page,
        `/api/v1/seguimiento/pendientes?cuenta_id=${cuenta.id}&posicion=${posicion}&limite=500`,
      );
      for (const p of pagina.items.filter((x) => x.estado_operativo === "RECIBIDO_BODEGA" && x.guia)) {
        const e = await envio(page, p.envio_id);
        if (e.bultos.length === 1 && e.bultos[0]!.estado === "RECIBIDO_BODEGA" && e.zona === null) {
          return { envio_id: e.id, guia: p.guia! };
        }
      }
      if (posicion + 500 >= pagina.total) break;
    }
  }
  throw new Error(
    "no hay en dev un envío IMILE en RECIBIDO_BODEGA con un bulto y sin zona (A2 de RESEARCH): importa una llegada a la cuenta IMILE de dev y repite preparar",
  );
}

// ---------------------------------------------------------------------------------------------------------------
// Pantallas
// ---------------------------------------------------------------------------------------------------------------

/** Lector en modo teclado: escribe el código y envía Enter; devuelve la respuesta de la API a esa lectura. */
async function leerConLector(page: Page, codigo: string, ruta: RegExp): Promise<Response> {
  const respuesta = page.waitForResponse((r) => ruta.test(new URL(r.url()).pathname) && r.request().method() === "POST");
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
  const r = await respuesta;
  expect(r.status(), `lectura de ${codigo}`).toBe(200);
  return r;
}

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
  await expect(page.getByTestId("cifra-esperados")).toHaveText(String(esperados));
  return id;
}

/** Recibe cada código en la recepción de la relación (RECIBIDO por la API). */
async function recibir(page: Page, relacionId: string, codigos: string[]) {
  await page.goto(`/consola/recepcion/${relacionId}`);
  await expect(page.getByRole("heading", { name: `Recepción de ${NOMBRE_CUENTA}` })).toBeVisible();
  for (const codigo of codigos) {
    const r = await leerConLector(page, codigo, new RegExp(`/api/v1/relaciones/${relacionId}/lecturas$`));
    expect(((await r.json()) as { resultado: string }).resultado, `recepción de ${codigo}`).toBe("RECIBIDO");
  }
}

const LECTURA_CLASIFICAR = /\/api\/v1\/bodega\/clasificacion\/lecturas$/;

async function leerParaClasificar(page: Page, codigo: string): Promise<LecturaClasificacion> {
  return (await (await leerConLector(page, codigo, LECTURA_CLASIFICAR)).json()) as LecturaClasificacion;
}

/**
 * Confirma la zona del bulto identificado: la propuesta si la hay (viene marcada, D-01) o la primera del catálogo; marca
 * la diferencia si la pantalla la pide (D-05). Devuelve la zona.
 */
async function confirmarZona(page: Page, l: LecturaClasificacion): Promise<string> {
  expect(l.resultado, "lectura identificada").toBe("IDENTIFICADO");
  const selector = page.getByLabel("Zona", { exact: true });
  let zona = l.zona_propuesta?.nombre;
  if (zona) {
    await expect(selector).toHaveText(zona);
  } else {
    const zonas = await leer<Zona[]>(page, "/api/v1/bodega/zonas");
    exigir(zonas.length > 0, "no hay zonas activas en el catálogo");
    zona = zonas[0]!.nombre;
    await selector.click();
    await page.getByRole("option", { name: zona, exact: true }).click();
  }
  if (l.requiere_confirmar_diferencia) await page.getByLabel("Confirmo que se clasifica con la diferencia").check();
  await page.getByRole("button", { name: "Confirmar zona" }).click();
  await expect(page.getByText(`Clasificado en ${zona}.`)).toBeVisible();
  return zona;
}

/** Fila de la tabla de Retenidos de la cuenta con el bulto `codigo`. */
async function filaRetenido(page: Page, cuentaId: string, codigo: string) {
  await page.goto(`/consola/bodega/retenidos?cuenta_id=${cuentaId}`);
  await expect(page.getByRole("heading", { name: "Retenidos", exact: true })).toBeVisible();
  return page.getByRole("table", { name: "Bultos retenidos" }).getByRole("row").filter({ hasText: codigo });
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
  exigir(process.env.E2E_SUPABASE_URL, "falta E2E_SUPABASE_URL");
});

test.describe("preparar: relaciones A y B, recepción con faltante, acta y envío IMILE de dev", () => {
  test.skip(PASO !== "preparar", "otro paso");

  test("acta de A con FALTANTE, E4 recibido en B y un envío IMILE por clasificar", async ({ page }) => {
    test.setTimeout(6 * 60_000);
    const carpeta = salida();
    await page.goto("/consola");
    const imile = await envioImile(page); // antes de escribir nada: sin envío IMILE la corrida no empieza
    const cuentaId = await prepararCuenta(page);
    const s = nuevoSimulacro();

    const relacionA = await subirRelacion(page, `${s.prefijo}-A.csv`, csv([s.e1, s.e2, s.e3], "A"), 4);
    const relacionB = await subirRelacion(page, `${s.prefijo}-B.csv`, csv([s.e4], "B"), 1);
    const [e1, e2, e3, e4] = [
      await envioDe(page, s.e1.referencia),
      await envioDe(page, s.e2.referencia),
      await envioDe(page, s.e3.referencia),
      await envioDe(page, s.e4.referencia),
    ];

    // Cada caja por su rótulo (la guía de un envío con código propio da LEER_CODIGO_BULTO, D-05/ME-01). El rótulo
    // compartido no es AMBIGUO en la recepción: la relación de la sesión va primero (A → E2, B → E4).
    await recibir(page, relacionA, [...s.e1.codigos, ...s.e2.codigos]);
    await recibir(page, relacionB, [...s.e4.codigos]);

    // Cierre de A sin E3: acta con faltante (recepción con diferencias).
    await page.goto(`/consola/recepcion/${relacionA}`);
    await page.getByRole("button", { name: "Cerrar recepción y emitir acta" }).click();
    await page.getByRole("alertdialog").or(page.getByRole("dialog")).getByRole("button", { name: "Emitir acta" }).click();
    await expect(page).toHaveURL(/\/consola\/actas\/[0-9a-f-]{36}/);
    const actaId = new URL(page.url()).pathname.split("/").pop()!;
    const acta = await leer<Acta>(page, `/api/v1/actas/${actaId}`);
    expect(acta.huella_verificada, "huella del acta").toBe(true);
    const faltantes = acta.renglones.filter((r) => r.tipo === "FALTANTE").map((r) => r.codigo_bulto);
    expect(faltantes, "el acta tiene exactamente el faltante E3").toEqual(s.e3.codigos);

    const estado: Estado = {
      cuenta_id: cuentaId,
      sufijo: s.sufijo,
      rotulo: s.rotulo,
      relacion_a: relacionA,
      relacion_b: relacionB,
      acta_id: actaId,
      acta_numero: acta.numero,
      e1,
      e2,
      e3,
      e4,
      imile,
      pasos: [],
    };
    anotar(carpeta, estado, `preparar: OK acta=${acta.numero} faltantes=${faltantes.length} recibidos=4 imile=1`);
  });
});

test.describe("clasificar: zona propuesta, AMBIGUO resuelto con la etiqueta LUCG y envío IMILE por su guía", () => {
  test.skip(PASO !== "clasificar", "otro paso");

  test("E1 y E2 clasificados (E2 por su etiqueta a pedido) y el IMILE sin etiqueta", async ({ page }) => {
    test.setTimeout(6 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    await page.goto("/consola/bodega/clasificar");
    await expect(page.getByRole("heading", { name: "Clasificar", exact: true })).toBeVisible();

    // Bulto 1 de E1 por su código propio.
    await confirmarZona(page, await leerParaClasificar(page, e.e1.bultos[0]!.codigo));

    // El rótulo repetido: AMBIGUO con exactamente E2 y E4; la pantalla no elige (D-02).
    const ambiguo = await leerParaClasificar(page, e.rotulo);
    expect(ambiguo.resultado, "rótulo repetido").toBe("AMBIGUO");
    expect(ambiguo.candidatos.map((c) => c.envio_id).sort(), "candidatos del rótulo").toEqual(
      [e.e2.envio_id, e.e4.envio_id].sort(),
    );
    expect(ambiguo.candidatos.every((c) => c.admite_etiqueta), "cuenta sin conector: admite etiqueta").toBe(true);
    await expect(page.getByText("Imprima la etiqueta LUCG y léala.")).toBeVisible();

    // Etiqueta LUCG a pedido de E2 (la pestaña del PDF se cierra; el PDF sale de la respuesta de la API).
    const respuesta = page.waitForResponse((r) => r.url().endsWith("/api/v1/etiquetas") && r.request().method() === "POST");
    const pestana = page.context().waitForEvent("page").catch(() => null);
    await page.getByRole("button", { name: new RegExp(`^Imprimir etiqueta LUCG ${e.e2.guia_lucg}`) }).click();
    const r = await respuesta;
    expect(r.status(), "PDF de la etiqueta de E2").toBe(200);
    const pdf = path.join(carpeta, "etiqueta-e2.pdf");
    const esperados = path.join(carpeta, "esperados-etiqueta-e2.txt");
    escribirPrivado(carpeta, "etiqueta-e2.pdf", await r.body());
    escribirPrivado(carpeta, "esperados-etiqueta-e2.txt", `${e.e2.guia_lucg}-01\n`);
    await (await pestana)?.close();

    // zxing sobre el PDF (Code128 y QR con el mismo texto, comparado con los esperados): ese código es el que se escanea.
    const salidaZxing = execFileSync("uv", ["run", "--quiet", "python", "scripts/leer_etiquetas.py", pdf, "--esperados", esperados], {
      cwd: RAIZ_API,
      encoding: "utf8",
    });
    const leidos = [...new Set(salidaZxing.split("\n").map((l: string) => l.split("\t")[2]?.trim()).filter(Boolean))] as string[];
    expect(leidos, "códigos leídos por zxing").toHaveLength(1);
    const etiqueta = leidos[0]!;

    const deEtiqueta = await leerParaClasificar(page, etiqueta);
    expect(deEtiqueta.bulto_id, "la etiqueta identifica el bulto de E2").toBe(e.e2.bultos[0]!.id);
    await confirmarZona(page, deEtiqueta);

    // IMILE por su guía: se clasifica y nunca se ofrece etiqueta (nada de IMILE se reetiqueta).
    const imile = await leerParaClasificar(page, e.imile.guia);
    expect(imile.envio_id, "la guía IMILE identifica su envío").toBe(e.imile.envio_id);
    await expect(page.getByRole("button", { name: /^Imprimir etiqueta LUCG/ })).toHaveCount(0);
    await confirmarZona(page, imile);

    // E4 no se tocó: sigue sin clasificar.
    expect((await envio(page, e.e4.envio_id)).bultos.map((b) => b.estado), "E4 sin clasificar").toEqual(["RECIBIDO_BODEGA"]);
    anotar(carpeta, { ...e, etiqueta_e2: etiqueta }, "clasificar: OK clasificados=3 ambiguo=2_candidatos etiqueta_lucg=IDENTIFICADO imile_sin_etiqueta=1");
  });
});

test.describe("retener: E4 sin zona retenido desde su detalle y liberado desde Retenidos con la zona propuesta", () => {
  test.skip(PASO !== "retener", "otro paso");

  test("selector de zona con la propuesta preseleccionada (D-17)", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    await page.goto("/consola");
    const antes = await envio(page, e.e4.envio_id);
    exigir(
      antes.bultos.every((b) => b.estado === "RECIBIDO_BODEGA") && antes.zona === null,
      "E4 ya no está RECIBIDO_BODEGA sin zona: repite desde preparar",
    );
    const propuesta = (await leer<{ zona_propuesta: Zona | null }>(page, `/api/v1/bodega/envios/${e.e4.envio_id}/zona`))
      .zona_propuesta;
    exigir(propuesta, `el municipio ${MUNICIPIO} debe tener una sola zona activa en dev`);

    await page.goto(`/consola/envios/${e.e4.envio_id}`);
    await page.getByRole("button", { name: "Retener", exact: true }).click();
    const retener = page.getByRole("dialog", { name: "Retener envío" });
    await retener.getByLabel("Motivo", { exact: true }).click();
    await page.getByRole("option", { name: "Retenido por solicitud de la cuenta", exact: true }).click();
    await retener.getByLabel("Observación", { exact: true }).fill("La cuenta pidió retenerlo (simulacro 2.5)");
    await retener.getByRole("button", { name: "Retener", exact: true }).click();
    const retenido = page.getByRole("dialog", { name: "Retenido" });
    await expect(retenido.getByText("Se retuvieron 1 de 1 bultos del envío.")).toBeVisible();
    await retenido.getByRole("button", { name: "Listo" }).click();

    const fila = await filaRetenido(page, e.cuenta_id, e.rotulo);
    await expect(fila).toHaveCount(1);
    await fila.getByRole("button", { name: `Desbloquear ${e.rotulo}` }).click();
    const liberar = page.getByRole("dialog", { name: "Liberar bulto" });
    // D-17: el envío no tiene zona, así que el diálogo pide la zona con la propuesta preseleccionada.
    const selector = liberar.getByLabel("Zona", { exact: true });
    await expect(selector).toBeVisible();
    await expect(selector).toHaveText(propuesta.nombre);
    await liberar.getByLabel("Observación", { exact: true }).fill("Revisado con la cuenta: se puede despachar (simulacro 2.5)");
    await liberar.getByRole("button", { name: "Liberar", exact: true }).click();
    const liberado = page.getByRole("dialog", { name: "Liberado" });
    await expect(liberado.getByText(`Se liberó 1 bulto. Zona del envío: ${propuesta.nombre}.`)).toBeVisible();
    await liberado.getByRole("button", { name: "Listo" }).click();

    anotar(carpeta, { ...e, zona_e4: propuesta.id }, "retener: OK retenido=1 liberado=1 zona_preseleccionada=si");
  });
});

test.describe("contar: conteo por la cuenta con un no encontrado y un fuera de inventario", () => {
  test.skip(PASO !== "contar", "otro paso");

  test("no encontrado retenido como no ubicado y PDF del conteo en la salida", async ({ page }) => {
    test.setTimeout(6 * 60_000);
    const carpeta = salida();
    const e = leerEstado(carpeta);
    exigir(e.etiqueta_e2 && e.zona_e4, "faltan los pasos clasificar y retener");
    await page.goto("/consola");
    const noLeido = e.e1.bultos[0]!;
    const e1 = await envio(page, e.e1.envio_id);
    exigir(
      e1.bultos.find((b) => b.id === noLeido.id)?.estado === "DISPONIBLE_ASIGNACION",
      "el bulto 1 de E1 debe estar DISPONIBLE_ASIGNACION (¿corrió clasificar?)",
    );

    // Restos de corridas anteriores: la apertura con el mismo filtro respondería 409 CONTEO_YA_ABIERTO.
    const anulados = await anularConteosAbiertos(page, e.cuenta_id);

    await page.goto("/consola/bodega/conteos");
    await expect(page.getByRole("heading", { name: "Inventario", exact: true })).toBeVisible();
    await page.getByRole("button", { name: "Abrir conteo", exact: true }).click();
    const abrir = page.getByRole("dialog", { name: "Abrir conteo" });
    await abrir.getByRole("radio", { name: /Una cuenta/ }).click();
    await abrir.getByLabel("Cuenta", { exact: true }).click();
    await page.getByRole("option", { name: NOMBRE_CUENTA, exact: true }).click();
    await abrir.getByRole("button", { name: "Abrir conteo", exact: true }).click();
    await expect(page).toHaveURL(/\/consola\/bodega\/conteos\/[0-9a-f-]{36}/);
    const conteoId = new URL(page.url()).pathname.split("/").pop()!;
    await expect(page.getByRole("heading", { name: /Conteo de inventario N\.º \d+/ })).toBeVisible();

    // Todo lo de la corrida menos el bulto 1 de E1, sin el rótulo compartido: bulto 2 de E1 (código propio), E2 (su
    // etiqueta LUCG), E4 (el código de su etiqueta LUCG: la guía de un envío con código propio da LEER_CODIGO_BULTO,
    // HI-01) y el faltante E3 del acta (fuera de inventario).
    const lecturas = [e.e1.bultos[1]!.codigo, e.etiqueta_e2, `${e.e4.guia_lucg}-01`, e.e3.bultos[0]!.codigo];
    const ruta = new RegExp(`/api/v1/inventario/conteos/${conteoId}/lecturas$`);
    for (const [i, codigo] of lecturas.entries()) {
      const r = (await (await leerConLector(page, codigo, ruta)).json()) as { resultado: string };
      expect(r.resultado, `conteo: lectura ${i + 1}`).toBe("LEIDO");
      await expect(page.getByTestId("leidos")).toHaveText(String(i + 1));
    }

    await page.getByRole("button", { name: "Cerrar conteo", exact: true }).click();
    await page.getByRole("alertdialog").or(page.getByRole("dialog")).getByRole("button", { name: "Cerrar conteo" }).click();
    await expect(page.getByRole("button", { name: "Descargar PDF" })).toBeVisible({ timeout: 30_000 });

    // PDF del conteo: URL firmada → bytes a la salida.
    const respuestaPdf = page.waitForResponse((r) => r.url().endsWith(`/api/v1/inventario/conteos/${conteoId}/pdf`));
    const pestana = page.context().waitForEvent("page").catch(() => null);
    await page.getByRole("button", { name: "Descargar PDF" }).click();
    const r = await respuestaPdf;
    expect(r.status(), "URL del PDF del conteo").toBe(200);
    await (await pestana)?.close();
    const pdf = await page.request.get(((await r.json()) as { url: string }).url);
    expect(pdf.status(), "PDF del conteo").toBe(200);
    escribirPrivado(carpeta, "conteo.pdf", await pdf.body());

    // El bulto 1 de E1 en «No encontrados»: se retiene como no ubicado (D-10).
    await page.getByRole("tab", { name: /^No encontrados \(\d+\)$/ }).click();
    await page.getByRole("button", { name: `Retener como no ubicado ${noLeido.codigo}`, exact: true }).click();
    const retener = page.getByRole("dialog", { name: "Retener bulto no ubicado" });
    await expect(retener.getByLabel("Motivo", { exact: true })).toHaveValue("No ubicado en conteo");
    await retener.getByRole("button", { name: "Retener", exact: true }).click();
    const retenido = page.getByRole("dialog", { name: "Retenido" });
    await expect(retenido.getByText("El bulto quedó retenido como no ubicado en conteo.")).toBeVisible();
    await retenido.getByRole("button", { name: "Listo" }).click();

    const conteo = await leer<Conteo>(page, `/api/v1/inventario/conteos/${conteoId}`);
    anotar(
      carpeta,
      { ...e, conteo_id: conteoId, conteo_numero: conteo.numero },
      `contar: OK conteo=${conteo.numero} anulados_previos=${anulados} leidos=${lecturas.length} no_ubicado_retenido=1 pdf=1`,
    );
  });
});

test.describe("verificar: reporte congelado, retenidos y desbloqueo con zona", () => {
  test.skip(PASO !== "verificar", "otro paso");

  test("grupos, huella, PDF, NO_UBICADO y payload.zona_id del DESBLOQUEADO", async ({ page }) => {
    const carpeta = salida();
    const e = leerEstado(carpeta);
    exigir(e.conteo_id && e.zona_e4, "faltan los pasos retener y contar");
    await page.goto("/consola");

    // Reporte congelado del conteo.
    const conteo = await leer<Conteo>(page, `/api/v1/inventario/conteos/${e.conteo_id}`);
    expect(conteo.estado, "conteo").toBe("CERRADO");
    exigir(conteo.contenido && conteo.huella, "el conteo cerrado no trae contenido ni huella");
    const de = (grupo: string) => conteo.contenido!.renglones.filter((x) => x.grupo === grupo);
    expect(de("NO_ENCONTRADO").map((x) => x.bulto_id), "no encontrado").toContain(e.e1.bultos[0]!.id);
    const fuera = de("FUERA_DE_INVENTARIO");
    expect(fuera.length, "fuera de inventario").toBeGreaterThanOrEqual(1);
    expect(fuera.find((x) => x.bulto_id === e.e3.bultos[0]!.id)?.estado, "el faltante del acta sigue GUIA_CREADA").toBe(
      "GUIA_CREADA",
    );
    expect(huellaDe(conteo.contenido), "huella del contenido").toBe(conteo.huella);
    const pdf = fs.readFileSync(path.join(carpeta, "conteo.pdf"));
    expect(pdf.subarray(0, 4).toString("latin1"), "PDF del conteo").toBe("%PDF");

    // El no encontrado está en Retenidos como no ubicado.
    const retenidos = await leer<{ renglones: Retenido[] }>(
      page,
      `/api/v1/bodega/retenidos?cuenta_id=${e.cuenta_id}&motivo=NO_UBICADO&limite=500`,
    );
    expect(retenidos.renglones.find((x) => x.bulto_id === e.e1.bultos[0]!.id)?.motivo, "no ubicado en Retenidos").toBe(
      "NO_UBICADO",
    );

    // E4: zona del envío, bulto disponible y DESBLOQUEADO con la zona elegida.
    const e4 = await envio(page, e.e4.envio_id);
    const zona_id = e4.zona?.id ?? null;
    expect(zona_id, "zona_id de E4").toBe(e.zona_e4);
    expect(e4.bultos.map((b) => b.estado), "bulto de E4").toEqual(["DISPONIBLE_ASIGNACION"]);
    const desbloqueos = e4.eventos.filter((x) => x.tipo === "DESBLOQUEADO");
    expect(desbloqueos, "un DESBLOQUEADO").toHaveLength(1);
    expect(desbloqueos[0]!.payload.zona_id, "payload.zona_id del DESBLOQUEADO").toBe(e.zona_e4);

    const totales = Object.entries(conteo.contenido.totales)
      .map(([g, n]) => `${g}=${n}`)
      .join(" ");
    const lineas = [
      "# Compuerta 2.5 (D-19): resumen sin datos personales",
      "",
      `- Cuenta: ${NOMBRE_CUENTA} (${e.cuenta_id}); corrida ${e.sufijo}`,
      `- Acta N.º ${e.acta_numero} (${e.acta_id}): FALTANTE=1`,
      `- Conteo N.º ${conteo.numero} (${conteo.id}): CERRADO, ${totales}`,
      `- Huella del conteo: ${conteo.huella} (coincide con el contenido)`,
      `- PDF del conteo: %PDF, ${pdf.length} bytes`,
      `- No encontrado retenido: bulto ${e.e1.bultos[0]!.id} con NO_UBICADO`,
      `- Fuera de inventario: bulto ${e.e3.bultos[0]!.id} en GUIA_CREADA`,
      `- E4 (${e.e4.envio_id}): zona ${e.zona_e4}, bulto DISPONIBLE_ASIGNACION, DESBLOQUEADO con payload.zona_id igual`,
      "",
      "## Pasos",
      "",
      ...e.pasos.map((p) => `- ${p}`),
      `- ${new Date().toISOString()} verificar: OK`,
      "",
    ];
    escribirPrivado(carpeta, ARCHIVO_RESUMEN, lineas.join("\n"));
  });
});
