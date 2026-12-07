import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { useCuentas } from "./consultas";

/**
 * Cuenta IMILE de trabajo: `?cuenta=` de la URL o, si falta, la primera con contrato vigente (D-01.3).
 * La URL es manipulable, pero la web no autoriza nada: la API exige coordinador y la RLS filtra (T-01.5-13).
 */
export function useCuenta() {
  const [params, setParams] = useSearchParams();
  const cuentas = useCuentas();
  const enUrl = params.get("cuenta");
  const lista = cuentas.data;
  const porDefecto = lista?.find((c) => c.contrato_vigente) ?? lista?.[0];

  useEffect(() => {
    if (enUrl || !porDefecto) return;
    const siguiente = new URLSearchParams(params);
    siguiente.set("cuenta", porDefecto.id);
    setParams(siguiente, { replace: true });
  }, [enUrl, porDefecto, params, setParams]);

  const cuentaId = enUrl ?? porDefecto?.id;

  /** Cambia `?cuenta=` sin recargar, conserva el resto de la URL y vuelve a la primera página. */
  function elegir(id: string) {
    const siguiente = new URLSearchParams(params);
    siguiente.set("cuenta", id);
    siguiente.delete("posicion");
    setParams(siguiente);
  }

  return { cuentaId, cuenta: lista?.find((c) => c.id === cuentaId), cuentas, elegir };
}
