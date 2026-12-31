import type { Page } from "@playwright/test";
import { expect } from "./bypass";

// Lo que las specs de la consola miran en cualquier pantalla.

/** Fecha corta como la escribe la consola: «23 dic 2026». */
export const fecha = (dia: string) => {
  const [a, m, d] = dia.split("-").map(Number);
  return `${d} ${["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"][m! - 1]} ${a}`;
};

export const titulo = (page: Page, nombre: string) => page.getByRole("heading", { level: 1, name: nombre, exact: true });

/** El texto, dentro del contenido (el menú y los filtros repiten algunos). */
export const texto = (page: Page, t: string | RegExp) => page.getByRole("main").getByText(t, { exact: true });

/** Ni la página ni el contenido se desplazan a lo ancho. */
export async function sinDesplazamiento(page: Page, donde: string) {
  const sobra = await page.evaluate(() =>
    [document.documentElement, document.querySelector("main")!].map((e) => e.scrollWidth - e.clientWidth),
  );
  expect(sobra, `${donde}: píxeles de más a lo ancho (página, contenido)`).toEqual([0, 0]);
}
