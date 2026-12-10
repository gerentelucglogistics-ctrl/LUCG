import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect as expectBase } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test } from "./consola";
import { fueraDelRepo } from "./fuera-del-repo";
import { escribir, hoyBogota } from "./recepcion-datos";

// Compuerta del hito H2 (fase 2.3, D-15) contra la consola de dev con la sesión del coordinador del simulacro. NO forma
// parte de e2e:dev ni de CI (proyecto `compuerta-dev-2-3`): se corre a mano con `scripts/compuerta-2-3.sh`.
//
//   COMPUERTA_PASO=preparar   crea (o reutiliza) por API la cuenta DIRECTO «Simulacro H2» con contrato vigente y los
//                             correos de notificación = SIMULACRO_CORREO; sube por la consola una relación .csv sintética
//                             (5 envíos, 8 bultos: 5 con código propio y 3 con código sintético de la referencia) y deja
//                             en SIMULACRO_SALIDA (fuera del repo) los rótulos a imprimir (todos menos uno, el faltante,
//                             más uno que no está en la relación, el sobrante), la lista privada de códigos y los ids.
//   COMPUERTA_PASO=verificar  después del simulacro físico: abre el acta de esa relación en la consola y comprueba
//                             faltante, sobrante y dañado ≥ 1, renglones por tipo, huella y notificación ENVIADA.
//
// Datos personales (T-2.3-79, T-2.3-81): la dirección del simulacro solo se lee de SIMULACRO_CORREO con `privada()`, que
// nunca imprime el valor; el proyecto corre sin capturas, trazas ni video y con la salida fuera del repo. Destinatarios,
// teléfonos y direcciones de la relación son sintéticos. Títulos y mensajes llevan solo conteos, códigos y estados.

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["preparar", "verificar"];
const API = process.env.BASE_URL_API ?? "";
const NOMBRE_CUENTA = "Simulacro H2";
const ARCHIVO_IDS = "simulacro.json";

// ---------------------------------------------------------------------------------------------------------------
// Entradas
// ---------------------------------------------------------------------------------------------------------------

function exigir(condicion: boolean, mensaje: string): void {
  if (!condicion) throw new Error(mensaje);
}

/** Valor de una variable privada. El mensaje de error solo nombra la variable; el valor nunca sale. */
function privada(nombre: string): string {
  const valor = process.env[nombre]?.trim();
  if (!valor) throw new Error(`falta ${nombre}`);
  return valor;
}

/** Carpeta de salida privada: existe y está fuera del repo (los rótulos y la lista de códigos nunca se versionan). */
function salida(): string {
  const carpeta = privada("SIMULACRO_SALIDA");
  exigir(fueraDelRepo(carpeta), "SIMULACRO_SALIDA debe estar fuera del repo");
  fs.mkdirSync(carpeta, { recursive: true, mode: 0o700 });
  return carpeta;
}

const escribirPrivado = (carpeta: string, nombre: string, contenido: string) =>
  fs.writeFileSync(path.join(carpeta, nombre), contenido, { mode: 0o600 });

// ---------------------------------------------------------------------------------------------------------------
// Datos sintéticos del simulacro
// ---------------------------------------------------------------------------------------------------------------

type Envio = { referencia: string; bultos: number; propios: string[]; municipio: string };

type Simulacro = {
  prefijo: string;
  envios: Envio[];
  /** Los 8 bultos esperados con su referencia, en el orden de la relación. */
  bultos: { codigo: string; referencia: string; propio: boolean }[];
  /** Bulto de la relación sin rótulo impreso: llega al acta como FALTANTE. */
  omitido: string;
  /** Rótulo impreso que no está en la relación: se registra como SOBRANTE. */
  extra: string;
  /** Bulto sugerido para marcar dañado con foto. */
  danado: string;
};

/** Mismo cálculo que `plantilla.codigos_de_bultos` (D-05): sin códigos, la referencia o `{referencia}#{i}`. */
const sinteticos = (referencia: string, n: number) =>
  n === 1 ? [referencia] : Array.from({ length: n }, (_, i) => `${referencia}#${i + 1}`);

