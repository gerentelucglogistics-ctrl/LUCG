import { CircleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

export type TamanoCampo = "consola" | "pwa";

export const claseControl = (tamano: TamanoCampo, hayError: boolean) =>
  cn(
    "w-full rounded-control border bg-white px-3 text-base text-ink placeholder:text-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco disabled:cursor-not-allowed disabled:opacity-50",
    tamano === "pwa" ? "min-h-tactil-pwa" : "min-h-tactil",
    hayError ? "border-estado-error" : "border-borde-campo",
  );

type Props = {
  id: string;
  etiqueta: string;
  ayuda?: string;
  error?: string;
  children: ReactNode;
};

/** Envoltorio común de etiqueta, ayuda y error. El control recibe aria-describedby con `idsDescripcion`. */
export function CampoEnvoltorio({ id, etiqueta, ayuda, error, children }: Props) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-bold text-ink">
        {etiqueta}
      </label>
      {children}
      {ayuda ? (
        <p id={`${id}-ayuda`} className="text-sm text-muted">
          {ayuda}
        </p>
      ) : null}
      {error ? <MensajeError id={`${id}-error`}>{error}</MensajeError> : null}
    </div>
  );
}

/** Mensaje de error bajo un control; el control lo referencia con aria-describedby. */
export function MensajeError({ id, children }: { id: string; children: ReactNode }) {
  return (
    <p id={id} className="flex items-center gap-1 text-sm text-estado-error">
      <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
      {children}
    </p>
  );
}

export function idsDescripcion(id: string, ayuda?: string, error?: string): string | undefined {
  const ids = [error ? `${id}-error` : null, ayuda ? `${id}-ayuda` : null].filter(Boolean);
  return ids.length ? ids.join(" ") : undefined;
}
