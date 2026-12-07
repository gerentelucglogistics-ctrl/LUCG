import { useQuery } from "@tanstack/react-query";
import { api } from "../../lib";
import { errorDe } from "./errores";

// Claves de TanStack Query en un solo sitio: las mutaciones invalidan por aquí.
export const claves = {
  yo: ["yo"] as const,
  cuentas: ["cuentas", "IMILE"] as const,
  resumen: (cuenta: string) => ["resumen", cuenta] as const,
  resolver: (ref: string, cuenta: string) => ["resolver", cuenta, ref] as const,
  envio: (id: string) => ["envio", id] as const,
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

/** Perfil de la persona con sesión (usuario y contexto que aplica la API). */
export function useYo(habilitada: boolean) {
  return useQuery({
    queryKey: claves.yo,
    enabled: habilitada,
    queryFn: async () => {
      const r = await api.GET("/api/v1/yo");
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Versión de la API (diagnóstico). */
export function useSalud() {
  return useQuery({ queryKey: ["health"], queryFn: async () => (await api.GET("/api/v1/health")).data });
}

/** Resuelve cualquier referencia (guía LUCG, bulto o externa); la API recorta, mide y filtra por cuenta (T-01.5-22/23). */
export function useResolver(ref: string, cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resolver(ref, cuenta ?? ""),
    enabled: ref !== "" && cuenta !== undefined,
    queryFn: async () => {
      const r = await api.GET("/api/v1/envios/resolver", { params: { query: { ref, cuenta_id: cuenta } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Envío con su proyección, bultos, referencias y eventos en el orden de la API. */
export function useEnvio(id: string) {
  return useQuery({
    queryKey: claves.envio(id),
    queryFn: async () => {
      const r = await api.GET("/api/v1/envios/{envio_id}", { params: { path: { envio_id: id } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}
