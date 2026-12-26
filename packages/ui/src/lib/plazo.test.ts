// @vitest-environment node
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { nivelPlazo, textoDuracion, textoTiempo } from "./plazo";

type Caso = { nombre: string; limite: string | null; amarillo_desde: string | null; ahora: string; nivel: string | null };
// La misma tabla que lee apps/api/tests/envios/test_vencimientos.py (T-4.3-09).
const casos = JSON.parse(readFileSync(new URL("./plazo.casos.json", import.meta.url), "utf8")) as Caso[];

const MINUTO = 60_000;
const HORA = 60 * MINUTO;
const DIA = 24 * HORA;
const LIMITE = "2026-12-10T04:59:00Z";
const antes = (ms: number) => new Date(Date.parse(LIMITE) - ms);

describe("nivelPlazo", () => {
  it.each(casos)("$nombre", ({ limite, amarillo_desde, ahora, nivel }) => {
    expect(nivelPlazo(limite, amarillo_desde, new Date(ahora))).toBe(nivel);
  });
});

describe("textoTiempo", () => {
  it.each([
    [2 * DIA + 3 * HORA, "quedan 2 días y 3 h"],
    [DIA + 4 * HORA, "queda 1 día y 4 h"],
    [2 * DIA, "quedan 2 días"],
    [2 * DIA + 59 * MINUTO, "quedan 2 días"],
    [DIA, "queda 1 día"],
    [DIA - 1, "quedan 23 h"],
    [5 * HORA, "quedan 5 h"],
    [HORA + 59 * MINUTO, "queda 1 h"],
    [HORA - 1, "quedan 59 min"],
    [20 * MINUTO, "quedan 20 min"],
    [MINUTO, "queda 1 min"],
    [MINUTO - 1, "queda menos de 1 min"],
    [0, "queda menos de 1 min"],
    [-1, "acaba de vencer"],
    [-20 * MINUTO, "venció hace 20 min"],
    [-HORA, "venció hace 1 h"],
    [-5 * HORA, "venció hace 5 h"],
    [-DIA, "venció hace 1 día"],
    [-(2 * DIA + 3 * HORA), "venció hace 2 días y 3 h"],
  ])("con %i ms por delante dice «%s»", (falta, texto) => {
    expect(textoTiempo(LIMITE, antes(falta))).toBe(texto);
  });

  it("acepta el instante como texto ISO", () => {
    expect(textoTiempo(LIMITE, "2026-12-09T23:59:00Z")).toBe("quedan 5 h");
  });
});

describe("textoDuracion", () => {
  it.each([
    [5 * HORA, "5 h"],
    [DIA + HORA, "1 día y 1 h"],
    [20 * MINUTO, "20 min"],
    [1, "menos de 1 min"],
  ])("%i ms es «%s»", (ms, texto) => {
    expect(textoDuracion(ms)).toBe(texto);
  });
});
