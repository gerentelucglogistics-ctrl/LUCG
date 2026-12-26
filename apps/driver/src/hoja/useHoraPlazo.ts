// Hora con la que el semáforo de la parada compara sus dos instantes (ADR-037 §8): la más tardía entre el reloj del
// teléfono y la hora del servidor de la última descarga, así un reloj atrasado no devuelve un vencido a verde. No usa
// la red. Un solo temporizador por pantalla: se llama en el padre y el valor baja a las paradas.
import { useEffect, useState } from "react";

const CADA_MS = 60_000;

/** Se recalcula cada 60 s y al volver a la app. */
export function useHoraPlazo(horaServidor: string | null): Date {
  const [reloj, setReloj] = useState(() => Date.now());
  useEffect(() => {
    const leer = () => setReloj(Date.now());
    const cada = setInterval(leer, CADA_MS);
    document.addEventListener("visibilitychange", leer);
    return () => {
      clearInterval(cada);
      document.removeEventListener("visibilitychange", leer);
    };
  }, []);
  return new Date(horaServidor === null ? reloj : Math.max(reloj, Date.parse(horaServidor)));
}