function nuevoSimulacro(): Simulacro {
  const prefijo = `SIMH2-${Date.now().toString(36).slice(-4).toUpperCase()}`;
  const envios: Envio[] = [
    { referencia: `${prefijo}-R1`, bultos: 1, propios: [`${prefijo}-B11`], municipio: "Apartadó" },
    { referencia: `${prefijo}-R2`, bultos: 2, propios: [`${prefijo}-B21`, `${prefijo}-B22`], municipio: "Turbo" },
    { referencia: `${prefijo}-R3`, bultos: 1, propios: [], municipio: "Apartadó" },
    { referencia: `${prefijo}-R4`, bultos: 2, propios: [], municipio: "Turbo" },
    { referencia: `${prefijo}-R5`, bultos: 2, propios: [`${prefijo}-B51`, `${prefijo}-B52`], municipio: "Apartadó" },
  ];
  const bultos = envios.flatMap((e) =>
    (e.propios.length ? e.propios : sinteticos(e.referencia, e.bultos)).map((codigo) => ({
      codigo,
      referencia: e.referencia,
      propio: e.propios.length > 0,
    })),
  );
  return { prefijo, envios, bultos, omitido: `${prefijo}-B52`, extra: `${prefijo}-X01`, danado: `${prefijo}-B22` };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`), con destinatarios, teléfonos y direcciones de prueba. */
function csvSimulacro(s: Simulacro): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...s.envios.map((e, i) => {
      const n = i + 1;
      const codigos = e.propios.length > 1 ? `"${e.propios.join(";")}"` : (e.propios[0] ?? "");
      return `${e.referencia};${e.bultos};${codigos};Destinatario Simulacro ${n};300000000${n};Calle ${n} # ${n}-${n};${e.municipio};50000;0;Simulacro H2`;
    }),
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

// ---------------------------------------------------------------------------------------------------------------
// API con la sesión de la página (el token nunca se imprime)
// ---------------------------------------------------------------------------------------------------------------

type Cuenta = { id: string; nombre: string };
type Contrato = { estado: string };
type Relacion = { id: string; estado: string; envios_creados: number; filas_error: number; filas_repetidas: number };
type Pagina<T> = { total: number; items: T[] };
type Renglon = { tipo: string; codigo_bulto: string | null; foto_id: string | null };
type Acta = {
  id: string;
  numero: number;
  estado: string;
  huella_verificada: boolean;
  pdf_listo: boolean;
  totales: { esperados: number; recibidos: number; faltantes: number; sobrantes: number; danados: number };
  renglones: Renglon[];
  notificacion: { estado: string; enviada_en: string | null } | null;
};

const leer = <T>(page: Page, ruta: string) => apiConSesion<T>(page, "GET", ruta);

async function cuentaSimulacro(page: Page): Promise<Cuenta | undefined> {
  const cuentas = await leer<Cuenta[]>(page, "/api/v1/cuentas?tipo=DIRECTO");
  const iguales = cuentas.filter((c) => c.nombre === NOMBRE_CUENTA);
  exigir(iguales.length <= 1, `hay ${iguales.length} cuentas «${NOMBRE_CUENTA}» en dev`);
  return iguales[0];
}

/** Crea la cuenta del simulacro o la reutiliza; en ambos casos fija los correos de notificación. Devuelve su id. */
async function prepararCuenta(page: Page, correo: string): Promise<string> {
  let cuenta = await cuentaSimulacro(page);
  if (!cuenta) {
    cuenta = await escribir<Cuenta>(page, "POST", "/api/v1/cuentas", {
      tipo: "DIRECTO",
      nombre: NOMBRE_CUENTA,
      // Subcontratista con un operador sintético, como los demás e2e: el servicio propio exige la habilitación postal.
      contrato_inicial: {
        vigente_desde: hoyBogota(),
        modalidad_legal: "SUBCONTRATISTA",
        operador_responsable: { razon_social: "Simulacro H2 Operador", nit: "900000000-1" },
      },
    });
  }
  const contratos = await leer<Contrato[]>(page, `/api/v1/cuentas/${cuenta.id}/contratos`);
  exigir(contratos.some((c) => c.estado === "VIGENTE"), "la cuenta del simulacro no tiene contrato vigente");
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: [correo] });
  return cuenta.id;
}

