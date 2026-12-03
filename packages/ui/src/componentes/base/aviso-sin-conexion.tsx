import { WifiOff } from "lucide-react";
import type { ReactNode } from "react";

export function AvisoSinConexion({ children }: { children: ReactNode }) {
  return (
    <div
      role="status"
      className="flex items-center gap-3 border-l-4 border-estado-alerta bg-estado-alerta-fondo px-4 py-3 text-base text-ink"
    >
      <WifiOff className="size-5 shrink-0 text-estado-alerta" aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}
