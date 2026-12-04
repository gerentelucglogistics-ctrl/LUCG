import type { ReactNode } from "react";

export interface PropsBarraAccion {
  /** La única acción principal de la pantalla. */
  children: ReactNode;
  /** Acción secundaria opcional; se pinta encima de la principal. */
  secundaria?: ReactNode;
}

/** Barra inferior fija de la PWA; respeta la zona segura de iOS. */
export function BarraAccion({ children, secundaria }: PropsBarraAccion) {
  return (
    <div className="fixed inset-x-0 bottom-0 flex flex-col gap-3 border-t border-line bg-paper p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
      {secundaria}
      {children}
    </div>
  );
}
