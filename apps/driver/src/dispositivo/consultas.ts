// Registro del teléfono y aceptación de la autorización (D-01, D-05). La API decide (regla 5); cada escritura lleva su
// Idempotency-Key, fija por intento: reintentar el mismo intento no duplica (regla 4).
import type { components } from "@lucg/api-client";
import { useMutation } from "@tanstack/react-query";
import { api } from "../lib";

type Esquemas = components["schemas"];
export type DispositivoIn = Esquemas["DispositivoIn"];

/** Respuesta 4xx/5xx de la API: `codigo` es el `title` del problem+json (p. ej. AUTORIZACION_REQUERIDA). */
export class FalloApi extends Error {
  constructor(
    readonly estado: number,
    readonly codigo: string | null,
    readonly detalle: string | null,
    readonly extra: Record<string, unknown> | null = null,
  ) {
    super(codigo ?? detalle ?? `HTTP ${estado}`);
  }
}

type Respuesta<T> = { data?: T; error?: unknown; response: Response };

function datos<T>(r: Respuesta<T>): T {
  if (r.data === undefined) {
    const { title, detail, extra } = (r.error ?? {}) as { title?: unknown; detail?: unknown; extra?: unknown };
    throw new FalloApi(
      r.response.status,
      typeof title === "string" ? title : null,
      typeof detail === "string" ? detail : null,
      extra && typeof extra === "object" ? (extra as Record<string, unknown>) : null,
    );
  }
  return r.data;
}

const cabecera = (clave: string) => ({ "Idempotency-Key": clave });

/** POST /dispositivos: registra este teléfono con la sesión; el que estuviera activo queda revocado (REEMPLAZADO). */
export function useRegistrarTelefono() {
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ clave, ...body }: DispositivoIn & { clave: string }) =>
      datos(await api.POST("/api/v1/dispositivos", { params: { header: cabecera(clave) }, body })),
  });
}

/** POST /aceptaciones-legales con la versión que el repartidor vio y la hora del teléfono. */
export function useAceptarAutorizacion() {
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ clave, texto_codigo, version, hora }: { clave: string; texto_codigo: string; version: string; hora: string }) =>
      datos(
        await api.POST("/api/v1/aceptaciones-legales", {
          params: { header: cabecera(clave) },
          body: { texto_codigo, version, aceptado_en_dispositivo: hora },
        }),
      ),
  });
}
