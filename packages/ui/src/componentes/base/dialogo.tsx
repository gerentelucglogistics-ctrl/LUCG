import { Dialog } from "radix-ui";
import { useRef, type ReactNode } from "react";
import { cn } from "../../lib/utils";

export const claseSuperposicion =
  "fixed inset-0 z-50 bg-navy-950/60 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 duration-150";

// Altura tope y desplazamiento propio: en pantallas bajas (720 px) un formulario largo no deja el pie fuera de la vista.
export const claseContenido =
  "fixed top-1/2 left-1/2 z-50 flex max-h-[calc(100dvh-2rem)] w-[calc(100%-2rem)] max-w-[480px] overflow-y-auto -translate-x-1/2 -translate-y-1/2 flex-col gap-4 rounded-tarjeta bg-white p-6 shadow-dialogo data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 duration-150 motion-reduce:animate-none";

export const claseTitulo = "font-display text-xl font-bold text-navy-900";

/** Pie de diálogo: secundario a la izquierda y principal a la derecha; `apilado` (PWA) los pone en columna con el principal abajo. */
export function clasePie(apilado?: boolean) {
  return cn("flex gap-3", apilado ? "flex-col" : "flex-row justify-between");
}

/**
 * Los diálogos son controlados (sin Trigger de Radix), así que Radix no sabe a quién devolver el foco.
 * Se guarda el elemento enfocado al abrir y se restaura al cerrar (WCAG 2.4.3).
 */
export function useDevolverFoco() {
  const previo = useRef<HTMLElement | null>(null);
  return {
    onOpenAutoFocus: () => {
      previo.current = document.activeElement as HTMLElement | null;
    },
    onCloseAutoFocus: (e: Event) => {
      e.preventDefault();
      previo.current?.focus();
    },
  };
}

export type PropsDialogo = {
  abierto: boolean;
  alCambiarAbierto: (abierto: boolean) => void;
  titulo: string;
  descripcion?: string;
  children?: ReactNode;
  pie: ReactNode;
  apilado?: boolean;
};

export function Dialogo({ abierto, alCambiarAbierto, titulo, descripcion, children, pie, apilado }: PropsDialogo) {
  const foco = useDevolverFoco();
  return (
    <Dialog.Root open={abierto} onOpenChange={alCambiarAbierto}>
      <Dialog.Portal>
        <Dialog.Overlay className={claseSuperposicion} />
        <Dialog.Content className={claseContenido} {...foco} {...(descripcion ? {} : { "aria-describedby": undefined })}>
          <Dialog.Title className={claseTitulo}>{titulo}</Dialog.Title>
          {descripcion ? (
            <Dialog.Description className="text-base text-ink">{descripcion}</Dialog.Description>
          ) : null}
          {children}
          <div className={clasePie(apilado)}>{pie}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
