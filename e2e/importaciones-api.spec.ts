import { randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import type { APIRequestContext } from "@playwright/test";
import { expect, test } from "./bypass";

// Importación IMILE asíncrona en dev (D-01): POST 202 y el worker la lleva a COMPLETADA.
// Siempre contra la cuenta de pruebas «E2E IMILE» (plan 09), nunca contra la cuenta IMILE real.
const usuario = process.env.E2E_USER_ADMIN;
const clave = process.env.E2E_PASS_ADMIN;
const api = process.env.BASE_URL_API;
const supabaseUrl = process.env.E2E_SUPABASE_URL;
const apikey = process.env.E2E_SUPABASE_PUBLISHABLE_KEY;
const cuentaImile = process.env.E2E_CUENTA_IMILE;

test.skip(
  !usuario || !clave || !api || !supabaseUrl || !apikey || !cuentaImile,
  "faltan variables de e2e (usuario, API, Supabase o E2E_CUENTA_IMILE)",
);

const FIXTURES = path.resolve(__dirname, "../apps/api/tests/fixtures/imile");
const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
const urlImportar = () => `${api}/api/v1/importaciones/imile`;

// El token nunca se imprime (T-01.1-34).
async function cabecerasAuth(request: APIRequestContext) {
  const login = await request.post(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    headers: { apikey: apikey! },
    data: { email: usuario, password: clave },
  });
  expect(login.ok()).toBeTruthy();
  const { access_token: token } = await login.json();
  return { Authorization: `Bearer ${token}` };
}

test("importar entregas_dia.xlsx responde 202 y el worker la deja COMPLETADA", async ({ request }) => {
  const auth = await cabecerasAuth(request);
  const r = await request.post(urlImportar(), {
    headers: { ...auth, "Idempotency-Key": randomUUID() },
    multipart: {
      archivo: {
        name: "entregas_dia.xlsx",
        mimeType: MIME_XLSX,
        buffer: readFileSync(path.join(FIXTURES, "entregas_dia.xlsx")),
      },
      cuenta_id: cuentaImile!,
    },
  });
  expect(r.status()).toBe(202);
  const importacion = await r.json();
  expect(importacion.estado).toBe("PENDIENTE");

  let reporte: { estado?: string } = {};
  await expect
    .poll(
      async () => {
        const g = await request.get(`${api}/api/v1/importaciones/${importacion.id}`, { headers: auth });
        reporte = await g.json();
        return reporte.estado;
      },
      { timeout: 120_000, intervals: [1000, 2000, 5000] },
    )
    .toBe("COMPLETADA");

  const { filas_total: total, conteos } = reporte as {
    filas_total: number;
    conteos: { creadas: number; aplicadas: number; repetidas: number; errores: number };
  };
  expect(total).toBe(13);
  expect(conteos.errores).toBe(0);
  // La primera corrida en la cuenta crea las 13; las siguientes son repetidas.
  expect(conteos.creadas + conteos.aplicadas + conteos.repetidas).toBe(13);
});

test("un archivo que no es xlsx responde 422 ARCHIVO_INVALIDO", async ({ request }) => {
  const r = await request.post(urlImportar(), {
    headers: { ...(await cabecerasAuth(request)), "Idempotency-Key": randomUUID() },
    multipart: {
      // Bytes de texto con nombre .xlsx: no es un zip.
      archivo: {
        name: "x.xlsx",
        mimeType: MIME_XLSX,
        buffer: readFileSync(path.join(FIXTURES, "README.md")),
      },
      cuenta_id: cuentaImile!,
    },
  });
  expect(r.status()).toBe(422);
  expect((await r.json()).title).toBe("ARCHIVO_INVALIDO");
});

test("sin token la API de importaciones responde 401", async ({ request }) => {
  const r = await request.post(urlImportar(), {
    headers: { "Idempotency-Key": randomUUID() },
    multipart: {
      archivo: { name: "x.xlsx", mimeType: MIME_XLSX, buffer: Buffer.from("x") },
      cuenta_id: cuentaImile!,
    },
  });
  expect(r.status()).toBe(401);
});
