import { Check, ChevronDown } from "lucide-react";
import { Select } from "radix-ui";
import { useId } from "react";
import { cn } from "../../lib/utils";
import { CampoEnvoltorio, claseControl, idsDescripcion, type TamanoCampo } from "./campo-base";

export type OpcionSelector = { valor: string; texto: string };

export type PropsSelector = {
  etiqueta: string;
  opciones: OpcionSelector[];
  valor: string;
  alCambiar: (valor: string) => void;
  tamano?: TamanoCampo;
  ayuda?: string;
  error?: string;
  id?: string;
  disabled?: boolean;
};

export function Selector({
  etiqueta,
  opciones,
  valor,
  alCambiar,
  tamano = "consola",
  ayuda,
  error,
  id,
  disabled,
}: PropsSelector) {
  const generado = useId();
  const idCampo = id ?? generado;
  const alto = tamano === "pwa" ? "min-h-tactil-pwa" : "min-h-tactil";
  return (
    <CampoEnvoltorio id={idCampo} etiqueta={etiqueta} ayuda={ayuda} error={error}>
      <Select.Root value={valor} onValueChange={alCambiar} disabled={disabled}>
        <Select.Trigger
          id={idCampo}
          aria-invalid={error ? true : undefined}
          aria-describedby={idsDescripcion(idCampo, ayuda, error)}
          className={cn(claseControl(tamano, Boolean(error)), "flex items-center justify-between gap-2 text-left")}
        >
          <Select.Value />
          <Select.Icon>
            <ChevronDown className="size-4 text-muted" aria-hidden="true" />
          </Select.Icon>
        </Select.Trigger>
        <Select.Portal>
          <Select.Content
            position="popper"
            sideOffset={4}
            className="z-50 max-h-(--radix-select-content-available-height) min-w-(--radix-select-trigger-width) rounded-control border border-line bg-white shadow-tarjeta"
          >
            <Select.Viewport className="p-1">
              {opciones.map((o) => (
                <Select.Item
                  key={o.valor}
                  value={o.valor}
                  className={cn(
                    "flex cursor-pointer items-center justify-between gap-2 rounded-control px-3 text-base text-ink outline-none data-[highlighted]:bg-navy-50",
                    alto,
                  )}
                >
                  <Select.ItemText>{o.texto}</Select.ItemText>
                  <Select.ItemIndicator>
                    <Check className="size-4" aria-hidden="true" />
                  </Select.ItemIndicator>
                </Select.Item>
              ))}
            </Select.Viewport>
          </Select.Content>
        </Select.Portal>
      </Select.Root>
    </CampoEnvoltorio>
  );
}
