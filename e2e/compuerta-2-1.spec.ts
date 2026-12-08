import { createHash } from "node:crypto";
import type { Page } from "@playwright/test";
import { expect as expectBase } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test } from "./consola";

// Compuerta de la fase 2.1 (D-22) hecha por la consola de dev con la sesión del superadministrador de e2e. NO forma parte
// de e2e:dev ni de CI (proyecto `compuerta-dev-2-1`): se corre a mano, una vez por fase, paso por paso.
//
//   COMPUERTA_PASO=cuentas    crea la cuenta DIRECTO «Compuerta 2.1 Directo <fecha>» y su primer contrato desde hoy
//                             (reglas por defecto, SUBCONTRATISTA); la insignia queda «Vigente».
//   COMPUERTA_PASO=imile      programa en CUENTA_IMILE_REAL un contrato desde COMPUERTA_IMILE_DESDE (por defecto el 1.º
//                             del mes siguiente en Bogotá) con las reglas vigentes salvo plazo_dias = 3; antes y después
//                             toma la huella de las fecha_limite de los envíos pendientes y exige que sea igual (D-09).
//   COMPUERTA_PASO=usuarios   invita un coordinador (COMPUERTA_CORREO_COORDINADOR) y un administrador de la cuenta
//                             DIRECTO (COMPUERTA_CORREO_ADMIN).
//   COMPUERTA_PASO=baja       con COMPUERTA_TOKEN_DESACTIVADO (token de una de las personas invitadas): /yo → 200,
//                             desactivación en la consola con motivo y el mismo token → 403 en la siguiente petición.
//                             No se reactiva.
//
// Datos personales (T-2.1-76): los correos y el token solo se leen de variables privadas con `privada()`, que valida que
// existan sin imprimir nunca su valor; el proyecto corre sin capturas, trazas ni video y con la salida de Playwright
// fuera del repo. Los títulos y los mensajes solo llevan conteos, códigos y estados HTTP. Las personas que se crean y la
// que se desactiva llevan nombres fijos de la compuerta («Compuerta 2.1 …»), nunca nombres reales.

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["cuentas", "imile", "usuarios", "baja"];
const API = process.env.BASE_URL_API ?? "";
const CUENTA_IMILE = process.env.CUENTA_IMILE_REAL ?? "";
const PREFIJO = "Compuerta 2.1";
const PREFIJO_DIRECTO = `${PREFIJO} Directo`;
const MOTIVO_BAJA = "compuerta 2.1: comprobar que la baja vale en la siguiente petición";
const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

// ---------------------------------------------------------------------------------------------------------------
// Entradas
// ---------------------------------------------------------------------------------------------------------------

function exigir(condicion: boolean, mensaje: string): void {
  if (!condicion) throw new Error(mensaje);
}

/** Valor de una variable privada (correo o token). El mensaje de error solo nombra la variable; el valor nunca sale. */
function privada(nombre: string): string {
  const valor = process.env[nombre]?.trim();
  if (!valor) throw new Error(`falta ${nombre}`);
  return valor;
}

/** Fecha de calendario de Bogotá, AAAA-MM-DD. */
const hoyBogota = (): string => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date());

function primeroDelMesSiguiente(hoy: string): string {
  const [a, m] = hoy.split("-").map(Number) as [number, number];
  return m === 12 ? `${a + 1}-01-01` : `${a}-${String(m + 1).padStart(2, "0")}-01`;
}

function diaAnterior(fecha: string): string {
  const [a, m, d] = fecha.split("-").map(Number) as [number, number, number];
  return new Date(Date.UTC(a, m - 1, d - 1)).toISOString().slice(0, 10);
}

/** Mismo texto que la consola («1 feb 2027») para afirmar la confirmación del contrato programado. */
function fechaCorta(fecha: string): string {
  const [a, m, d] = fecha.split("-").map(Number) as [number, number, number];
  return `${d} ${MESES[m - 1]} ${a}`;
}

function desdeImile(): string {
  const desde = process.env.COMPUERTA_IMILE_DESDE?.trim() || primeroDelMesSiguiente(hoyBogota());
  exigir(/^\d{4}-\d{2}-\d{2}$/.test(desde), "COMPUERTA_IMILE_DESDE debe ser AAAA-MM-DD");
  exigir(desde > hoyBogota(), "COMPUERTA_IMILE_DESDE debe ser posterior a hoy (contrato futuro, D-08)");
  return desde;
}

// ---------------------------------------------------------------------------------------------------------------
// API con la sesión de la página (el token nunca se imprime)
// ---------------------------------------------------------------------------------------------------------------

