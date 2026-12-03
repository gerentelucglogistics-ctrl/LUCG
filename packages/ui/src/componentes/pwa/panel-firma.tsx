import type { Ref } from "react";
import { Boton } from "../base/boton";

export interface PropsPanelFirma {
  refLienzo: Ref<HTMLCanvasElement>;
  alBorrar: () => void;
  error?: string;
}

/** Lienzo de firma: solo pinta. El trazo de la firma se maneja en apps/driver. */
export function PanelFirma({ refLienzo, alBorrar, error }: PropsPanelFirma) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-base font-medium text-ink">Firma de quien recibe</p>
      <div className="relative">
        <canvas
          ref={refLienzo}
          height={200}
          style={{ touchAction: "none" }}
          className="h-[200px] w-full rounded-control border border-borde-campo bg-white"
        />
        <div aria-hidden="true" className="pointer-events-none absolute inset-x-4 bottom-10 border-b border-line" />
      </div>
      {error ? (
        <p role="alert" className="text-base text-estado-error">
          {error}
        </p>
      ) : null}
      <Boton
        variante="fantasma"
        tamano="pwa"
        onClick={alBorrar}
        className="h-auto min-h-tactil-pwa self-start px-3 font-medium text-ink"
      >
        Borrar firma
      </Boton>
    </div>
  );
}
