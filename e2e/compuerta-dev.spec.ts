import fs from "node:fs";
import path from "node:path";
import type { Locator, Page } from "@playwright/test";
import { expect as expectBase, test as base } from "./bypass";
import { ARCHIVO_SESION, claveSesion } from "./sesion";

// Compuerta H1 de la fase 1.5 (D-12) hecha como el coordinador y solo por la consola: carga de los archivos reales de
// IMILE, equivalencias de DA según un CSV privado, revisión de liquidación y, aparte, el cierre irreversible de los
// meses. NO forma parte de e2e:dev ni de CI (Pitfalls 6 y 7): se corre a mano, una vez por fase.
//
//   COMPUERTA_FASE=borrador   sube, confirma equivalencias, espera cargos y guarda los JSON en IMILE_SALIDA_PRIVADA.
//   COMPUERTA_FASE=cerrar     marca no liquidables los pendientes de «E2E IMILE» y cierra los meses de
//                             COMPUERTA_PERIODOS en orden, solo con CONFIRMAR_CIERRE=si.
//
// Datos personales (T-01.5-50, T-01.5-62): el proyecto corre con capturas, trazas y video apagados y con la salida de
// Playwright fuera del repo; nunca se imprimen nombres, DA ni rutas. Los títulos, los pasos y los mensajes de error solo
// llevan conteos. Las filas se ubican por id (data-testid="equivalencia-<id>") y los repartidores por posición verificada.

const expect = expectBase.configure({ timeout: 30_000 });

const RAIZ_REPO = path.resolve(__dirname, "..");
const FASE = process.env.COMPUERTA_FASE;
const CONFIRMADO = process.env.CONFIRMAR_CIERRE === "si";
const API = process.env.BASE_URL_API ?? "";
const CUENTA_REAL = process.env.CUENTA_IMILE_REAL ?? "";
const CUENTA_E2E = process.env.E2E_CUENTA_IMILE ?? "";
const MOTIVO_E2E = "cuenta de pruebas e2e";
const CABECERA_CSV = ["nombre", "tipo_documento", "numero_documento", "da", "no_liquidable_motivo"];
const TEXTO_TIPO: Record<string, string> = {
  CC: "Cédula de ciudadanía",
  CE: "Cédula de extranjería",
  PPT: "Permiso por protección temporal",
  PEP: "Permiso especial de permanencia",
  PA: "Pasaporte",
  NIT: "NIT",
};
const PREFIJO_FILA = "equivalencia-";

// La sesión la escribe el proyecto setup; se comprueba al correr la prueba, no al cargar el archivo.
const hay = () => fs.existsSync(ARCHIVO_SESION);
const test = base.extend({
  storageState: async ({}, use) => {
    await use(hay() ? ARCHIVO_SESION : undefined);
  },
});

// ---------------------------------------------------------------------------------------------------------------
// Entradas privadas
// ---------------------------------------------------------------------------------------------------------------

/** Resuelve enlaces simbólicos del tramo existente (en macOS /var es /private/var) sin exigir que la ruta exista. */
function rutaReal(ruta: string): string {
  let actual = path.resolve(ruta);
  const resto: string[] = [];
  while (!fs.existsSync(actual) && path.dirname(actual) !== actual) {
    resto.unshift(path.basename(actual));
    actual = path.dirname(actual);
  }
  return path.join(fs.realpathSync(actual), ...resto);
}

/** True si la ruta (existente o no) queda fuera del repositorio. */
export function fueraDelRepo(ruta: string): boolean {
  const relativa = path.relative(rutaReal(RAIZ_REPO), rutaReal(ruta));
  return relativa === ".." || relativa.startsWith(".." + path.sep) || path.isAbsolute(relativa);
}

/** Valida una entrada privada sin mostrar su ruta. */
function privada(nombre: string): string {
  const valor = process.env[nombre];
  if (!valor) throw new Error(`falta ${nombre}`);
  if (!fueraDelRepo(valor)) throw new Error(`${nombre} está dentro del repo: usa una carpeta privada fuera de él`);
  return path.resolve(valor);
}

const PERIODO = /^\d{4}-(0[1-9]|1[0-2])$/;

