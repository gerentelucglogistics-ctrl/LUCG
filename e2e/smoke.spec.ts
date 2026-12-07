import { expect, test } from "./bypass";

// La versión de la API vive en /consola/diagnostico (D-04, requiere sesión; la cubre consola-sesion.spec.ts).
test("la consola sin sesión lleva al ingreso", async ({ page }) => {
  await page.goto("/consola");
  await expect(page).toHaveURL(/\/login/);
  await expect(page.getByRole("heading", { name: "Iniciar sesión" })).toBeVisible();
});
