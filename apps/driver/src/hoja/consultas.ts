// Consultas en línea de «Mi hoja» (D-01..D-03 de 3.1). En 3.2 la pantalla se dibuja desde el teléfono; la API solo se
// consulta con un código que no está en la ruta guardada (D-16) y para la transferencia. `useMiHoja` se conserva un ciclo.
// La API decide qué pasa con cada lectura (regla 5); cada escritura lleva su Idempotency-Key (regla 4).
import type { components } from "@lucg/api-client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../lib";

type Esquemas = components["schemas"];
export type MiHojaOut = Esquemas["MiHojaOut"];
export type HojaRepartidor = Esquemas["HojaRepartidorOut"];
export type BultoHoja = Esquemas["BultoHojaOut"];
export type RecepcionOut = Esquemas["RecepcionOut"];
export type ResultadoRepartidor = RecepcionOut["resultado"];

/** La clave y la hora se fijan al leer y se reusan si se reintenta la misma lectura (regla 4). */
export type ConClave = { clave: string; hora: string };

/** Respuesta 4xx/5xx de la API; `detalle` es el texto para el repartidor (problem+json `detail`). */
export class FalloApi extends Error {
  constructor(
    readonly estado: number,
    readonly detalle: string | null,
  ) {
    super(detalle ?? `HTTP ${estado}`);
  }
}

type Respuesta<T> = { data?: T; error?: unknown; response: Response };

function datos<T>(r: Respuesta<T>): T {
  if (r.data === undefined) {
    const detalle = (r.error as { detail?: unknown } | undefined)?.detail;
    throw new FalloApi(r.response.status, typeof detalle === "string" ? detalle : null);
  }
  return r.data;
}

const CLAVE_HOJA = ["mi-hoja"] as const;
const cabecera = (clave: string) => ({ "Idempotency-Key": clave });

/** Un 4xx (sin acceso, sin permiso) no mejora reintentando: se muestra de una vez; la red y los 5xx sí se reintentan. */
export function reintentarConsulta(intentos: number, e: unknown): boolean {
  return !(e instanceof FalloApi && e.estado < 500) && intentos < 3;
}

/** El pedido no llegó a la API (sin red, tiempo agotado): no es una respuesta 4xx/5xx. */
export function esFalloDeRed(e: unknown): boolean {
  return !(e instanceof FalloApi);
}

export function useMiHoja() {
  return useQuery({
    queryKey: CLAVE_HOJA,
    queryFn: async () => datos(await api.GET("/api/v1/hojas-ruta/mia")),
    networkMode: "always",
  });
}

function useEscrituraHoja<V, T>(pedir: (valores: V) => Promise<Respuesta<T>>) {
  const cliente = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: async (valores: V) => datos(await pedir(valores)),
    onSuccess: () => cliente.invalidateQueries({ queryKey: CLAVE_HOJA }),
  });
}

/** Una lectura: si el bulto está por recibir en mi hoja, queda recibido en esta misma llamada (D-02). */
export function useRecibir() {
  return useEscrituraHoja(({ codigo, clave, hora }: { codigo: string } & ConClave) =>
    api.POST("/api/v1/hojas-ruta/mia/recepciones", {
      params: { header: cabecera(clave) },
      body: { codigo, hora_dispositivo: hora },
    }),
  );
}

/** Recibir un bulto que tiene otro repartidor, después de una lectura TRANSFERIBLE (D-03). */
export function useTransferir() {
  return useEscrituraHoja(({ bulto_id, clave, hora }: { bulto_id: string } & ConClave) =>
    api.POST("/api/v1/hojas-ruta/mia/transferencias", {
      params: { header: cabecera(clave) },
      body: { bulto_id, hora_dispositivo: hora },
    }),
  );
}
