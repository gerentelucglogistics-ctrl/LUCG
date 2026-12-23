import { randomUUID } from "node:crypto";
import { request as pwRequest } from "@playwright/test";
import { expect, test } from "./bypass";
import { sesionPorApi } from "./sesion";

// Separación por cuenta probada en dev con usuarios externos reales (fase 2.1, D-20, R03). Solo lectura: no crea datos.
// La siembra (scripts/sembrar-cuentas-e2e.sh y sembrar-usuario-e2e.sh en deploy-dev.yml) deja dos cuentas DIRECTO, un
// administrador de «E2E Cuenta A», un consulta de «E2E Cuenta B» y un envío sintético en B (guía fija, capturado por la
// siembra de cuentas: B es DIRECTO y no importa archivos).
const usuarioA = process.env.E2E_USER_CUENTA_A;
const claveA = process.env.E2E_PASS_CUENTA_A;
const usuarioB = process.env.E2E_USER_CUENTA_B;
const claveB = process.env.E2E_PASS_CUENTA_B;
const api = process.env.BASE_URL_API;
const supabaseUrl = process.env.E2E_SUPABASE_URL;
const apikey = process.env.E2E_SUPABASE_PUBLISHABLE_KEY;
// Superadministrador e2e y cuenta «E2E IMILE» (plan 09): solo para el control de un envío de otra cuenta.
const usuarioAdmin = process.env.E2E_USER_ADMIN;
const claveAdmin = process.env.E2E_PASS_ADMIN;
const cuentaImile = process.env.E2E_CUENTA_IMILE;

// Guía sintética del envío que captura scripts/sembrar-cuentas-e2e.sh en B (dato de prueba, no un paquete real).
const GUIA_E2E_B = "E2E-GUIA-B-0001";

test.skip(
  !usuarioA || !claveA || !usuarioB || !claveB || !api || !supabaseUrl || !apikey,
  "faltan variables de e2e (usuarios de las cuentas A y B, API o Supabase)",
);

// El control negativo de A usa el id que vio B: las pruebas corren en orden.
test.describe.configure({ mode: "serial" });

type Cabeceras = Record<string, string>;
type Yo = { org_tipo: string | null; roles: string[]; cuenta_id: string | null };

// El token nunca se imprime (T-01.1-34): solo viaja en la cabecera.
async function cabecerasDe(usuario: string, clave: string): Promise<Cabeceras> {
  const rc = await pwRequest.newContext();
  try {
    const sesion = await sesionPorApi(rc, { email: usuario, password: clave });
    return { Authorization: `Bearer ${sesion.access_token}` };
  } finally {
    await rc.dispose();
  }
}

const resolver = (ref: string, cuentaId?: string) =>
  `${api}/api/v1/envios/resolver?ref=${encodeURIComponent(ref)}${cuentaId ? `&cuenta_id=${cuentaId}` : ""}`;

let authA: Cabeceras;
let authB: Cabeceras;
let yoA: Yo;
let yoB: Yo;
let envioB: string; // id del envío sembrado en la cuenta B, visto por su usuario

test.beforeAll(async () => {
  authA = await cabecerasDe(usuarioA!, claveA!);
  authB = await cabecerasDe(usuarioB!, claveB!);
  const rc = await pwRequest.newContext();
  try {
    yoA = await (await rc.get(`${api}/api/v1/yo`, { headers: authA })).json();
    yoB = await (await rc.get(`${api}/api/v1/yo`, { headers: authB })).json();
  } finally {
    await rc.dispose();
  }
});

test("/yo de A y de B trae org_tipo cuenta, su rol y cuentas distintas", async () => {
  expect(yoA.org_tipo).toBe("cuenta");
  expect(yoA.roles).toContain("administrador");
  expect(yoB.org_tipo).toBe("cuenta");
  expect(yoB.roles).toContain("consulta");
  expect(yoA.cuenta_id).toBeTruthy();
  expect(yoB.cuenta_id).toBeTruthy();
  expect(yoA.cuenta_id).not.toBe(yoB.cuenta_id);
});

