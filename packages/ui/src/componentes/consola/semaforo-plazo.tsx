import { CircleAlert, CircleCheck, Clock } from "lucide-react";
import { cn } from "../../lib/utils";

export type NivelSemaforo = "ok" | "alerta" | "error";

const NIVELES = {
  ok: { texto: "Dentro del plazo", Icono: CircleCheck, borde: "border-estado-ok", color: "text-estado-ok" },
  alerta: { texto: "Próximo a vencer", Icono: Clock, borde: "border-estado-alerta", color: "text-estado-alerta" },
  error: { texto: "Vencido", Icono: CircleAlert, borde: "border-estado-error", color: "text-estado-error" },
} as const;

export type PropsSemaforoPlazo = {
  nivel: NivelSemaforo;
  fechaLimite: string;
  tiempoRestante: string;
  compacto?: boolean;
};

/** Nivel con ícono + fecha límite + tiempo restante. La API los calcula; aquí solo se pintan (D-04). */
export function SemaforoPlazo({ nivel, fechaLimite, tiempoRestante, compacto }: PropsSemaforoPlazo) {
  const { texto, Icono, borde, color } = NIVELES[nivel];
  return (
    <div
      className={cn(
        "flex border-l-4 pl-2 text-sm text-ink",
        borde,
        compacto ? "flex-col" : "flex-row flex-wrap items-center gap-x-2",
      )}
    >
      <span className="inline-flex items-center gap-1 font-bold text-ink">
        <Icono aria-hidden className={cn("size-4 shrink-0", color)} />
        {texto}
      </span>
      <span>{fechaLimite}</span>
      <span className="text-muted">{tiempoRestante}</span>
    </div>
  );
}
