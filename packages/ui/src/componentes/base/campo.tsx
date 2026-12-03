import { useId } from "react";
import type * as React from "react";
import { cn } from "../../lib/utils";
import { CampoEnvoltorio, claseControl, idsDescripcion, type TamanoCampo } from "./campo-base";

export type PropsCampo = Omit<React.ComponentProps<"input">, "size"> & {
  etiqueta: string;
  ayuda?: string;
  error?: string;
  tamano?: TamanoCampo;
};

export function Campo({ etiqueta, ayuda, error, tamano = "consola", className, id, ...props }: PropsCampo) {
  const generado = useId();
  const idCampo = id ?? generado;
  return (
    <CampoEnvoltorio id={idCampo} etiqueta={etiqueta} ayuda={ayuda} error={error}>
      <input
        id={idCampo}
        aria-invalid={error ? true : undefined}
        aria-describedby={idsDescripcion(idCampo, ayuda, error)}
        className={cn(claseControl(tamano, Boolean(error)), className)}
        {...props}
      />
    </CampoEnvoltorio>
  );
}
