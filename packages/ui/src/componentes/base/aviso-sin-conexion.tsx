import { WifiOff } from "lucide-react";
import type { ReactNode } from "react";
import { Aviso } from "./aviso";

export function AvisoSinConexion({ children }: { children: ReactNode }) {
  return (
    <Aviso tipo="alerta" icono={WifiOff}>
      {children}
    </Aviso>
  );
}
