import { EstadoLista } from "@lucg/ui";
import type { ReactNode } from "react";
import { SinConector, SinPermiso } from "./componentes";
import { usaConectorImile } from "./conector";
import { ErrorApi } from "./errores";
import { SIN_CONEXION } from "./textos";
import { useCuenta } from "./useCuenta";
import { useEnLinea } from "./useEnLinea";

/**
 * Envoltorio de las rutas con conector (D-08 de 3.5.1): la pantalla solo se monta, y por tanto solo pide datos, con una
 * cuenta que usa el conector. Solo presenta: la API rechaza por su cuenta. Los datos se miran antes que el error, para
 * que un refresco fallido no desmonte una pantalla abierta (por eso no usa `EstadoConsulta`).
 */
export function ConConector({ children }: { children: ReactNode }) {
  const enLinea = useEnLinea();
  const { cuenta, cuentas } = useCuenta();

  if (!cuentas.data) {
    if (!enLinea) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (cuentas.isError) {
      if (cuentas.error instanceof ErrorApi && cuentas.error.status === 403) return <SinPermiso />;
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar las cuentas. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void cuentas.refetch()}
        />
      );
    }
    return <EstadoLista estado="cargando" forma="tarjetas" />;
  }
  if (cuentas.data.length === 0) {
    return (
      <EstadoLista
        estado="vacio"
        titulo="No hay cuentas aliadas activas"
        instruccion="Crea la cuenta y su contrato en Administración, en Cuentas."
      />
    );
  }
  if (!cuenta) return <EstadoLista estado="cargando" forma="tarjetas" />;
  if (!usaConectorImile(cuenta)) return <SinConector />;
  return <>{children}</>;
}
