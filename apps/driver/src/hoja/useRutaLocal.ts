// Ruta guardada en el teléfono, reactiva (D-07): «Mi hoja» se dibuja siempre desde Dexie, con o sin señal. La descarga
// (cola/ruta.ts) y la cola (cola/eventos.ts, cola/sync.ts) escriben; esta vista solo lee y cambia sola con liveQuery.
import { liveQuery } from "dexie";
import { useEffect, useState } from "react";
import { db, type BultoRuta, type RutaGuardada } from "../db";

export type RutaLocal =
  | { estado: "cargando" }
  | { estado: "error" }
  | { estado: "sin-ruta" }
  | { estado: "con-ruta"; ruta: RutaGuardada; bultos: BultoRuta[]; actualizada: string };

async function leerRutaLocal(): Promise<RutaLocal> {
  const ruta = await db.rutas.orderBy("fecha").last();
  if (!ruta) return { estado: "sin-ruta" };
  const [bultos, ultima] = await Promise.all([db.bultos_ruta.where("fecha").equals(ruta.fecha).toArray(), db.meta.get("ultima_descarga")]);
  // `ultima_descarga` cambia en cada descarga correcta; `descargada_en`, solo cuando cambió la versión de la ruta.
  const actualizada = typeof ultima?.valor === "string" ? ultima.valor : ruta.descargada_en;
  return { estado: "con-ruta", ruta, bultos, actualizada };
}

/** Ruta más reciente guardada, sus bultos y la hora de la última descarga. `intento` vuelve a suscribir tras un error. */
export function useRutaLocal(intento = 0): RutaLocal {
  const [ruta, setRuta] = useState<RutaLocal>({ estado: "cargando" });
  useEffect(() => {
    const sub = liveQuery(leerRutaLocal).subscribe({ next: setRuta, error: () => setRuta({ estado: "error" }) });
    return () => sub.unsubscribe();
  }, [intento]);
  return ruta;
}
