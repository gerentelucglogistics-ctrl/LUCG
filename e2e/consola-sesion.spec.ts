import { expect } from "./bypass";
import { haySesion as hay, testConSesion as test } from "./consola";

test("el administrador con sesión entra al diagnóstico y la API aplica su contexto", async ({ page }) => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  await page.goto("/consola/diagnostico");
  await expect(page.getByTestId("api-version")).not.toBeEmpty();
  await expect(page.getByTestId("yo-rol-db")).toHaveText("lucg_api");
  await expect(page.getByTestId("yo-org-tipo")).toHaveText("lucg");
});

test("/consola abre el tablero IMILE (D-04)", async ({ page }) => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  await page.goto("/consola");
  await expect(page).toHaveURL(/\/consola\/imile/);
});
