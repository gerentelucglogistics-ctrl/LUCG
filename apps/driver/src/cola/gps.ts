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
// Con maximumAge de 1 min, una posición a más de un día del reloj del teléfono no es una hora creíble.
const DESFASE_MAX_MS = 24 * 60 * 60 * 1000;

/**
 * Hora de la posición en ISO. WebKit puede dar `timestamp` en otra escala (año 58931 en la compuerta e2e de 3.3) y el
 * servidor rechazaría la entrega entera: si no es creíble, vale la hora del teléfono (regla 7: se conserva la del dispositivo).
 */
function horaDePosicion(timestamp: number): string {
  const ahora = Date.now();
  return new Date(Number.isFinite(timestamp) && Math.abs(timestamp - ahora) <= DESFASE_MAX_MS ? timestamp : ahora).toISOString();
}
const PERMISO_DENEGADO = 1; // GeolocationPositionError.PERMISSION_DENIED
/** Precisión máxima que acepta el servidor (`UbicacionIn.precision_m`); más allá la posición no sirve (WR-01). */
export const PRECISION_MAX_M = 100_000;

/** ¿La lectura es usable? Una posición por red o IP puede dar precisión de cientos de km (WR-01, D-04). */
function creible(c: Pick<GeolocationCoordinates, "latitude" | "longitude" | "accuracy">): boolean {
  return (
    Number.isFinite(c.latitude) &&
    Math.abs(c.latitude) <= 90 &&
    Number.isFinite(c.longitude) &&
    Math.abs(c.longitude) <= 180 &&
    Number.isFinite(c.accuracy) &&
    c.accuracy >= 0 &&
    c.accuracy <= PRECISION_MAX_M
  );
}

/** Una lectura de la posición. Nunca lanza: devuelve el punto o `{falta}` (code 1 → SIN_PERMISO; el resto, SIN_POSICION). */
export function tomarPosicion(): Promise<ResultadoGps> {
  return new Promise((resolver) => {
    if (typeof navigator === "undefined" || !navigator.geolocation) return resolver({ falta: "SIN_POSICION" });
    try {
      navigator.geolocation.getCurrentPosition(
        (p) =>
          resolver(
            creible(p.coords)
              ? { lat: p.coords.latitude, lon: p.coords.longitude, precision_m: p.coords.accuracy, hora: horaDePosicion(p.timestamp) }
              : { falta: "SIN_POSICION" },
          ),
        (e) => resolver({ falta: e.code === PERMISO_DENEGADO ? "SIN_PERMISO" : "SIN_POSICION" }),
        OPCIONES,
      );
    } catch {
      resolver({ falta: "SIN_POSICION" });
    }
  });
}
