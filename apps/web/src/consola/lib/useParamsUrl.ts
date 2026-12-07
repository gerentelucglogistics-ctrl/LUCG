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

  const cuenta = params.get("cuenta");
  return {
    params,
    poner,
    /** Un valor no numérico o negativo de la URL cuenta como la primera página. */
    posicion: Math.max(0, Number.parseInt(params.get("posicion") ?? "0", 10) || 0),
    /** `?cuenta=...` para los enlaces a otra pantalla, o vacío. */
    conCuenta: cuenta ? `?cuenta=${cuenta}` : "",
  };
}
