import { expect } from "./bypass";
import { apiConSesion, haySesion as hay, testConSesion as test } from "./consola";

test("el administrador con sesión entra al diagnóstico y la API aplica su contexto", async ({ page }) => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  await page.goto("/consola/diagnostico");
  await expect(page.getByTestId("api-version")).not.toBeEmpty();
  await expect(page.getByTestId("yo-rol-db")).toHaveText("lucg_api");
  await expect(page.getByTestId("yo-org-tipo")).toHaveText("lucg");
});

test("/consola abre el tablero «Operación» (D-06 de 4.3)", async ({ page }) => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  await page.goto("/consola/diagnostico");
  await expect(page.getByTestId("api-version")).not.toBeEmpty();
  if (test.info().project.name === "preview") {
    // La vista previa habla con la API de dev, que no da `operacion.ver` hasta que esta rama se fusione y despliegue.
    const yo = await apiConSesion<{ permisos: string[] }>(page, "GET", "/api/v1/yo");
    test.skip(!yo.permisos.includes("operacion.ver"), "la API de dev aún no tiene el tablero «Operación»");
  }
  await page.goto("/consola");
  await expect(page).toHaveURL(/\/consola\/operacion\?cuenta=/);
  await expect(page.getByRole("heading", { level: 1, name: "Operación", exact: true })).toBeVisible();
});
