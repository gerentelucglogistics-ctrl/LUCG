import { request as pwRequest } from "@playwright/test";
import { expect, test } from "./bypass";
import { sesionPorApi } from "./sesion";

// API de seguimiento y calidad en dev (fase 1.3, D-15/D-16): solo lectura, forma y tipos.
// Siempre contra la cuenta de pruebas «E2E IMILE», nunca contra la cuenta IMILE real. Los conteos dependen del orden de
// los specs (importaciones-api importa entregas_dia.xlsx en esta cuenta) y del reloj, así que no se afirman valores.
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
const RANGOS = ["0", "1", "2", "3-5", "6+"];
const url = (ruta: string, consulta = "") =>
  `${api}/api/v1/${ruta}?cuenta_id=${encodeURIComponent(cuentaImile!)}${consulta}`;

// Un solo login por API para todo el archivo (sesionPorApi, como auth.setup). El token nunca se imprime (T-01.3-31).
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

// Aviso de D-01: hasta dónde llegan los datos importados.
function esperarAviso(cuerpo: Record<string, unknown>) {
  expect(typeof cuerpo.calculado_en).toBe("string");
  expect(cuerpo).toHaveProperty("ultima_entrega_importada");
  expect(cuerpo).toHaveProperty("ultima_importacion_entregas");
}

test("resumen de seguimiento responde 200 con rangos, vencidos, multa y aviso", async ({ request }) => {
  const r = await request.get(url("seguimiento/resumen"), { headers: auth });
  expect(r.status()).toBe(200);
  const cuerpo = await r.json();
  esperarAviso(cuerpo);
  expect(Object.keys(cuerpo.pendientes_por_rango).sort()).toEqual([...RANGOS].sort());
  for (const campo of ["pendientes", "vencidos", "entregados_tarde", "sin_plazo"]) {
    expect(typeof cuerpo[campo]).toBe("number");
  }
  expect(typeof cuerpo.multa.estado).toBe("string");
});

test("pendientes y vencimientos paginados responden 200 con total, items y aviso", async ({ request }) => {
  for (const ruta of ["seguimiento/pendientes", "seguimiento/vencimientos"]) {
    const r = await request.get(url(ruta, "&limite=5"), { headers: auth });
    expect(r.status()).toBe(200);
    const cuerpo = await r.json();
    esperarAviso(cuerpo);
    expect(typeof cuerpo.total).toBe("number");
    expect(Array.isArray(cuerpo.items)).toBeTruthy();
    expect(cuerpo.items.length).toBeLessThanOrEqual(5);
  }
});

test("vencimientos.xlsx llega como Excel adjunto", async ({ request }) => {
  const r = await request.get(url("seguimiento/vencimientos.xlsx"), { headers: auth });
  expect(r.status()).toBe(200);
  expect(r.headers()["content-type"]).toMatch(new RegExp(`^${MIME_XLSX.replace(/\./g, "\\.")}`));
  expect(r.headers()["content-disposition"]).toContain("attachment");
  // Un .xlsx es un zip: empieza con «PK».
  expect((await r.body()).subarray(0, 2).toString()).toBe("PK");
});

test("hallazgos de calidad responden 200 con total y conteos por control", async ({ request }) => {
  const r = await request.get(url("calidad/hallazgos"), { headers: auth });
  expect(r.status()).toBe(200);
  const cuerpo = await r.json();
  expect(typeof cuerpo.total).toBe("number");
  expect(Object.keys(cuerpo.conteos_por_control)).toHaveLength(8);
  expect(Array.isArray(cuerpo.items)).toBeTruthy();
});

test("sin token el resumen de seguimiento responde 401", async ({ request }) => {
  const r = await request.get(url("seguimiento/resumen"));
  expect(r.status()).toBe(401);
});
