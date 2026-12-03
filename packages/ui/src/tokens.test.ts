// @vitest-environment node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("./tokens.css", import.meta.url), "utf8");

const colores = new Map<string, string>();
for (const m of css.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) colores.set(m[1], m[2]);

function luminancia(hex: string): number {
  const canal = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * canal(1) + 0.7152 * canal(3) + 0.0722 * canal(5);
}

function contraste(a: string, b: string): number {
  const [x, y] = [luminancia(a), luminancia(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

function color(nombre: string): string {
  const v = colores.get(nombre);
  if (!v) throw new Error(`Falta el token --${nombre}`);
  return v;
}

const BLANCO = "#ffffff";
const GRUPOS = [
  "por-recibir",
  "en-inventario",
  "asignados",
  "en-ruta",
  "con-novedades",
  "devueltos-bodega",
  "en-devolucion",
  "entregados",
  "cerrados",
];

describe("contraste WCAG de los tokens", () => {
  it.each(GRUPOS)("grupo %s: texto sobre su fondo >= 4,5:1", (g) => {
    expect(contraste(color(`color-grupo-${g}`), color(`color-grupo-${g}-fondo`))).toBeGreaterThanOrEqual(4.5);
  });

  it("ink sobre blanco >= 7:1", () => {
    expect(contraste(color("color-ink"), BLANCO)).toBeGreaterThanOrEqual(7);
  });

  it("blanco sobre brand-700 sirve como texto grande AAA (>= 4,5:1)", () => {
    expect(contraste(BLANCO, color("color-brand-700"))).toBeGreaterThanOrEqual(4.5);
  });

  it("foco sobre blanco >= 3:1", () => {
    expect(contraste(color("color-foco"), BLANCO)).toBeGreaterThanOrEqual(3);
  });

  it("borde-campo sobre blanco y sobre paper >= 3:1", () => {
    expect(contraste(color("color-borde-campo"), BLANCO)).toBeGreaterThanOrEqual(3);
    expect(contraste(color("color-borde-campo"), color("color-paper"))).toBeGreaterThanOrEqual(3);
  });
});

describe("tokens.css no rompe el sitio (D-20)", () => {
  it("no contiene @source, @layer ni @import", () => {
    expect(css).not.toMatch(/@source|@layer|@import/);
  });

  it("no redefine claves por defecto de Tailwind", () => {
    expect(css).not.toMatch(/--radius-(xs|sm|md|lg|xl|2xl|3xl|4xl):/);
    expect(css).not.toMatch(/--shadow-(2xs|xs|sm|md|lg|xl|2xl):/);
    expect(css).not.toMatch(/--text-[\w-]+:/);
    expect(css).not.toMatch(/--spacing:/);
  });

  it("ningún nombre de variable se declara dos veces", () => {
    const nombres = [...css.matchAll(/^\s*(--[\w-]+):/gm)].map((m) => m[1]);
    const repetidos = nombres.filter((n, i) => nombres.indexOf(n) !== i);
    expect(repetidos).toEqual([]);
  });
});
