import { afterEach, describe, expect, it, vi } from "vitest";
import { tomarPosicion } from "./gps";
import { textoMarca } from "./fotos";

function simular(geo: unknown) {
  vi.stubGlobal("navigator", { geolocation: geo });
}
afterEach(() => vi.unstubAllGlobals());

describe("gps", () => {
  it("resuelve null si getCurrentPosition falla (timeout)", async () => {
    simular({ getCurrentPosition: (_ok: unknown, mal: () => void) => mal() });
    await expect(tomarPosicion()).resolves.toBeNull();
  });
  it("devuelve lat, lon y precisión con éxito", async () => {
    simular({ getCurrentPosition: (ok: (p: unknown) => void) => ok({ coords: { latitude: 7.88, longitude: -76.63, accuracy: 12 } }) });
    await expect(tomarPosicion()).resolves.toEqual({ lat: 7.88, lon: -76.63, precision: 12 });
  });
  it("resuelve null sin geolocalización", async () => {
    simular(undefined);
    vi.stubGlobal("navigator", {});
    await expect(tomarPosicion()).resolves.toBeNull();
  });
});

describe("textoMarca", () => {
  it("formatea en America/Bogota", () => {
    expect(textoMarca("LUCG-PRUEBA-01", new Date("2026-12-03T19:05:00Z"))).toBe("LUCG-PRUEBA-01 · 3 dic 2026, 14:05");
  });
});
