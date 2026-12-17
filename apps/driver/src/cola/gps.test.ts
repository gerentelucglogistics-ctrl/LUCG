import { afterEach, describe, expect, it, vi } from "vitest";
import { tomarPosicion } from "./gps";

function conGeolocalizacion(geo: Partial<Geolocation> | undefined) {
  Object.defineProperty(navigator, "geolocation", { value: geo, configurable: true });
}

afterEach(() => {
  conGeolocalizacion(undefined);
  vi.useRealTimers();
});

describe("tomarPosicion (D-03, D-04)", () => {
  it("con posición devuelve lat, lon, precision_m y la hora de la posición en ISO, con una sola lectura", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(Date.UTC(2026, 11, 17, 15, 0, 30));
    const watchPosition = vi.fn();
    const getCurrentPosition = vi.fn<Geolocation["getCurrentPosition"]>((ok) =>
      ok({ coords: { latitude: 7.88, longitude: -76.63, accuracy: 12 }, timestamp: Date.UTC(2026, 11, 17, 15, 0, 0) } as GeolocationPosition),
    );
    conGeolocalizacion({ getCurrentPosition, watchPosition });
    expect(await tomarPosicion()).toEqual({ lat: 7.88, lon: -76.63, precision_m: 12, hora: "2026-12-17T15:00:00.000Z" });
    expect(getCurrentPosition).toHaveBeenCalledTimes(1);
    expect(getCurrentPosition.mock.calls[0][2]).toEqual({ enableHighAccuracy: true, timeout: 20_000, maximumAge: 60_000 });
    expect(watchPosition).not.toHaveBeenCalled();
  });

  it.each([
    ["en otra escala (WebKit)", Date.UTC(2026, 11, 17, 15, 0, 0) * 1000],
    ["de hace dos días", Date.UTC(2026, 11, 15, 15, 0, 0)],
    ["no numérico", Number.NaN],
  ])("con un timestamp %s usa la hora del teléfono", async (_caso, timestamp) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(Date.UTC(2026, 11, 17, 15, 0, 30));
    conGeolocalizacion({
      getCurrentPosition: (ok) => ok({ coords: { latitude: 7.88, longitude: -76.63, accuracy: 12 }, timestamp } as GeolocationPosition),
    });
    expect(await tomarPosicion()).toMatchObject({ hora: "2026-12-17T15:00:30.000Z" });
  });

  it.each([
    [1, "SIN_PERMISO"],
    [2, "SIN_POSICION"],
    [3, "SIN_POSICION"],
  ])("error code %i → falta %s", async (code, falta) => {
    conGeolocalizacion({ getCurrentPosition: (_ok, err) => err?.({ code } as GeolocationPositionError) });
    expect(await tomarPosicion()).toEqual({ falta });
  });

  it.each([
    ["precisión de una posición por red (> 100 km)", { latitude: 7.88, longitude: -76.63, accuracy: 250_000 }],
    ["precisión negativa", { latitude: 7.88, longitude: -76.63, accuracy: -1 }],
    ["precisión no numérica", { latitude: 7.88, longitude: -76.63, accuracy: Number.NaN }],
    ["latitud fuera de rango", { latitude: 91, longitude: -76.63, accuracy: 12 }],
    ["longitud no numérica", { latitude: 7.88, longitude: Number.POSITIVE_INFINITY, accuracy: 12 }],
  ])("con %s descarta el punto: SIN_POSICION (WR-01)", async (_caso, coords) => {
    conGeolocalizacion({ getCurrentPosition: (ok) => ok({ coords, timestamp: Date.now() } as GeolocationPosition) });
    expect(await tomarPosicion()).toEqual({ falta: "SIN_POSICION" });
  });

  it("con precisión de 100 km justos guarda el punto (marca PRECISION_BAJA en la consola)", async () => {
    conGeolocalizacion({
      getCurrentPosition: (ok) => ok({ coords: { latitude: 7.88, longitude: -76.63, accuracy: 100_000 }, timestamp: Date.now() } as GeolocationPosition),
    });
    expect(await tomarPosicion()).toMatchObject({ precision_m: 100_000 });
  });

  it("sin navigator.geolocation → SIN_POSICION", async () => {
    conGeolocalizacion(undefined);
    expect(await tomarPosicion()).toEqual({ falta: "SIN_POSICION" });
  });

  it("si getCurrentPosition lanza, no lanza: SIN_POSICION", async () => {
    conGeolocalizacion({
      getCurrentPosition: () => {
        throw new Error("bloqueado");
      },
    });
    expect(await tomarPosicion()).toEqual({ falta: "SIN_POSICION" });
  });
});
