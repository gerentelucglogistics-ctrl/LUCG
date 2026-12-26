// Semáforo de una parada, igual en la lista y en la pantalla de la parada (D-14, ADR-037 §8). La API da los dos
// instantes y la app solo los compara con la hora (`nivelPlazo`): funciona sin señal y no conoce reglas del contrato.
// Es un dato de la parada: no reordena, no avisa, no cuenta ni bloquea nada (PR-11).
import { SemaforoPlazo, nivelPlazo, textoTiempo } from "@lucg/ui";
import { limiteCorto } from "./formato";
import type { Parada } from "./Paradas";
import { TEXTOS_PARADAS, textoLimite } from "./textos";

/** Con todo entregado (aunque falte subir) o la hoja CERRADA no se muestra. */
export function PlazoParada({ parada, entregada, cerrada, ahora }: { parada: Parada; entregada: boolean; cerrada: boolean; ahora: Date }) {
  const { fecha_limite, amarillo_desde = null } = parada;
  // `undefined`: ruta guardada por una app anterior; decir «Sin plazo» sería falso.
  if (entregada || cerrada || fecha_limite === undefined) return null;
  const nivel = nivelPlazo(fecha_limite, amarillo_desde, ahora);
  if (fecha_limite === null || nivel === null) return <p className="text-base text-ink">{TEXTOS_PARADAS.sinPlazo}</p>;
  return (
    <SemaforoPlazo
      tamano="pwa"
      nivel={nivel}
      fechaLimite={textoLimite(limiteCorto(fecha_limite))}
      tiempoRestante={textoTiempo(fecha_limite, ahora)}
    />
  );
}
