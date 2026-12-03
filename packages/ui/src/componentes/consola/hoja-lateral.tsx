import { X } from "lucide-react";
import { Dialog } from "radix-ui";
import type { ReactNode } from "react";

export type PropsHojaLateral = {
  abierta: boolean;
  alCambiarAbierta: (abierta: boolean) => void;
  titulo: string;
  children?: ReactNode;
};

/** Navegación de la consola debajo de 1024 px: entra desde la izquierda, 280 px de ancho. */
export function HojaLateral({ abierta, alCambiarAbierta, titulo, children }: PropsHojaLateral) {
  return (
    <Dialog.Root open={abierta} onOpenChange={alCambiarAbierta}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-navy-950/60 duration-150 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0 motion-reduce:animate-none" />
        <Dialog.Content
          aria-describedby={undefined}
          className="fixed inset-y-0 left-0 z-50 flex w-[280px] flex-col gap-4 bg-paper p-4 duration-150 data-[state=closed]:animate-out data-[state=closed]:slide-out-to-left data-[state=open]:animate-in data-[state=open]:slide-in-from-left motion-reduce:animate-none"
        >
          <div className="flex items-center justify-between">
            <Dialog.Title className="font-display text-xl font-bold text-navy-900">{titulo}</Dialog.Title>
            <Dialog.Close
              aria-label="Cerrar menú"
              className="inline-flex size-tactil items-center justify-center rounded-control text-navy-900 hover:bg-navy-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco"
            >
              <X aria-hidden className="size-5" />
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
