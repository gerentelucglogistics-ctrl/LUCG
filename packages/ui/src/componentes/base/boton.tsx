import { cva, type VariantProps } from "class-variance-authority";
import { Loader2 } from "lucide-react";
import { Slot } from "radix-ui";
import type * as React from "react";
import { cn } from "../../lib/utils";

export const variantesBoton = cva(
  "inline-flex items-center justify-center gap-2 rounded-control focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco disabled:cursor-not-allowed disabled:opacity-50",
  {
    variants: {
      variante: {
        principal: "bg-brand-700 text-white hover:bg-brand-800",
        secundario: "border border-borde-campo bg-white text-navy-900 hover:bg-navy-50",
        fantasma: "text-navy-900 hover:bg-navy-50",
        peligro: "bg-estado-error text-white hover:bg-estado-error/90",
      },
      tamano: {
        consola: "h-tactil px-4 text-sm font-bold",
        pwa: "h-tactil-pwa px-4 text-base font-bold",
        "pwa-principal": "h-tactil-pwa w-full px-4 text-xl font-bold",
        "icono-consola": "size-tactil",
        "icono-pwa": "size-tactil-pwa",
      },
    },
    defaultVariants: { variante: "principal", tamano: "consola" },
  },
);

export type PropsBoton = React.ComponentProps<"button"> &
  VariantProps<typeof variantesBoton> & {
    ocupado?: boolean;
    asChild?: boolean;
  };

export function Boton({
  className,
  variante,
  tamano,
  ocupado = false,
  asChild = false,
  children,
  disabled,
  ...props
}: PropsBoton) {
  const esIcono = tamano === "icono-consola" || tamano === "icono-pwa";
  if (esIcono && process.env.NODE_ENV !== "production" && !props["aria-label"] && !props["aria-labelledby"]) {
    throw new Error("Boton de ícono: aria-label es obligatorio");
  }
  const clases = cn(variantesBoton({ variante, tamano }), className);
  if (asChild) {
    return (
      <Slot.Root className={clases} {...props}>
        {children}
      </Slot.Root>
    );
  }
  return (
    <button type="button" className={clases} disabled={disabled || ocupado} aria-busy={ocupado || undefined} {...props}>
      {ocupado ? <Loader2 className="size-4 animate-spin motion-reduce:animate-none" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}
