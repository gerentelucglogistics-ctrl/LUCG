import { CircleAlert } from "lucide-react";
import { RadioGroup } from "radix-ui";
import { useId } from "react";
import { cn } from "../../lib/utils";

export type OpcionGrupo = { valor: string; texto: string; detalle?: string };

export type PropsGrupoOpciones = {
  etiqueta: string;
  opciones: OpcionGrupo[];
  valor: string;
  alCambiar: (valor: string) => void;
  error?: string;
};

export function GrupoOpciones({ etiqueta, opciones, valor, alCambiar, error }: PropsGrupoOpciones) {
  const id = useId();
  return (
    <div className="flex flex-col gap-2">
      <span id={`${id}-etiqueta`} className="text-sm font-bold text-ink">
        {etiqueta}
      </span>
      <RadioGroup.Root
        value={valor}
        onValueChange={alCambiar}
        aria-labelledby={`${id}-etiqueta`}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : undefined}
        className="flex flex-col gap-2"
      >
        {opciones.map((o) => {
          const idOpcion = `${id}-${o.valor}`;
          const activa = o.valor === valor;
          return (
            <label
              key={o.valor}
              htmlFor={idOpcion}
              className={cn(
                "flex min-h-tactil-pwa cursor-pointer items-center gap-3 rounded-control border bg-white px-3 py-2",
                activa ? "border-brand-700 bg-brand-100" : "border-borde-campo",
              )}
            >
              <RadioGroup.Item
                id={idOpcion}
                value={o.valor}
                className="flex size-6 shrink-0 items-center justify-center rounded-full border border-borde-campo bg-white focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco data-[state=checked]:border-brand-700"
              >
                <RadioGroup.Indicator className="size-3 rounded-full bg-brand-700" />
              </RadioGroup.Item>
              <span className="flex flex-col">
                <span className="text-base text-ink">{o.texto}</span>
                {o.detalle ? <span className="text-sm text-muted">{o.detalle}</span> : null}
              </span>
            </label>
          );
        })}
      </RadioGroup.Root>
      {error ? (
        <p id={`${id}-error`} className="flex items-center gap-1 text-sm text-estado-error">
          <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
          {error}
        </p>
      ) : null}
    </div>
  );
}
