import { useId } from "react";
import type * as React from "react";
import { cn } from "../../lib/utils";
import { CampoEnvoltorio, claseControl, idsDescripcion, type TamanoCampo } from "./campo-base";

export type PropsAreaTexto = React.ComponentProps<"textarea"> & {
  etiqueta: string;
  ayuda?: string;
  error?: string;
  tamano?: TamanoCampo;
};

export function AreaTexto({ etiqueta, ayuda, error, tamano = "consola", className, id, ...props }: PropsAreaTexto) {
  const generado = useId();
  const idCampo = id ?? generado;
  return (
    <CampoEnvoltorio id={idCampo} etiqueta={etiqueta} ayuda={ayuda} error={error}>
      <textarea
        id={idCampo}
        aria-invalid={error ? true : undefined}
        aria-describedby={idsDescripcion(idCampo, ayuda, error)}
        className={cn(claseControl(tamano, Boolean(error)), "min-h-24 py-2", className)}
        {...props}
      />
    </CampoEnvoltorio>
  );
}