test("un envío de la cuenta IMILE responde 404 a los usuarios de A y de B", async ({ request }) => {
  test.skip(!usuarioAdmin || !claveAdmin || !cuentaImile, "faltan E2E_USER_ADMIN, E2E_PASS_ADMIN o E2E_CUENTA_IMILE");
  const admin = await cabecerasDe(usuarioAdmin!, claveAdmin!);
  const pendientes = await request.get(
    `${api}/api/v1/seguimiento/pendientes?cuenta_id=${encodeURIComponent(cuentaImile!)}&limite=1`,
    { headers: admin },
  );
  expect(pendientes.status()).toBe(200);
  const items: { envio_id: string }[] = (await pendientes.json()).items;
  test.skip(items.length === 0, "la cuenta E2E IMILE aún no tiene pendientes que usar como control");
  for (const auth of [authA, authB]) {
    const r = await request.get(`${api}/api/v1/envios/${items[0].envio_id}`, { headers: auth });
    expect(r.status()).toBe(404);
  }
});

test("B ve el envío sembrado en su cuenta: resolver 200 y detalle 200 con su cuenta_id", async ({ request }) => {
  const r = await request.get(resolver(GUIA_E2E_B), { headers: authB });
  expect(r.status()).toBe(200);
  const resolucion = await r.json();
  expect(resolucion.candidatos).toHaveLength(1);
  expect(resolucion.candidatos[0].cuenta_id).toBe(yoB.cuenta_id);
  envioB = resolucion.candidatos[0].envio_id;

  const detalle = await request.get(`${api}/api/v1/envios/${envioB}`, { headers: authB });
  expect(detalle.status()).toBe(200);
  expect((await detalle.json()).cuenta_id).toBe(yoB.cuenta_id);
});

test("A recibe 404 en el resolver y en el detalle del envío que ve B", async ({ request }) => {
  test.skip(!envioB, "depende del control positivo de B (la prueba anterior)");
  const resuelto = await request.get(resolver(GUIA_E2E_B), { headers: authA });
  expect(resuelto.status()).toBe(404);
  expect((await resuelto.json()).title).toBe("REFERENCIA_NO_ENCONTRADA");
  const detalle = await request.get(`${api}/api/v1/envios/${envioB}`, { headers: authA });
  expect(detalle.status()).toBe(404);
});

test("el resolver de A, con o sin cuenta_id, no devuelve AMBIGUO ni candidatos de B", async ({ request }) => {
  for (const cuentaId of [undefined, yoB.cuenta_id!, yoA.cuenta_id!]) {
    const r = await request.get(resolver(GUIA_E2E_B, cuentaId), { headers: authA });
    expect(r.status()).toBe(404);
    const cuerpo = await r.json();
    expect(cuerpo.resultado).toBeUndefined();
    expect(cuerpo.candidatos).toBeUndefined();
  }
});

test("el administrador de A lista los usuarios de A y recibe 403 con los de B", async ({ request }) => {
  const propios = await request.get(`${api}/api/v1/cuentas/${yoA.cuenta_id}/usuarios`, { headers: authA });
  expect(propios.status()).toBe(200);
  const usuarios: { cuenta_id: string | null }[] = await propios.json();
  expect(usuarios.length).toBeGreaterThan(0);
  for (const u of usuarios) expect(u.cuenta_id).toBe(yoA.cuenta_id);

  const ajenos = await request.get(`${api}/api/v1/cuentas/${yoB.cuenta_id}/usuarios`, { headers: authA });
  expect(ajenos.status()).toBe(403);
});

test("el consulta de B recibe 403 en los usuarios de su cuenta", async ({ request }) => {
  const r = await request.get(`${api}/api/v1/cuentas/${yoB.cuenta_id}/usuarios`, { headers: authB });
  expect(r.status()).toBe(403);
});

test("A y B reciben 403 en /cuentas (es de uso interno)", async ({ request }) => {
  for (const auth of [authA, authB]) {
    const r = await request.get(`${api}/api/v1/cuentas`, { headers: auth });
    expect(r.status()).toBe(403);
  }
});

test("un envío inexistente responde 404 también a los externos", async ({ request }) => {
  for (const auth of [authA, authB]) {
    const r = await request.get(`${api}/api/v1/envios/${randomUUID()}`, { headers: auth });
    expect(r.status()).toBe(404);
  }
});
