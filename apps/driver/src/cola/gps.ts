// Punto de la entrega (D-03, D-04; DP-13, ADR-031 §7): una sola lectura con getCurrentPosition por entrega, nunca
// rastreo ni recorrido del repartidor (sin vigilancia continua de la posición). Nunca bloquea: sin permiso o sin
// posición a tiempo, la entrega se guarda igual con la falta declarada. Sin A-GPS el primer fix tarda decenas de segundos.

export interface Ubicacion {
  lat: number;
  lon: number;
  precision_m: number;
  hora: string; // ISO, hora de la posición (`position.timestamp`)
}
export type FaltaUbicacion = "SIN_PERMISO" | "SIN_POSICION";
export type ResultadoGps = Ubicacion | { falta: FaltaUbicacion };

const OPCIONES: PositionOptions = { enableHighAccuracy: true, timeout: 20_000, maximumAge: 60_000 };
const PERMISO_DENEGADO = 1; // GeolocationPositionError.PERMISSION_DENIED

/** Una lectura de la posición. Nunca lanza: devuelve el punto o `{falta}` (code 1 → SIN_PERMISO; el resto, SIN_POSICION). */
export function tomarPosicion(): Promise<ResultadoGps> {
  return new Promise((resolver) => {
    if (typeof navigator === "undefined" || !navigator.geolocation) return resolver({ falta: "SIN_POSICION" });
    try {
      navigator.geolocation.getCurrentPosition(
        (p) =>
          resolver({ lat: p.coords.latitude, lon: p.coords.longitude, precision_m: p.coords.accuracy, hora: new Date(p.timestamp).toISOString() }),
        (e) => resolver({ falta: e.code === PERMISO_DENEGADO ? "SIN_PERMISO" : "SIN_POSICION" }),
        OPCIONES,
      );
    } catch {
      resolver({ falta: "SIN_POSICION" });
    }
  });
}