type Cuenta = { id: string; nombre: string; tipo: string };
type Contrato = { id: string; vigente_desde: string; vigente_hasta: string | null; estado: string; reglas: Record<string, unknown> };
type Usuario = { id: string; nombre: string; estado: string };
type Pendiente = { envio_id: string; fecha_limite: string | null };
type Yo = { usuario: string; cuenta_id: string | null };

const leer = <T>(page: Page, ruta: string) => apiConSesion<T>(page, "GET", ruta);
const contratosDe = (page: Page, cuenta: string) => leer<Contrato[]>(page, `/api/v1/cuentas/${cuenta}/contratos`);

/** La cuenta DIRECTO más reciente de la compuerta (el nombre lleva la fecha AAAA-MM-DD, así que ordena por texto). */
async function cuentaDirecto(page: Page): Promise<Cuenta | undefined> {
  const cuentas = await leer<Cuenta[]>(page, "/api/v1/cuentas?tipo=DIRECTO");
  return cuentas
    .filter((c) => c.nombre.startsWith(PREFIJO_DIRECTO))
    .sort((a, b) => a.nombre.localeCompare(b.nombre))
    .at(-1);
}

/**
 * Huella sha256 de los pares id|fecha_limite de todos los pendientes de la cuenta (D-09). La API de seguimiento es la
 * única lista que expone fecha_limite; los entregados ya no pueden cambiarla. Devuelve la huella y el conteo.
 */
async function huellaPlazos(page: Page, cuenta: string): Promise<{ huella: string; envios: number }> {
  const pares: string[] = [];
  for (let posicion = 0; ; ) {
    const p = await leer<{ total: number; items: Pendiente[] }>(
      page,
      `/api/v1/seguimiento/pendientes?cuenta_id=${cuenta}&posicion=${posicion}&limite=500`,
    );
    pares.push(...p.items.map((i) => `${i.envio_id}|${i.fecha_limite ?? ""}`));
    posicion += p.items.length;
    if (p.items.length === 0 || posicion >= p.total) break;
  }
  pares.sort();
  return { huella: createHash("sha256").update(pares.join("\n")).digest("hex"), envios: pares.length };
}

/** Petición con un token ajeno a la sesión; solo devuelve el estado HTTP y, si es 200, el cuerpo. */
async function conToken<T>(page: Page, token: string, ruta: string): Promise<{ status: number; cuerpo?: T }> {
  const r = await page.request.fetch(`${API}${ruta}`, { headers: { Authorization: `Bearer ${token}` } });
  return { status: r.status(), cuerpo: r.ok() ? ((await r.json()) as T) : undefined };
}

// ---------------------------------------------------------------------------------------------------------------
// Pantallas
// ---------------------------------------------------------------------------------------------------------------

async function abrir(page: Page, ruta: string): Promise<void> {
  await page.goto(ruta);
  await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
}

async function elegir(page: Page, combo: string, opcion: string): Promise<void> {
  await page.getByRole("dialog").getByRole("combobox", { name: combo }).click();
  await page.getByRole("option", { name: opcion, exact: true }).click();
}

const sinNulos = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== null));

const tablaContratos = (page: Page) => page.getByRole("table", { name: "Contratos de la cuenta" });

/** Invita por el diálogo de la consola; devuelve "enviada" o, si el SMTP de dev falló (502), "correo_no_enviado". */
async function invitar(page: Page, nombre: string, correo: string, rol: string): Promise<"enviada" | "correo_no_enviado"> {
  await page.getByRole("button", { name: "Invitar usuario", exact: true }).click();
  const dialogo = page.getByRole("dialog");
  await dialogo.getByLabel("Nombre", { exact: true }).fill(nombre);
  await dialogo.getByLabel("Correo", { exact: true }).fill(correo);
  await dialogo.getByRole("checkbox", { name: rol, exact: true }).check();
  await dialogo.getByRole("button", { name: "Invitar", exact: true }).click();
  const enviada = page.getByText("Invitación enviada. La persona fija su clave desde el correo.");
  const sinCorreo = dialogo.getByText("No se pudo enviar el correo de invitación", { exact: false });
  await expect(enviada.or(sinCorreo)).toBeVisible({ timeout: 60_000 });
  if (await sinCorreo.isVisible()) {
    await dialogo.getByRole("button", { name: "Cancelar", exact: true }).click();
    return "correo_no_enviado";
  }
  return "enviada";
}

// ---------------------------------------------------------------------------------------------------------------
// Pruebas
// ---------------------------------------------------------------------------------------------------------------

test.describe.configure({ mode: "serial" });

