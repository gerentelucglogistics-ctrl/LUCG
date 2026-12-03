// GPS que nunca bloquea (Pitfall 13): sin posición devuelve null. Sin A-GPS el primer fix tarda decenas de segundos.
export type Posicion = { lat: number; lon: number; precision: number };

/** Mantiene el receptor caliente; devuelve la función que lo apaga. */
export function calentarGps(): () => void {
  if (!("geolocation" in navigator)) return () => {};
  const id = navigator.geolocation.watchPosition(
    () => {},
    () => {},
    { enableHighAccuracy: true, maximumAge: 60000 },
  );
  return () => navigator.geolocation.clearWatch(id);
}

export function tomarPosicion(): Promise<Posicion | null> {
  return new Promise((resolver) => {
    if (!("geolocation" in navigator)) return resolver(null);
    try {
      navigator.geolocation.getCurrentPosition(
        (p) => resolver({ lat: p.coords.latitude, lon: p.coords.longitude, precision: p.coords.accuracy }),
        () => resolver(null),
        { enableHighAccuracy: true, timeout: 20000, maximumAge: 60000 },
      );
    } catch {
      resolver(null);
    }
  });
}
