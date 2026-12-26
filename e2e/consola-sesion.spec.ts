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
  // La vista previa habla con la API de dev, que no da `operacion.ver` hasta que esta rama se fusione y despliegue.
  const sinTablero =
    test.info().project.name === "preview" &&
    !(await apiConSesion<{ permisos: string[] }>(page, "GET", "/api/v1/yo")).permisos.includes("operacion.ver");
  await page.goto("/consola");
  if (sinTablero) {
    // Lo que se abría antes: el tablero IMILE si la cuenta usa el conector; si no, «Buscar envío».
    await expect(page).toHaveURL(/\/consola\/(imile|envios)\?cuenta=/);
    const url = new URL(page.url());
    const cuentas = await apiConSesion<{ id: string; usa_conector: boolean }[]>(page, "GET", "/api/v1/cuentas");
    const elegida = cuentas.find((c) => c.id === url.searchParams.get("cuenta"));
    expect(url.pathname).toBe(elegida?.usa_conector ? "/consola/imile" : "/consola/envios");
    await expect(page.getByRole("main").getByRole("heading", { level: 1 })).toBeVisible();
    await expect(page.getByRole("link", { name: "Operación", exact: true })).toHaveCount(0);
    return;
  }
  await expect(page).toHaveURL(/\/consola\/operacion\?cuenta=/);
  await expect(page.getByRole("heading", { level: 1, name: "Operación", exact: true })).toBeVisible();
});
