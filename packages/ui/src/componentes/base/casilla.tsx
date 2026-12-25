import { Check } from "lucide-react";
import { Checkbox } from "radix-ui";
import { useId } from "react";
import { cn } from "../../lib/utils";
import { idsDescripcion, MensajeError } from "./campo-base";

export type PropsCasilla = {
  etiqueta: string;
  marcada: boolean;
  alCambiar: (marcada: boolean) => void;
  tamano?: "consola" | "pwa";
  disabled?: boolean;
  /** Texto bajo la casilla, asociado a ella para el lector de pantalla. */
  ayuda?: string;
  error?: string;
};

export function Casilla({ etiqueta, marcada, alCambiar, tamano = "consola", disabled, ayuda, error }: PropsCasilla) {
  const id = useId();
  const fila = (
    <div className={cn("flex items-center gap-3", tamano === "pwa" ? "min-h-tactil-pwa" : "min-h-tactil")}>
      <Checkbox.Root
        id={id}
        checked={marcada}
        disabled={disabled}
        aria-invalid={error ? true : undefined}
        aria-describedby={idsDescripcion(id, ayuda, error)}
        onCheckedChange={(v) => alCambiar(v === true)}
        className="flex size-6 shrink-0 items-center justify-center rounded border border-borde-campo bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco data-[state=checked]:border-brand-700 data-[state=checked]:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
      >
        <Checkbox.Indicator>
          <Check className="size-4 text-white" aria-hidden="true" />
        </Checkbox.Indicator>
      </Checkbox.Root>
      <label htmlFor={id} className="flex-1 cursor-pointer py-2 text-base text-ink">
        {etiqueta}
      </label>
    </div>
  );
  if (!ayuda && !error) return fila;
  return (
    <div className="flex flex-col gap-1">
      {fila}
      {ayuda ? (
        <p id={`${id}-ayuda`} className="text-sm text-muted">
          {ayuda}
        </p>
      ) : null}
      {error ? <MensajeError id={`${id}-error`}>{error}</MensajeError> : null}
    </div>
  );
}
