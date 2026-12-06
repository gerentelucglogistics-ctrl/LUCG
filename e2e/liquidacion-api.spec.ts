import { request as pwRequest } from "@playwright/test";
import { expect, test } from "./bypass";
import { sesionPorApi } from "./sesion";

// API de equivalencias, repartidores y liquidación en dev (fase 1.4, D-13, D-15, D-18): solo lectura (Pitfall 7).
// Nunca crea repartidores, tarifas, confirmaciones ni cierres: app.repartidores no tiene cuenta y contaminaría la
// liquidación real. No afirma conteos ni imprime cuerpos.
const usuario = process.env.E2E_USER_ADMIN;
const clave = process.env.E2E_PASS_ADMIN;
const api = process.env.BASE_URL_API;
const cuentaImile = process.env.E2E_CUENTA_IMILE;
// sesionPorApi lee E2E_SUPABASE_URL y E2E_SUPABASE_PUBLISHABLE_KEY; sin ellas se salta, como antes.
const conSupabase = !!process.env.E2E_SUPABASE_URL && !!process.env.E2E_SUPABASE_PUBLISHABLE_KEY;

test.skip(
  !usuario || !clave || !api || !conSupabase || !cuentaImile,
  "faltan variables de e2e (usuario, API, Supabase o E2E_CUENTA_IMILE)",
);

const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const base = (ruta: string) => `${api}/api/v1/${ruta}`;
const urlCuenta = (ruta: string) => `${base(ruta)}?cuenta_id=${encodeURIComponent(cuentaImile!)}`;

// Periodo (AAAA-MM) del mes actual en America/Bogota.
function periodoActual(): string {
  const partes = new Intl.DateTimeFormat("en-CA", {
    timeZone: "America/Bogota",
    year: "numeric",
    month: "2-digit",
  }).formatToParts(new Date());
  const valor = (tipo: string) => partes.find((p) => p.type === tipo)!.value;
  return `${valor("year")}-${valor("month")}`;
}
const periodo = periodoActual();

// Un solo login por API para todo el archivo. El token nunca se imprime (T-01.4-50).
let auth: Record<string, string>;

test.beforeAll(async () => {
  const rc = await pwRequest.newContext();
  try {
    const sesion = await sesionPorApi(rc, { email: usuario!, password: clave! });
    auth = { Authorization: `Bearer ${sesion.access_token}` };
  } finally {
    await rc.dispose();
  }
});

test("equivalencias responde 200 con tres conteos e items", async ({ request }) => {
  const r = await request.get(urlCuenta("equivalencias"), { headers: auth });
  expect(r.status()).toBe(200);
  const cuerpo = await r.json();
  expect(Object.keys(cuerpo.conteos)).toHaveLength(3);
  expect(Array.isArray(cuerpo.items)).toBeTruthy();
});

test("repartidores responde 200 con un arreglo", async ({ request }) => {
  const r = await request.get(base("repartidores"), { headers: auth });
  expect(r.status()).toBe(200);
  expect(Array.isArray(await r.json())).toBeTruthy();
});

test("periodos de liquidación responde 200 con un arreglo", async ({ request }) => {
  const r = await request.get(base("liquidacion/periodos"), { headers: auth });
  expect(r.status()).toBe(200);
  expect(Array.isArray(await r.json())).toBeTruthy();
});

test("resumen del periodo actual responde 200 con estado, descuentos por aprobar y por repartidor", async ({
  request,
}) => {
  const r = await request.get(base(`liquidacion/periodos/${periodo}/resumen`), { headers: auth });
  expect(r.status()).toBe(200);
  const cuerpo = await r.json();
  expect(["ABIERTO", "CERRADO"]).toContain(cuerpo.estado);
  expect(cuerpo.descuentos.leyenda).toBe("por aprobar: gerencia");
  expect(Array.isArray(cuerpo.por_repartidor)).toBeTruthy();
});

test("cargos del periodo actual responde 200 con total numérico", async ({ request }) => {
  const r = await request.get(base(`liquidacion/periodos/${periodo}/cargos`), { headers: auth });
  expect(r.status()).toBe(200);
  expect(typeof (await r.json()).total).toBe("number");
});

test("exportable.xlsx llega como Excel adjunto", async ({ request }) => {
  const r = await request.get(base(`liquidacion/periodos/${periodo}/exportable.xlsx`), { headers: auth });
  expect(r.status()).toBe(200);
  expect(r.headers()["content-type"]).toMatch(new RegExp(`^${MIME_XLSX.replace(/\./g, "\\.")}`));
  expect(r.headers()["content-disposition"]).toContain("attachment");
  // Un .xlsx es un zip: empieza con «PK».
  expect((await r.body()).subarray(0, 2).toString()).toBe("PK");
});

test("exportable.csv responde 200 como text/csv", async ({ request }) => {
  const r = await request.get(base(`liquidacion/periodos/${periodo}/exportable.csv`), { headers: auth });
  expect(r.status()).toBe(200);
  expect(r.headers()["content-type"]).toContain("text/csv");
});

test("cerrar un periodo inválido responde 422 sin escribir nada", async ({ request }) => {
  const r = await request.post(base("liquidacion/periodos/2026-13/cerrar"), { headers: auth });
  expect(r.status()).toBe(422);
});

test("confirmar una equivalencia inexistente responde 404 sin escribir nada", async ({ request }) => {
  const r = await request.post(base("equivalencias/00000000-0000-0000-0000-000000000000/confirmar"), {
    headers: auth,
    data: { repartidor_id: crypto.randomUUID() },
  });
  expect(r.status()).toBe(404);
});

test("sin token cada router responde 401", async ({ request }) => {
  for (const ruta of [urlCuenta("equivalencias"), base("repartidores"), base("liquidacion/periodos")]) {
    const r = await request.get(ruta);
    expect(r.status()).toBe(401);
  }
});
