import { expect } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test } from "./consola";

test("el administrador con sesión entra al diagnóstico y la API aplica su contexto", async ({ page }) => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  await page.goto("/consola/diagnostico");
  await expect(page.getByTestId("api-version")).not.toBeEmpty();
  await expect(page.getByTestId("yo-rol-db")).toHaveText("lucg_api");
  await expect(page.getByTestId("yo-org-tipo")).toHaveText("lucg");
});

test("/consola abre el tablero IMILE (D-04)", async ({ page }) => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  test.skip(!process.env.BASE_URL_API, "falta BASE_URL_API");
  await page.goto("/consola/diagnostico");
  await expect(page.getByTestId("api-version")).not.toBeEmpty();
  const cuentas = await apiConSesion<{ id: string; usa_conector?: boolean }[]>(
    page,
    "GET",
    "/api/v1/cuentas?tipo=ALIADO&estado=ACTIVA",
  );
  // Qué cuenta ordena primero depende de los datos (D-11 de 3.5.1): se elige una que abra el tablero.
  // D-17 de 03.5.1: en `preview` la API de dev puede no mandar aún `usa_conector`, por eso `!== false` (cubre solo el
  // campo ausente: una cuenta con false nunca se elige). Se retira en la fase 3.5.2.
  const conConector = cuentas.find((c) => c.usa_conector !== false);
  expect(conConector, "no hay una cuenta aliada activa que use el conector").toBeTruthy();
  await page.goto(`/consola?cuenta=${conConector!.id}`);
  await expect(page).toHaveURL(/\/consola\/imile/);
});
