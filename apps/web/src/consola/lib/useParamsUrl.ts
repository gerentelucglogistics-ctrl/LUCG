import { useSearchParams } from "react-router-dom";

/**
 * Parámetros de la URL de una pantalla de lista: los filtros y la página viven aquí y viajan como query a la API (regla 5).
 * `poner` cambia varios a la vez (`null` o texto vacío los quita) sin apilar historial.
 */
export function useParamsUrl() {
  const [params, setParams] = useSearchParams();

  function poner(cambios: Record<string, string | null>) {
    const siguiente = new URLSearchParams(params);
    for (const [clave, valor] of Object.entries(cambios)) {
      if (valor === null || valor === "") siguiente.delete(clave);
      else siguiente.set(clave, valor);
    }
    setParams(siguiente, { replace: true });
  }

  /** Un valor no numérico o negativo de la URL cuenta como la primera página. */
  const pagina = (clave: string) => Math.max(0, Number.parseInt(params.get(clave) ?? "0", 10) || 0);

  const cuenta = params.get("cuenta");
  return {
    params,
    poner,
    pagina,
    posicion: pagina("posicion"),
    /** `?cuenta=...` para los enlaces a otra pantalla, o vacío. */
    conCuenta: cuenta ? `?cuenta=${cuenta}` : "",
    /** Enlace a otra pantalla con sus filtros, sin perder la cuenta del encabezado. */
    enlace: (ruta: string, filtros: Record<string, string>) =>
      `${ruta}?${new URLSearchParams({ ...(cuenta ? { cuenta } : {}), ...filtros })}`,
  };
}

/** Dónde se ven las tarifas de una cuenta; nula, la general. */
export function useRutaTarifas() {
  const { conCuenta, enlace } = useParamsUrl();
  return (cuentaId: string | null) =>
    cuentaId === null
      ? `/consola/tarifas/general${conCuenta}`
      : enlace(`/consola/cuentas/${cuentaId}`, { pestana: "tarifas" });
}