const relacionesEn = (page: Page, cuenta: string, estado: string) =>
  leer<Pagina<Relacion>>(page, `/api/v1/relaciones?cuenta_id=${cuenta}&estado=${estado}`);

// ---------------------------------------------------------------------------------------------------------------
// Pantallas
// ---------------------------------------------------------------------------------------------------------------

const cifra = (page: Page, clave: string) => page.getByTestId(`cifra-${clave}`);

async function subirRelacion(page: Page, s: Simulacro): Promise<string> {
  await page.goto("/consola/relaciones");
  await expect(page.getByRole("heading", { name: "Relaciones de llegada" })).toBeVisible();
  await page.getByLabel("Cuenta de la relación", { exact: true }).click();
  await page.getByRole("option", { name: NOMBRE_CUENTA, exact: true }).click();
  await page.getByLabel("Fecha anunciada de llegada").fill(hoyBogota());
  const archivo = `${s.prefijo}.csv`;
  await page.locator('input[type="file"]').setInputFiles({ name: archivo, mimeType: "text/csv", buffer: csvSimulacro(s) });
  await expect(page.getByTestId("archivo-nombre")).toHaveText(archivo);
  await page.getByRole("button", { name: "Subir relación", exact: true }).click();
  await expect(page).toHaveURL(/\/consola\/relaciones\/[0-9a-f-]{36}/);
  return new URL(page.url()).pathname.split("/").pop()!;
}

/** Número de una fila de «Totales» del acta (`<dt>` → `<dd>`). */
async function totalEnPantalla(page: Page, termino: string): Promise<number> {
  const totales = page.locator("section").filter({ has: page.getByRole("heading", { name: "Totales" }) });
  const dd = totales.locator("dt", { hasText: new RegExp(`^${termino}$`) }).locator("xpath=following-sibling::dd[1]");
  await expect(dd).toHaveText(/^\d+$/);
  return Number(await dd.textContent());
}

// ---------------------------------------------------------------------------------------------------------------
// Pruebas
// ---------------------------------------------------------------------------------------------------------------

test.describe.configure({ mode: "serial" });

test.beforeEach(() => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  exigir(PASOS.includes(PASO ?? ""), "COMPUERTA_PASO debe ser preparar o verificar");
  exigir(API !== "", "falta BASE_URL_API");
  exigir(Boolean(process.env.E2E_SUPABASE_URL), "falta E2E_SUPABASE_URL");
});

