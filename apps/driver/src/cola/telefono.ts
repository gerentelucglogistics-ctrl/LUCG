// Estado de este teléfono con la sesión actual (D-02, D-17, ADR-030). Se guarda en `meta` para mostrarlo sin red; la
// API decide el estado, el teléfono solo lo guarda (regla 5).
import { liveQuery } from "dexie";
import { useEffect, useState } from "react";
import type { components } from "@lucg/api-client";
import { db } from "../db";
import type { api as ApiReal } from "../lib";
import { conReintento } from "./almacen";

type MiDispositivo = components["schemas"]["MiDispositivoOut"];
/** SIN_ACCESO: la API respondió 403 (el usuario no es repartidor). No se guarda en `meta`: solo vale para esta consulta. */
export type EstadoTelefono = MiDispositivo["estado"] | "SESION_REVOCADA" | "DESCONOCIDO" | "SIN_ACCESO";
export type MotivoRevocacion = MiDispositivo["motivo_revocacion"];
export type Autorizacion = MiDispositivo["autorizacion"];
export interface InfoTelefono {
  estado: EstadoTelefono;
  motivo_revocacion: MotivoRevocacion;
  autorizacion: Autorizacion | null;
}

const DESCONOCIDO: InfoTelefono = { estado: "DESCONOCIDO", motivo_revocacion: null, autorizacion: null };

export async function guardarEstadoTelefono(estado: EstadoTelefono): Promise<void> {
  await conReintento(() => db.meta.put({ clave: "telefono", valor: estado }));
}

/** Lo guardado en `meta` (DESCONOCIDO si nunca se consultó). */
export async function leerTelefono(): Promise<InfoTelefono> {
  const [estado, motivo, autorizacion] = await db.meta.bulkGet(["telefono", "motivo_revocacion", "autorizacion"]);
  return {
    estado: typeof estado?.valor === "string" ? (estado.valor as EstadoTelefono) : "DESCONOCIDO",
    motivo_revocacion: typeof motivo?.valor === "string" ? (motivo.valor as MotivoRevocacion) : null,
    autorizacion: typeof autorizacion?.valor === "object" ? (autorizacion.valor as Autorizacion) : null,
  };
}

/**
 * Pregunta a la API si este teléfono sigue activo con la sesión y guarda la respuesta en `meta`. Sin red o con error
 * no cambia lo guardado y devuelve el estado guardado.
 */
export async function consultarTelefono(api?: typeof ApiReal): Promise<EstadoTelefono> {
  let data: MiDispositivo | undefined;
  let status = 0;
  try {
    const cliente = api ?? (await import("../lib")).api;
    const r = await cliente.GET("/api/v1/dispositivos/mio");
    data = r.data;
    status = r.response?.status ?? 0;
  } catch {
    data = undefined;
  }
  // 403: el usuario de la sesión no tiene acceso a la app de reparto; no es un problema de señal ni del teléfono.
  if (!data && status === 403) return "SIN_ACCESO";
  if (!data) return (await conReintento(leerTelefono)).estado;
  const { estado, motivo_revocacion, autorizacion } = data;
  await conReintento(() =>
    db.transaction("rw", db.meta, async () => {
      await db.meta.put({ clave: "telefono", valor: estado });
      await db.meta.put({ clave: "autorizacion", valor: autorizacion });
      if (motivo_revocacion) await db.meta.put({ clave: "motivo_revocacion", valor: motivo_revocacion });
      else await db.meta.delete("motivo_revocacion");
    }),
  );
  return estado;
}

/** Estado guardado del teléfono, reactivo a cambios en `meta`. */
export function useTelefono(): InfoTelefono {
  const [info, setInfo] = useState<InfoTelefono>(DESCONOCIDO);
  useEffect(() => {
    const sub = liveQuery(leerTelefono).subscribe({ next: setInfo, error: () => {} });
    return () => sub.unsubscribe();
  }, []);
  return info;
}