test.beforeEach(() => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  exigir(PASOS.includes(PASO ?? ""), "COMPUERTA_PASO debe ser cuentas, imile, usuarios o baja");
  exigir(API !== "", "falta BASE_URL_API");
  exigir(Boolean(process.env.E2E_SUPABASE_URL), "falta E2E_SUPABASE_URL");
});

test.describe("cuentas: cuenta DIRECTO con su primer contrato", () => {
  test.skip(PASO !== "cuentas", "otro paso");

  test("alta de la cuenta y contrato vigente desde hoy", async ({ page }) => {
    const hoy = hoyBogota();
    const nombre = `${PREFIJO_DIRECTO} ${hoy}`;
    await abrir(page, "/consola/cuentas");

    // Repetir el paso el mismo día reutiliza la cuenta: nunca se crean dos con el mismo nombre.
    let cuenta = await cuentaDirecto(page);
    if (cuenta?.nombre !== nombre) {
      await page.getByRole("button", { name: "Nueva cuenta", exact: true }).click();
      const dialogo = page.getByRole("dialog");
      await dialogo.getByRole("radio", { name: "Directo", exact: true }).check();
      await dialogo.getByLabel("Nombre", { exact: true }).fill(nombre);
      await dialogo.getByRole("button", { name: "Crear cuenta", exact: true }).click();
      await expect(page.getByText("Cuenta creada.")).toBeVisible();
      cuenta = await cuentaDirecto(page);
    }
    exigir(cuenta?.nombre === nombre, "la cuenta DIRECTO de la compuerta no aparece en /cuentas");

    await abrir(page, `/consola/cuentas/${cuenta!.id}?pestana=contratos`);
    if ((await contratosDe(page, cuenta!.id)).length === 0) {
      await page.getByRole("button", { name: "Nuevo contrato", exact: true }).click();
      const dialogo = page.getByRole("dialog");
      await dialogo.getByLabel("Vigente desde", { exact: true }).fill(hoy);
      await elegir(page, "Modalidad legal", "Subcontratista");
      await dialogo.getByLabel("Razón social del operador", { exact: true }).fill(`${PREFIJO} Operador Postal S.A.S.`);
      await dialogo.getByLabel("NIT del operador", { exact: true }).fill("900000001");
      await dialogo.getByRole("button", { name: "Guardar contrato", exact: true }).click();
      await expect(page.getByText("Contrato programado.")).toBeVisible();
    }
    await expect(tablaContratos(page).getByText("Vigente", { exact: true })).toBeVisible();
    const contratos = await contratosDe(page, cuenta!.id);
    expect(contratos.map((c) => c.estado)).toEqual(["VIGENTE"]);
  });
});

test.describe("imile: contrato futuro sin mover las fechas límite (D-07, D-09)", () => {
  test.skip(PASO !== "imile", "otro paso");

  test("programa plazo_dias = 3 y la huella de fecha_limite no cambia", async ({ page }) => {
    exigir(CUENTA_IMILE !== "", "falta CUENTA_IMILE_REAL");
    const desde = desdeImile();
    await abrir(page, `/consola/cuentas/${CUENTA_IMILE}?pestana=contratos`);

    const previos = await contratosDe(page, CUENTA_IMILE);
    const vigente = previos.find((c) => c.estado === "VIGENTE");
    exigir(vigente !== undefined, "la cuenta IMILE no tiene contrato vigente");
    exigir(!previos.some((c) => c.estado === "PROGRAMADO"), "IMILE ya tiene un contrato programado: revisarlo antes de repetir el paso");
    const antes = await huellaPlazos(page, CUENTA_IMILE);

    // El formulario parte de las reglas del contrato abierto: solo se cambia el plazo.
    await page.getByRole("button", { name: "Nuevo contrato", exact: true }).click();
    const dialogo = page.getByRole("dialog");
    await dialogo.getByLabel("Vigente desde", { exact: true }).fill(desde);
    await dialogo.getByLabel("Plazo en días", { exact: true }).fill("3");
    // Un contrato anterior a la 0012 no trae plantilla ni operador y el nuevo los exige (ADR-021: el vigente no se
    // corrige); solo entonces se completan, con datos de la compuerta.
    const plantilla = await dialogo.getByRole("combobox", { name: "Plantilla del reporte" }).textContent();
    if (!plantilla?.includes("Cierre IMILE")) await elegir(page, "Plantilla del reporte", "Cierre IMILE");
    const razonSocial = dialogo.getByLabel("Razón social del operador", { exact: true });
    if ((await razonSocial.count()) > 0 && (await razonSocial.inputValue()) === "") {
      await razonSocial.fill(`${PREFIJO} Operador Postal S.A.S.`);
      await dialogo.getByLabel("NIT del operador", { exact: true }).fill("900000001");
    }
    await dialogo.getByRole("button", { name: "Guardar contrato", exact: true }).click();

    const confirmacion = page.getByRole("alertdialog");
    await expect(confirmacion).toContainText(
      `El contrato vigente se cerrará el ${fechaCorta(diaAnterior(desde))} y el nuevo regirá desde el ${fechaCorta(desde)}.`,
    );
    await confirmacion.getByRole("button", { name: "Programar contrato", exact: true }).click();
    await expect(page.getByText("Contrato programado.")).toBeVisible();
    await expect(tablaContratos(page).getByText("Programado", { exact: true })).toBeVisible();

    const despuesContratos = await contratosDe(page, CUENTA_IMILE);
    const programado = despuesContratos.find((c) => c.estado === "PROGRAMADO");
    exigir(programado?.vigente_desde === desde, "el contrato programado no tiene la fecha pedida");
    // Una clave ausente y una en null significan lo mismo (el formulario guarda todas las claves).
    expect(sinNulos(programado!.reglas)).toEqual(sinNulos({ ...vigente!.reglas, plazo_dias: 3 }));
    expect(despuesContratos.find((c) => c.id === vigente!.id)?.vigente_hasta).toBe(diaAnterior(desde));

    const despues = await huellaPlazos(page, CUENTA_IMILE);
    expect(despues.envios, "conteo de pendientes IMILE").toBe(antes.envios);
    expect(despues.huella === antes.huella, `huella de fecha_limite de ${antes.envios} pendientes`).toBe(true);
  });
});

