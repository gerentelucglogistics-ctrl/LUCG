import { useEffect } from "react";
import { useSearchParams } from "react-router-dom";
import { useCuentas } from "./consultas";

/**
 * Cuenta aliada de trabajo: `?cuenta=` de la URL si está en la lista de la API; si falta o no está, la primera con
 * contrato vigente (D-10 de 3.5.1). Sin lista no hay cuenta, así no se consulta con un id sin validar; si la lista falla
 * (la bodega recibe 403), vale el de la URL. La web no autoriza nada: la API exige el permiso y la RLS filtra (T-01.5-13).
 */
export function useCuenta() {
  const [params, setParams] = useSearchParams();
  const cuentas = useCuentas();
  const enUrl = params.get("cuenta") || undefined;
  // Los datos se miran antes que el error: un refresco fallido los conserva.
  const lista = cuentas.data;
  const porDefecto = lista?.find((c) => c.contrato_vigente) ?? lista?.[0];
  const presente = lista?.some((c) => c.id === enUrl) ?? false;
  // Un id ausente durante un refresco puede ser una cuenta recién creada: se espera antes de descartarlo.
  const esperando = enUrl !== undefined && !presente && cuentas.isFetching;
  const reemplazo = !presente && !esperando ? porDefecto?.id : undefined;

  useEffect(() => {
    if (reemplazo === undefined) return;
    const siguiente = new URLSearchParams(params);
    siguiente.set("cuenta", reemplazo);
    // La página y el reporte de importación eran de la cuenta descartada.
    if (enUrl !== undefined) for (const clave of ["posicion", "importacion"]) siguiente.delete(clave);
    setParams(siguiente, { replace: true });
  }, [reemplazo, enUrl, params, setParams]);

  const sinLista = lista === undefined && cuentas.isError;
  const cuentaId = presente || sinLista ? enUrl : reemplazo;

  /** La lista ya respondió (o falló): sin `cuentaId`, es que no hay cuenta que elegir. */
  const resuelta = !cuentas.isPending && !esperando;

  /** Cambia `?cuenta=` sin recargar, conserva el resto de la URL y vuelve a la primera página. */
  function elegir(id: string) {
    const siguiente = new URLSearchParams(params);
    siguiente.set("cuenta", id);
    siguiente.delete("posicion");
    setParams(siguiente);
  }

  return { cuentaId, cuenta: lista?.find((c) => c.id === cuentaId), cuentas, resuelta, elegir };
}