function periodos(): string[] {
  const lista = (process.env.COMPUERTA_PERIODOS ?? "")
    .split(",")
    .map((p) => p.trim())
    .filter((p) => p !== "");
  if (lista.length === 0) throw new Error("falta COMPUERTA_PERIODOS (lista AAAA-MM en orden, separada por comas)");
  if (lista.some((p) => !PERIODO.test(p))) throw new Error("COMPUERTA_PERIODOS: cada periodo debe ser AAAA-MM");
  return lista;
}

function exigir(condicion: boolean, mensaje: string): void {
  if (!condicion) throw new Error(mensaje);
}

/** Comprobaciones comunes a las dos fases; solo mensajes sin datos. */
function entradasComunes(): { salida: string } {
  exigir(FASE === "borrador" || FASE === "cerrar", "COMPUERTA_FASE debe ser borrador o cerrar");
  exigir(API !== "", "falta BASE_URL_API");
  exigir(CUENTA_REAL !== "", "falta CUENTA_IMILE_REAL");
  exigir(Boolean(process.env.E2E_SUPABASE_URL), "falta E2E_SUPABASE_URL");
  periodos();
  return { salida: privada("IMILE_SALIDA_PRIVADA") };
}

/** Regla 5 de la skill imile-conector: sin acentos, espacios simples, minúsculas. */
export function normalizarDa(texto: string): string {
  return texto
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/** CSV mínimo (comillas dobles, BOM, CRLF); sin dependencias nuevas. */
export function parsearCsv(texto: string): string[][] {
  const filas: string[][] = [];
  let fila: string[] = [];
  let campo = "";
  let entre = false;
  const limpio = texto.replace(/^﻿/, "");
  for (let i = 0; i < limpio.length; i++) {
    const c = limpio[i]!;
    if (entre) {
      if (c === '"' && limpio[i + 1] === '"') {
        campo += '"';
        i++;
      } else if (c === '"') entre = false;
      else campo += c;
    } else if (c === '"') entre = true;
    else if (c === ",") {
      fila.push(campo);
      campo = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && limpio[i + 1] === "\n") i++;
      fila.push(campo);
      campo = "";
      if (fila.some((x) => x.trim() !== "")) filas.push(fila);
      fila = [];
    } else campo += c;
  }
  fila.push(campo);
  if (fila.some((x) => x.trim() !== "")) filas.push(fila);
  return filas;
}

type FilaCsv = { nombre: string; tipo: string; numero: string; motivo: string };

/** DA normalizado -> fila del CSV. Falla (solo con conteos) si el CSV no es usable. */
function leerCsv(ruta: string): Map<string, FilaCsv> {
  const filas = parsearCsv(fs.readFileSync(ruta, "utf8"));
  const cabecera = (filas[0] ?? []).map((c) => c.trim());
  exigir(CABECERA_CSV.every((c, i) => cabecera[i] === c), `el CSV privado debe tener la cabecera ${CABECERA_CSV.join(",")}`);
  const mapa = new Map<string, FilaCsv>();
  let incompletas = 0;
  for (const f of filas.slice(1)) {
    const [nombre = "", tipo = "", numero = "", da = "", motivo = ""] = f.map((x) => x.trim());
    const clave = normalizarDa(da);
    if (clave === "") continue;
    if (motivo === "" && (nombre === "" || tipo === "" || numero === "" || !(tipo in TEXTO_TIPO))) incompletas++;
    mapa.set(clave, { nombre, tipo, numero, motivo });
  }
  exigir(mapa.size > 0, "el CSV privado no trae ningún DA");
  exigir(incompletas === 0, `filas del CSV privado sin motivo ni repartidor completo: ${incompletas}`);
  return mapa;
}

function archivosXlsx(dir: string): string[] {
  exigir(fs.existsSync(dir) && fs.statSync(dir).isDirectory(), "IMILE_ARCHIVOS_PRIVADOS no es una carpeta");
  const nombres = fs
    .readdirSync(dir)
    .filter((n) => n.toLowerCase().endsWith(".xlsx") && !n.startsWith("~$"))
    // Las llegadas primero: así el plazo de cada guía existe antes de su entrega.
    .sort((a, b) => Number(/lleg/i.test(b)) - Number(/lleg/i.test(a)) || a.localeCompare(b));
  exigir(nombres.length > 0, "IMILE_ARCHIVOS_PRIVADOS no trae archivos .xlsx");
  return nombres.map((n) => path.join(dir, n));
}

