import type { ReactNode } from "react";
import { InstalarIOS, TarjetaInstalar } from "./Instalar";
import { useInstalacion } from "./useInstalacion";

/**
 * D-18: iPhone sin instalar → pantalla de instalación (bloquea el ingreso). Android sin instalar → tarjeta encima de
 * la pantalla, que se puede descartar. Otros navegadores solo ven la tarjeta si ofrecen instalar.
 */
export function CompuertaInstalacion({ children }: { children: ReactNode }) {
  const { plataforma, instalada, puedeInstalar, descartada, instalar, descartar } = useInstalacion();
  if (instalada) return <>{children}</>;
  if (plataforma === "ios") return <InstalarIOS />;
  if (descartada || (plataforma === "otra" && !puedeInstalar)) return <>{children}</>;
  return (
    <>
      <div className="bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))] pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]">
        <TarjetaInstalar puedeInstalar={puedeInstalar} alInstalar={() => void instalar()} alDescartar={descartar} />
      </div>
      {children}
    </>
  );
}
