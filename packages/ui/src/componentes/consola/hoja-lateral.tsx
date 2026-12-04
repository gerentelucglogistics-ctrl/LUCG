import { X } from "lucide-react";
import { Dialog } from "radix-ui";
import type { ReactNode } from "react";
import { cn } from "../../lib/utils";
import { Boton } from "../base/boton";
import { claseSuperposicion, claseTitulo, useDevolverFoco } from "../base/dialogo";

export type PropsHojaLateral = {
  abierta: boolean;
  alCambiarAbierta: (abierta: boolean) => void;
  titulo: string;
  children?: ReactNode;
};

/** Navegación de la consola debajo de 1024 px: entra desde la izquierda, 280 px de ancho. */
export function HojaLateral({ abierta, alCambiarAbierta, titulo, children }: PropsHojaLateral) {
  const foco = useDevolverFoco();
  return (
    <Dialog.Root open={abierta} onOpenChange={alCambiarAbierta}>
      <Dialog.Portal>
        <Dialog.Overlay className={cn(claseSuperposicion, "motion-reduce:animate-none")} />
        <Dialog.Content
          {...foco}
          aria-describedby={undefined}
          className="fixed inset-y-0 left-0 z-50 flex w-[280px] flex-col gap-4 bg-paper p-4 duration-150 data-[state=closed]:animate-out data-[state=closed]:slide-out-to-left data-[state=open]:animate-in data-[state=open]:slide-in-from-left motion-reduce:animate-none"
        >
          <div className="flex items-center justify-between">
            <Dialog.Title className={claseTitulo}>{titulo}</Dialog.Title>
            <Dialog.Close asChild>
              <Boton variante="fantasma" tamano="icono-consola" aria-label="Cerrar menú">
                <X aria-hidden className="size-5" />
              </Boton>
            </Dialog.Close>
          </div>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
