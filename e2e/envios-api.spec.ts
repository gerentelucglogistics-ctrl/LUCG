import { randomUUID } from "node:crypto";
import type { APIRequestContext } from "@playwright/test";
import { expect, test } from "./bypass";

// API de lectura de envíos en dev (D-16). Solo lectura: referencias y uuid aleatorios, no crea datos.
const usuario = process.env.E2E_USER_ADMIN;
const clave = process.env.E2E_PASS_ADMIN;
const api = process.env.BASE_URL_API;
const supabaseUrl = process.env.E2E_SUPABASE_URL;
const apikey = process.env.E2E_SUPABASE_PUBLISHABLE_KEY;

test.skip(
  !usuario || !clave || !api || !supabaseUrl || !apikey,
  "faltan variables de e2e (usuario, API o Supabase)",
);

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

const resolver = (ref: string) => `${api}/api/v1/envios/resolver?ref=${encodeURIComponent(ref)}`;

test("resolver una referencia inexistente responde 404 REFERENCIA_NO_ENCONTRADA", async ({ request }) => {
  const r = await request.get(resolver(`E2E-NO-EXISTE-${randomUUID()}`), {
    headers: await cabecerasAuth(request),
  });
  expect(r.status()).toBe(404);
  expect((await r.json()).title).toBe("REFERENCIA_NO_ENCONTRADA");
});

test("un envío inexistente responde 404 ENVIO_NO_ENCONTRADO", async ({ request }) => {
  const r = await request.get(`${api}/api/v1/envios/${randomUUID()}`, {
    headers: await cabecerasAuth(request),
  });
  expect(r.status()).toBe(404);
  expect((await r.json()).title).toBe("ENVIO_NO_ENCONTRADO");
});

test("una referencia de 101 caracteres responde 422", async ({ request }) => {
  const r = await request.get(resolver("X".repeat(101)), { headers: await cabecerasAuth(request) });
  expect(r.status()).toBe(422);
});

test("sin token la API de envíos responde 401", async ({ request }) => {
  const ref = await request.get(resolver(`E2E-NO-EXISTE-${randomUUID()}`));
  expect(ref.status()).toBe(401);
  const envio = await request.get(`${api}/api/v1/envios/${randomUUID()}`);
  expect(envio.status()).toBe(401);
});
