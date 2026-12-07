import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib";
import { errorDe } from "./errores";

// Claves de TanStack Query en un solo sitio: las mutaciones invalidan por aquí.
export const claves = {
  cuentas: ["cuentas", "IMILE"] as const,
  resumen: (cuenta: string) => ["resumen", cuenta] as const,
};

/** Cuentas del conector IMILE; sin el throw `isError` nunca se activaría (openapi-fetch no lanza en 4xx/5xx). */
export function useCuentas() {
  return useQuery({
    queryKey: claves.cuentas,
    queryFn: async () => {
      const r = await api.GET("/api/v1/cuentas", { params: { query: { conector: "IMILE" } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Resumen de seguimiento de una cuenta (indicadores, multa y aviso de datos). */
export function useResumen(cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resumen(cuenta ?? ""),
    enabled: cuenta !== undefined,
    queryFn: async () => {
      const r = await api.GET("/api/v1/seguimiento/resumen", { params: { query: { cuenta_id: cuenta! } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}
