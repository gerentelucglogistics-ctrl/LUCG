import { CircleAlert, CircleCheck, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

export type TipoAviso = "info" | "ok" | "alerta" | "error";

// Mapa estático para que Tailwind detecte todas las clases.
const ESTILOS: Record<TipoAviso, { caja: string; icono: string; Icono: typeof Info }> = {
  info: { caja: "bg-estado-info-fondo border-estado-info", icono: "text-estado-info", Icono: Info },
  ok: { caja: "bg-estado-ok-fondo border-estado-ok", icono: "text-estado-ok", Icono: CircleCheck },
  alerta: { caja: "bg-estado-alerta-fondo border-estado-alerta", icono: "text-estado-alerta", Icono: TriangleAlert },
  error: { caja: "bg-estado-error-fondo border-estado-error", icono: "text-estado-error", Icono: CircleAlert },
};

export type PropsAviso = {
  tipo: TipoAviso;
  children: ReactNode;
  accion?: ReactNode;
  className?: string;
  /** Reemplaza el ícono por defecto del tipo (p. ej. WifiOff en AvisoSinConexion). */
  icono?: typeof Info;
};

export function Aviso({ tipo, children, accion, className, icono: IconoPropio }: PropsAviso) {
  const { caja, icono, Icono: IconoTipo } = ESTILOS[tipo];
  const Icono = IconoPropio ?? IconoTipo;
  return (
    <div
      role={tipo === "error" ? "alert" : "status"}
      className={cn("flex items-start gap-3 border-l-4 p-3 text-base text-ink", caja, className)}
    >
      <Icono className={cn("mt-0.5 size-5 shrink-0", icono)} aria-hidden="true" />
      <div className="flex-1">{children}</div>
      {accion ? <div className="shrink-0">{accion}</div> : null}
    </div>
  );
}