function guardar(salida: string, nombre: string, datos: unknown): void {
  fs.mkdirSync(salida, { recursive: true, mode: 0o700 });
  fs.writeFileSync(path.join(salida, nombre), JSON.stringify(datos, null, 2), { mode: 0o600 });
}

// ---------------------------------------------------------------------------------------------------------------
// API con la sesión de la página (el token nunca se imprime)
// ---------------------------------------------------------------------------------------------------------------

async function token(page: Page): Promise<string> {
  const clave = claveSesion(process.env.E2E_SUPABASE_URL!);
  const crudo = await page.evaluate((k) => localStorage.getItem(k), clave);
  exigir(crudo !== null, "la página no tiene sesión");
  return (JSON.parse(crudo!) as { access_token: string }).access_token;
}

async function leer<T>(page: Page, ruta: string): Promise<T> {
  const r = await page.request.get(`${API}${ruta}`, { headers: { Authorization: `Bearer ${await token(page)}` } });
  exigir(r.ok(), `GET ${ruta.split("?")[0]!.replace(/[0-9a-f-]{36}/g, ":id")}: HTTP ${r.status()}`);
  return (await r.json()) as T;
}

type Equivalencia = { id: string; da: string; estado: string };
type Repartidor = {
  id: string;
  nombre: string;
  tipo_documento: string | null;
  numero_documento: string | null;
  activo: boolean;
};

async function pendientesDe(page: Page, cuenta: string): Promise<Equivalencia[]> {
  const items: Equivalencia[] = [];
  for (let posicion = 0; ; ) {
    const p = await leer<{ total: number; items: Equivalencia[] }>(
      page,
      `/api/v1/equivalencias?cuenta_id=${cuenta}&estado=PENDIENTE&posicion=${posicion}&limite=100`,
    );
    items.push(...p.items);
    posicion += p.items.length;
    if (p.items.length === 0 || posicion >= p.total) return items;
  }
}

const repartidoresDe = (page: Page) => leer<Repartidor[]>(page, "/api/v1/repartidores");

async function conSesion(page: Page): Promise<void> {
  await page.goto(`/consola/imile?cuenta=${CUENTA_REAL}`);
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
}

// ---------------------------------------------------------------------------------------------------------------
// Pantallas
// ---------------------------------------------------------------------------------------------------------------

/** Sube un archivo por la pantalla de carga; devuelve el id de la importación y su reporte (solo conteos). */
async function subir(page: Page, archivo: string, cuenta: string) {
  await page.goto(`/consola/imile/carga?cuenta=${cuenta}`);
  await page.locator('input[type="file"]').setInputFiles(archivo);
  await expect(page.getByTestId("archivo-nombre")).toBeVisible();
  await page.getByRole("button", { name: "Cargar", exact: true }).click();
  await expect(page).toHaveURL(/importacion=/);
  const id = new URL(page.url()).searchParams.get("importacion")!;
  type Reporte = {
    estado: string;
    filas_total: number;
    conteos: { creadas: number; aplicadas: number; repetidas: number; errores: number; conflictos: number };
  };
  let reporte!: Reporte;
  await expect
    .poll(
      async () => {
        reporte = await leer<Reporte>(page, `/api/v1/importaciones/${id}?desde_fila=2&limite=1`);
        return reporte.estado;
      },
      { timeout: 300_000, intervals: [1000, 2000, 5000] },
    )
    .not.toMatch(/^(PENDIENTE|PROCESANDO)$/);
  exigir(reporte.estado !== "FALLIDA", "una importación terminó FALLIDA");
  return { id, estado: reporte.estado, filas: reporte.filas_total, ...reporte.conteos };
}

/** Quita lo que cambia en cada lectura del resumen del tablero. */
const sinReloj = ({ calculado_en: _ignorado, ...resto }: Record<string, unknown>) => resto;

