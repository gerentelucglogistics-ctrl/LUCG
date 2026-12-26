import { CircleAlert, CircleCheck, Clock } from "lucide-react";
import { cn } from "../../lib/utils";

export type NivelSemaforo = "ok" | "alerta" | "error";

/** Texto, ícono y colores de cada nivel; `TarjetaIndicador` usa los mismos. */
export const NIVELES = {
  ok: { texto: "Dentro del plazo", Icono: CircleCheck, borde: "border-estado-ok", bordeIzquierdo: "border-l-estado-ok", color: "text-estado-ok" },
  alerta: { texto: "Por vencer", Icono: Clock, borde: "border-estado-alerta", bordeIzquierdo: "border-l-estado-alerta", color: "text-estado-alerta" },
  error: { texto: "Vencido", Icono: CircleAlert, borde: "border-estado-error", bordeIzquierdo: "border-l-estado-error", color: "text-estado-error" },
} as const;

export type PropsSemaforoPlazo = {
  nivel: NivelSemaforo;
  fechaLimite: string;
  tiempoRestante: string;
  compacto?: boolean;
  /** `pwa`: letra e ícono más grandes, para leer al sol. */
  tamano?: "consola" | "pwa";
  /** Reemplaza el nombre del nivel, p. ej. «Vencida» en una PQR. */
  textoNivel?: string;
};

/**
 * Nivel con ícono + fecha límite + tiempo restante (D-04). En la consola el nivel lo da la API; en la app del
 * repartidor sale de dos instantes de la API con `nivelPlazo`, para que funcione sin señal (ADR-037 §8).
 */
export function SemaforoPlazo({
  nivel,
  fechaLimite,
  tiempoRestante,
  compacto,
  tamano = "consola",
  textoNivel,
}: PropsSemaforoPlazo) {
  const { texto, Icono, borde, color } = NIVELES[nivel];
  return (
    <div
      className={cn(
        "flex border-l-4 pl-2 text-ink",
        tamano === "pwa" ? "text-base" : "text-sm",
        borde,
        compacto ? "flex-col" : "flex-row flex-wrap items-center gap-x-2",
      )}
    >
      <span className="inline-flex items-center gap-1 font-bold text-ink">
        <Icono aria-hidden className={cn("shrink-0", tamano === "pwa" ? "size-5" : "size-4", color)} />
        {textoNivel ?? texto}
      </span>
      <span>{fechaLimite}</span>
      <span className="text-muted">{tiempoRestante}</span>
    </div>
  );
}