test.describe("preparar: cuenta, relación subida por la consola, rótulos y lista privada de códigos", () => {
  test.skip(PASO !== "preparar", "otro paso");

  test("relación «Simulacro H2» ABIERTA con 5 envíos y 8 bultos", async ({ page, baseURL }) => {
    const correo = privada("SIMULACRO_CORREO");
    const carpeta = salida();
    await page.goto("/consola");
    const cuentaId = await prepararCuenta(page, correo);

    // Una sola relación viva del simulacro: si quedó una de una corrida anterior, se revisa antes de repetir.
    for (const estado of ["IMPORTANDO", "ABIERTA", "EN_RECEPCION"]) {
      const vivas = await relacionesEn(page, cuentaId, estado);
      exigir(vivas.total === 0, `la cuenta del simulacro ya tiene ${vivas.total} relación(es) ${estado}`);
    }

    const s = nuevoSimulacro();
    const relacionId = await subirRelacion(page, s);
    await expect(page.getByText(/Estado:\s*Abierta/)).toBeVisible({ timeout: 90_000 });
    await expect(cifra(page, "esperados")).toHaveText(String(s.bultos.length));
    await expect(page.getByRole("link", { name: "Iniciar recepción" })).toBeVisible();
    const relacion = await leer<Relacion>(page, `/api/v1/relaciones/${relacionId}`);
    expect(relacion).toMatchObject({ estado: "ABIERTA", envios_creados: s.envios.length, filas_error: 0, filas_repetidas: 0 });

    // Rótulos a imprimir: todos los bultos menos el omitido, más el extra (una línea `codigo;referencia`).
    const rotulos = [...s.bultos.filter((b) => b.codigo !== s.omitido), { codigo: s.extra, referencia: "", propio: false }];
    escribirPrivado(carpeta, "rotulos.txt", rotulos.map((b) => `${b.codigo};${b.referencia}`).join("\n") + "\n");

    const url = `${baseURL}/consola/relaciones/${relacionId}`;
    const papel = (codigo: string) =>
      codigo === s.omitido ? "FALTANTE (sin rótulo: no se lee)" : codigo === s.danado ? "recibir y marcar dañado con foto" : "recibir";
    escribirPrivado(
      carpeta,
      "codigos-privado.md",
      [
        `# Simulacro H2: códigos (privado, no se versiona)`,
        ``,
        `- Cuenta: ${NOMBRE_CUENTA} (${cuentaId})`,
        `- Relación: ${relacionId}`,
        `- Consola: ${url}`,
        `- Esperados: ${s.bultos.length} bultos en ${s.envios.length} envíos; rótulos impresos: ${rotulos.length}`,
        ``,
        `| Código | Referencia | Código propio | Papel en el simulacro |`,
        `|---|---|---|---|`,
        ...s.bultos.map((b) => `| ${b.codigo} | ${b.referencia} | ${b.propio ? "sí" : "no (sintético)"} | ${papel(b.codigo)} |`),
        `| ${s.extra} | (no está en la relación) | — | SOBRANTE: leer y registrar como sobrante |`,
        ``,
      ].join("\n"),
    );
    escribirPrivado(
      carpeta,
      ARCHIVO_IDS,
      JSON.stringify({ cuenta_id: cuentaId, relacion_id: relacionId, url, prefijo: s.prefijo, omitido: s.omitido, extra: s.extra, danado: s.danado }, null, 2) + "\n",
    );
  });
});

test.describe("verificar: acta del simulacro con faltante, sobrante y dañado", () => {
  test.skip(PASO !== "verificar", "otro paso");

  test("acta emitida con renglones por tipo, huella y correo enviado", async ({ page }) => {
    const ids = JSON.parse(fs.readFileSync(path.join(salida(), ARCHIVO_IDS), "utf8")) as {
      relacion_id: string;
      omitido: string;
      extra: string;
    };
    await page.goto("/consola");
    const actas = await leer<Pagina<{ id: string }>>(page, `/api/v1/actas?relacion_id=${ids.relacion_id}`);
    exigir(actas.total >= 1, "la relación del simulacro no tiene acta (¿se cerró la recepción?)");
    const actaId = actas.items.at(-1)!.id; // la primera acta de la relación (la lista viene de la más reciente)

    await page.goto(`/consola/actas/${actaId}`);
    await expect(page.getByRole("heading", { name: /Acta de recepción N\.º \d+/ })).toBeVisible();
    expect(await totalEnPantalla(page, "Faltantes"), "faltantes en la consola").toBeGreaterThanOrEqual(1);
    expect(await totalEnPantalla(page, "Sobrantes"), "sobrantes en la consola").toBeGreaterThanOrEqual(1);
    expect(await totalEnPantalla(page, "Dañados"), "dañados en la consola").toBeGreaterThanOrEqual(1);

    const acta = await leer<Acta>(page, `/api/v1/actas/${actaId}`);
    const de = (tipo: string) => acta.renglones.filter((r) => r.tipo === tipo);
    expect(acta.huella_verificada).toBe(true);
    expect(acta.pdf_listo, "PDF del acta").toBe(true);
    expect(acta.notificacion?.estado, "notificación del acta").toBe("ENVIADA");
    expect(de("FALTANTE").map((r) => r.codigo_bulto), "el bulto sin rótulo es faltante").toContain(ids.omitido);
    expect(de("SOBRANTE").map((r) => r.codigo_bulto), "el rótulo extra es sobrante").toContain(ids.extra);
    expect(de("DANADO").length, "dañados").toBeGreaterThanOrEqual(1);
    expect(de("DANADO").some((r) => r.foto_id !== null), "algún dañado con foto").toBe(true);
    expect(acta.totales).toMatchObject({
      faltantes: de("FALTANTE").length,
      sobrantes: de("SOBRANTE").length,
      danados: de("DANADO").length,
    });
  });
});
