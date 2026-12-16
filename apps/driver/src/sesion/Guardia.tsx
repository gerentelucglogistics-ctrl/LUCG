import { Esqueleto } from "@lucg/ui";
import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useSesion } from "./useSesion";

/**
 * Sin sesión, al ingreso. `sin-red` pasa como `con-sesion` (D-03): sin señal no se expulsa al repartidor. La API vuelve
 * a exigir el permiso en cada ruta (regla 5).
 */
export function Guardia({ children }: { children: ReactNode }) {
  const sesion = useSesion();
  if (sesion.estado === "sin-sesion") return <Navigate to="/ingreso" replace />;
  if (sesion.estado === "cargando") {
    return (
      <div role="status" aria-label="Cargando" className="flex flex-col gap-4 p-4">
        <Esqueleto className="h-14 w-full" />
        <Esqueleto className="h-24 w-full" />
        <Esqueleto className="h-24 w-full" />
      </div>
    );
  }
  return <>{children}</>;
}
