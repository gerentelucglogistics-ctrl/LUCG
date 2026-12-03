import { Check } from "lucide-react";
import { Checkbox } from "radix-ui";
import { useId } from "react";
import { cn } from "../../lib/utils";

export type PropsCasilla = {
  etiqueta: string;
  marcada: boolean;
  alCambiar: (marcada: boolean) => void;
  tamano?: "consola" | "pwa";
  disabled?: boolean;
};

export function Casilla({ etiqueta, marcada, alCambiar, tamano = "consola", disabled }: PropsCasilla) {
  const id = useId();
  return (
    <div className={cn("flex items-center gap-3", tamano === "pwa" ? "min-h-tactil-pwa" : "min-h-tactil")}>
      <Checkbox.Root
        id={id}
        checked={marcada}
        disabled={disabled}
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
}