test.describe("usuarios: invitar un coordinador y un administrador de cuenta (D-13, D-16)", () => {
  test.skip(PASO !== "usuarios", "otro paso");

  test("invitaciones por la consola", async ({ page }) => {
    const hoy = hoyBogota();
    const correoCoordinador = privada("COMPUERTA_CORREO_COORDINADOR");
    const correoAdmin = privada("COMPUERTA_CORREO_ADMIN");

    await abrir(page, "/consola/usuarios");
    const coordinador = await invitar(page, `${PREFIJO} Coordinador ${hoy}`, correoCoordinador, "Coordinador");

    const cuenta = await cuentaDirecto(page);
    exigir(cuenta !== undefined, "falta la cuenta DIRECTO de la compuerta (corre antes COMPUERTA_PASO=cuentas)");
    await abrir(page, `/consola/cuentas/${cuenta!.id}?pestana=usuarios`);
    const admin = await invitar(page, `${PREFIJO} Administrador ${hoy}`, correoAdmin, "Administrador de cuenta");

    exigir(coordinador === "enviada" && admin === "enviada", "SMTP de dev no envía (CORREO_NO_ENVIADO)");
  });
});

test.describe("baja: la siguiente petición de la persona desactivada recibe 403 (D-01, D-15)", () => {
  test.skip(PASO !== "baja", "otro paso");

  test("desactivar en la consola y rechazo inmediato del mismo token", async ({ page }) => {
    const token = privada("COMPUERTA_TOKEN_DESACTIVADO");
    const antes = await conToken<Yo>(page, token, "/api/v1/yo");
    exigir(antes.status === 200, `GET /yo con el token de la persona: HTTP ${antes.status} (se esperaba 200)`);
    const yo = antes.cuerpo!;

    await abrir(page, yo.cuenta_id ? `/consola/cuentas/${yo.cuenta_id}?pestana=usuarios` : "/consola/usuarios");
    const lista = await leer<Usuario[]>(page, yo.cuenta_id ? `/api/v1/cuentas/${yo.cuenta_id}/usuarios` : "/api/v1/usuarios");
    const persona = lista.find((u) => u.id === yo.usuario);
    exigir(persona !== undefined, "la persona del token no aparece en la lista de usuarios");
    // Solo se desactiva a alguien creado por la compuerta.
    exigir(persona!.nombre.startsWith(PREFIJO), "el token no es de una persona invitada por la compuerta");
    exigir(persona!.estado === "ACTIVO", "la persona ya estaba inactiva");

    await page.getByRole("button", { name: `Desactivar ${persona!.nombre}`, exact: true }).filter({ visible: true }).click();
    const dialogo = page.getByRole("dialog");
    await dialogo.getByLabel("Motivo").fill(MOTIVO_BAJA);
    await dialogo.getByRole("button", { name: "Desactivar", exact: true }).click();
    await expect(page.getByText("Usuario desactivado.")).toBeVisible();

    const despues = await conToken<Yo>(page, token, "/api/v1/yo");
    expect(despues.status, "GET /yo con el mismo token tras la baja").toBe(403);
  });
});
