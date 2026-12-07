import fs from "node:fs";
import type { Page } from "@playwright/test";
import { expect, test as base } from "./bypass";
import { ARCHIVO_SESION, claveSesion } from "./sesion";

// Piezas comunes de los specs de la consola con sesión (consola-sesion, consola-imile, consola-capturas, compuerta-dev).

/** La sesión la escribe el proyecto setup; se comprueba al correr la prueba, no al cargar el archivo. */
export const haySesion = () => fs.existsSync(ARCHIVO_SESION);

/** `test` con el storageState del administrador cuando el setup lo escribió. */
export const testConSesion = base.extend({
  storageState: async ({}, use) => {
    await use(haySesion() ? ARCHIVO_SESION : undefined);
  },
});

/** Access token de la sesión que la página guardó en localStorage. Nunca se imprime. */
export async function tokenDePagina(page: Page): Promise<string> {
  const crudo = await page.evaluate((k) => localStorage.getItem(k), claveSesion(process.env.E2E_SUPABASE_URL!));
  if (crudo === null) throw new Error("la página no tiene sesión");
  return (JSON.parse(crudo) as { access_token: string }).access_token;
}

/**
 * Llama a la API con la sesión de la página. El mensaje de error solo lleva el método, la ruta sin ids ni query y el
 * estado: nunca el cuerpo (puede traer nombres de repartidores).
 */
export async function apiConSesion<T>(
  page: Page,
  metodo: "GET" | "POST",
  ruta: string,
  datos?: unknown,
  api = process.env.BASE_URL_API ?? "",
): Promise<T> {
  const r = await page.request.fetch(`${api}${ruta}`, {
    method: metodo,
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}` },
    data: datos,
  });
  if (!r.ok()) throw new Error(`${metodo} ${ruta.split("?")[0]!.replace(/[0-9a-f-]{36}/g, ":id")}: HTTP ${r.status()}`);
  return (await r.json()) as T;
}

/**
 * Sube un archivo por la pantalla de carga de la consola y devuelve el id de la importación (de `?importacion=`).
 * Quien llama espera el estado final con lo que necesite: el reporte de la pantalla o la API.
 */
export async function subirImportacion(page: Page, archivo: string, cuenta: string): Promise<string> {
  await page.goto(`/consola/imile/carga?cuenta=${cuenta}`);
  await page.locator('input[type="file"]').setInputFiles(archivo);
  await expect(page.getByTestId("archivo-nombre")).toBeVisible();
  await page.getByRole("button", { name: "Cargar", exact: true }).click();
  await expect(page).toHaveURL(/importacion=/);
  return new URL(page.url()).searchParams.get("importacion")!;
}