async function crearRepartidor(page: Page, fila: FilaCsv): Promise<void> {
  await page.goto(`/consola/repartidores?cuenta=${CUENTA_REAL}`);
  await page.getByRole("button", { name: "Nuevo repartidor", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("Nombre", { exact: true }).fill(fila.nombre);
  await dialogo.getByRole("combobox", { name: "Tipo de documento" }).click();
  await page.getByRole("option", { name: TEXTO_TIPO[fila.tipo]!, exact: true }).click();
  await dialogo.getByLabel("Número de documento", { exact: true }).fill(fila.numero);
  await dialogo.getByRole("button", { name: "Guardar", exact: true }).click();
  await expect(page.getByText("Repartidor creado.")).toBeVisible();
}

/**
 * Recorre los pendientes de la cuenta por la pantalla de Equivalencias: siempre atiende la primera fila visible (las
 * demás suben solas al resolverla) y la ubica por id. `accion` resuelve la fila; el recorrido espera a que desaparezca.
 */
async function recorrerPendientes(
  page: Page,
  cuenta: string,
  esperados: Map<string, string>,
  accion: (fila: Locator, da: string) => Promise<void>,
): Promise<void> {
  await page.goto(`/consola/imile/equivalencias?cuenta=${cuenta}`);
  const filas = page.locator(`[data-testid^="${PREFIJO_FILA}"]:visible`);
  for (let hechos = 0; hechos < esperados.size; hechos++) {
    await expect(filas.first()).toBeVisible();
    const testid = (await filas.first().getAttribute("data-testid"))!;
    const da = esperados.get(testid.slice(PREFIJO_FILA.length));
    exigir(da !== undefined, "apareció un pendiente que no estaba en la lista leída");
    await accion(filas.first(), da!);
    await expect(page.locator(`[data-testid="${testid}"]:visible`)).toHaveCount(0, { timeout: 60_000 });
  }
}

async function marcarNoLiquidable(page: Page, fila: Locator, motivo: string): Promise<void> {
  await fila.getByRole("button", { name: "No liquidable", exact: true }).click();
  const dialogo = page.getByRole("alertdialog");
  await dialogo.getByLabel("Motivo").fill(motivo);
  await dialogo.getByRole("button", { name: "Marcar como no liquidable", exact: true }).click();
}

async function confirmarConRepartidor(page: Page, fila: Locator, activos: Repartidor[], id: string): Promise<void> {
  const posicion = activos.findIndex((r) => r.id === id);
  exigir(posicion >= 0, "el repartidor del CSV no está activo");
  await fila.getByRole("button", { name: "Confirmar con otro repartidor", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByRole("combobox", { name: "Repartidor" }).click();
  const opciones = page.getByRole("option");
  // La lista del selector sigue el orden de la API: se comprueba antes de elegir, sin mostrar nombres.
  await expect(opciones).toHaveCount(activos.length);
  exigir((await opciones.nth(posicion).innerText()).trim() === activos[posicion]!.nombre.trim(), "el orden de los repartidores cambió");
  await opciones.nth(posicion).click();
  await dialogo.getByRole("button", { name: "Confirmar equivalencia", exact: true }).click();
}

// ---------------------------------------------------------------------------------------------------------------
// Pruebas
// ---------------------------------------------------------------------------------------------------------------

const cifras: Record<string, number | string> = {};

test.describe.configure({ mode: "serial" });

test.beforeEach(() => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
});

test("entradas válidas y fuera del repo", () => {
  entradasComunes();
  if (FASE === "borrador") {
    const archivos = archivosXlsx(privada("IMILE_ARCHIVOS_PRIVADOS"));
    const csv = leerCsv(privada("IMILE_EQUIVALENCIAS_PRIVADAS"));
    cifras.archivos = archivos.length;
    cifras.das_en_csv = csv.size;
  } else {
    exigir(CUENTA_E2E !== "", "falta E2E_CUENTA_IMILE (cuenta «E2E IMILE» del ambiente)");
  }
});

test("borrador: carga idempotente de los archivos", async ({ page }) => {
  test.skip(FASE !== "borrador", "fase cerrar");
  const archivos = archivosXlsx(privada("IMILE_ARCHIVOS_PRIVADOS"));
  await conSesion(page);
  const reportes = [];
  for (const archivo of archivos) {
    reportes.push(await subir(page, archivo, CUENTA_REAL));
  }
  cifras.importaciones = reportes.length;
  cifras.filas_con_error = reportes.reduce((n, r) => n + r.errores, 0);
  cifras.importaciones_con_errores = reportes.filter((r) => r.estado !== "COMPLETADA").length;

  // Segunda carga del primer archivo: misma clave de idempotencia (regla 4, R22), nada nuevo y el tablero igual.
  const antes = sinReloj(await leer(page, `/api/v1/seguimiento/resumen?cuenta_id=${CUENTA_REAL}`));
  const otra = await subir(page, archivos[0]!, CUENTA_REAL);
  const mismaImportacion = otra.id === reportes[0]!.id;
  const todasRepetidas = otra.creadas === 0 && otra.aplicadas === 0 && otra.repetidas > 0;
  expect(mismaImportacion || todasRepetidas).toBe(true);
  const despues = sinReloj(await leer(page, `/api/v1/seguimiento/resumen?cuenta_id=${CUENTA_REAL}`));
  expect(despues).toEqual(antes);
});

test("borrador: tablero de la cuenta", async ({ page }) => {
  test.skip(FASE !== "borrador", "fase cerrar");
  await page.goto(`/consola/imile?cuenta=${CUENTA_REAL}`);
  await expect(page.getByTestId("indicador-pendientes")).toBeVisible();
});

test("borrador: equivalencias de la cuenta real según el CSV privado", async ({ page }) => {
  test.skip(FASE !== "borrador", "fase cerrar");
  const csv = leerCsv(privada("IMILE_EQUIVALENCIAS_PRIVADAS"));
  await conSesion(page);

  const pendientes = await pendientesDe(page, CUENTA_REAL);
  // Falla antes de tocar nada si algún DA pendiente no está en el CSV: nunca se elige un repartidor por sugerencia.
  const sinFila = pendientes.filter((p) => !csv.has(normalizarDa(p.da))).length;
  exigir(sinFila === 0, `DA pendientes sin fila en el CSV privado: ${sinFila}`);

  // Los repartidores que el CSV pide y todavía no existen se crean por la pantalla, como lo haría el coordinador.
  const clave = (tipo: string | null, numero: string | null) => `${tipo ?? ""}|${(numero ?? "").trim()}`;
  const necesarios = new Map<string, FilaCsv>();
  for (const p of pendientes) {
    const f = csv.get(normalizarDa(p.da))!;
    if (f.motivo === "") necesarios.set(clave(f.tipo, f.numero), f);
  }
  let existentes = await repartidoresDe(page);
  const faltan = [...necesarios].filter(([k]) => !existentes.some((r) => clave(r.tipo_documento, r.numero_documento) === k));
  for (const [, fila] of faltan) await crearRepartidor(page, fila);
  cifras.repartidores_creados = faltan.length;
  existentes = await repartidoresDe(page);
  const inactivos = [...necesarios.keys()].filter((k) =>
    existentes.some((r) => clave(r.tipo_documento, r.numero_documento) === k && !r.activo),
  ).length;
  exigir(inactivos === 0, `repartidores del CSV que están inactivos: ${inactivos}`);
  const activos = existentes.filter((r) => r.activo);
  const idPorDocumento = new Map(activos.map((r) => [clave(r.tipo_documento, r.numero_documento), r.id]));

  let confirmadas = 0;
  let noLiquidables = 0;
  await recorrerPendientes(page, CUENTA_REAL, new Map(pendientes.map((p) => [p.id, p.da])), async (fila, da) => {
    const f = csv.get(normalizarDa(da))!;
    if (f.motivo !== "") {
      await marcarNoLiquidable(page, fila, f.motivo);
      noLiquidables++;
    } else {
      await confirmarConRepartidor(page, fila, activos, idPorDocumento.get(clave(f.tipo, f.numero))!);
      confirmadas++;
    }
  });
  cifras.equivalencias_confirmadas = confirmadas;
  cifras.no_liquidables_marcados = noLiquidables;

  await page.goto(`/consola/imile/equivalencias?cuenta=${CUENTA_REAL}`);
  await expect(page.getByRole("tab", { name: /^Pendientes \(0\)/ })).toBeVisible();
});

test("borrador: liquidación y reporte por periodo", async ({ page }) => {
  test.skip(FASE !== "borrador", "fase cerrar");
  const { salida } = entradasComunes();
  await conSesion(page);
  type Resumen = {
    por_repartidor: { entregas_por_generar: number }[];
    pendientes: { das: number; entregas: number };
    no_liquidables: { das: number; entregas: number };
  };
  for (const periodo of periodos()) {
    await page.goto(`/consola/liquidacion/${periodo}?cuenta=${CUENTA_REAL}`);
    await expect(page.getByRole("heading", { level: 1, name: /^Liquidación · / })).toBeVisible();
    // Confirmar equivalencias encola la generación de cargos: se espera a que no quede nada por generar antes de guardar.
    const ruta = `/api/v1/liquidacion/periodos/${periodo}/resumen?cuenta_id=${CUENTA_REAL}`;
    await expect
      .poll(async () => (await leer<Resumen>(page, ruta)).por_repartidor.reduce((n, r) => n + r.entregas_por_generar, 0), {
        timeout: 120_000,
        intervals: [1000, 2000, 5000],
      })
      .toBe(0);
    const liquidacion = await leer<Resumen>(page, ruta);
    const reporte = await leer<{ reporte: { entregas?: { total?: number } } }>(
      page,
      `/api/v1/cierres/imile/${periodo}?cuenta_id=${CUENTA_REAL}`,
    );
    guardar(salida, `liquidacion-${periodo}.json`, liquidacion);
    guardar(salida, `reporte-${periodo}.json`, reporte);
    cifras[`${periodo}.entregas`] = reporte.reporte.entregas?.total ?? 0;
    cifras[`${periodo}.repartidores`] = liquidacion.por_repartidor.length;
    cifras[`${periodo}.pendientes_das`] = liquidacion.pendientes.das;
    cifras[`${periodo}.no_liquidables_das`] = liquidacion.no_liquidables.das;
  }
  guardar(salida, "cifras.json", cifras);
});

test("cerrar: pendientes de «E2E IMILE» como no liquidables", async ({ page }) => {
  test.skip(FASE !== "cerrar", "fase borrador");
  if (!CONFIRMADO) console.log("compuerta: falta CONFIRMAR_CIERRE=si; no se marca ni se cierra nada");
  test.skip(!CONFIRMADO, "falta CONFIRMAR_CIERRE=si");
  exigir(CUENTA_E2E !== "" && CUENTA_E2E !== CUENTA_REAL, "E2E_CUENTA_IMILE debe ser la cuenta de pruebas, distinta de la real");
  await conSesion(page);
  const pendientes = await pendientesDe(page, CUENTA_E2E);
  let marcados = 0;
  await recorrerPendientes(page, CUENTA_E2E, new Map(pendientes.map((p) => [p.id, p.da])), async (fila) => {
    await marcarNoLiquidable(page, fila, MOTIVO_E2E);
    marcados++;
  });
  console.log(`compuerta: pendientes de la cuenta E2E marcados no liquidables: ${marcados}`);
});

test("cerrar: cierre de los periodos en orden", async ({ page }) => {
  test.skip(FASE !== "cerrar", "fase borrador");
  test.skip(!CONFIRMADO, "falta CONFIRMAR_CIERRE=si");
  const { salida } = entradasComunes();
  await conSesion(page);
  type Verificacion = { estado: string; puede_cerrar: boolean; items: { bloquea: boolean; cumplido: boolean }[] };
  for (const periodo of periodos()) {
    const ruta = `/api/v1/cierres/imile/${periodo}`;
    const inicial = await leer<Verificacion>(page, `${ruta}/verificacion`);
    if (inicial.estado !== "CERRADO") {
      await page.goto(`/consola/imile/cierre/${periodo}?cuenta=${CUENTA_REAL}`);
      await expect(page.getByRole("heading", { level: 1, name: /^Cierre de mes IMILE · / })).toBeVisible();
      const v = await leer<Verificacion>(page, `${ruta}/verificacion`);
      const bloqueos = v.items.filter((i) => i.bloquea && !i.cumplido).length;
      exigir(v.puede_cerrar, `el periodo no puede cerrarse: bloqueos pendientes ${bloqueos}`);
      const cerrar = page.getByRole("button", { name: "Cerrar mes", exact: true });
      await expect(cerrar).toBeEnabled();
      await cerrar.click();
      await page.getByRole("alertdialog").getByRole("button", { name: "Cerrar mes", exact: true }).click();
      await expect(page.getByText(/Estado: CERRADO/)).toBeVisible({ timeout: 60_000 });
    }
    const reporte = await leer<{ periodo: string; estado: string; huella: string | null }>(
      page,
      `${ruta}?cuenta_id=${CUENTA_REAL}`,
    );
    expect(reporte.estado).toBe("CERRADO");
    expect(reporte.huella).toBeTruthy();
    guardar(salida, `cierre-${periodo}.json`, { periodo, estado: reporte.estado, huella: reporte.huella });
  }
});
