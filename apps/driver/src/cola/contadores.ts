// Contadores de la cola local y estado de red para la cabecera de la PWA. Sin dependencias nuevas:
// liveQuery de dexie + useSyncExternalStore (el contador se actualiza solo cuando cambia IndexedDB).
import { liveQuery } from "dexie";
import { useSyncExternalStore } from "react";
import { db } from "../db";

export interface ContadoresCola {
  porSincronizar: number;
  rechazados: number;
  fotosPorSubir: number;
  masAntiguo: string | null;
}

const VACIO: ContadoresCola = { porSincronizar: 0, rechazados: 0, fotosPorSubir: 0, masAntiguo: null };

async function leerContadores(): Promise<ContadoresCola> {
  const [eventos, fotosPorSubir] = await Promise.all([
    db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando", "rechazado").toArray(),
    db.fotos_pendientes.where("estado").equals("pendiente").count(),
  ]);
  const porSincronizar = eventos.filter((e) => e.estado !== "rechazado");
  const rechazados = eventos.length - porSincronizar.length;
  const horas = porSincronizar.map((e) => e.hora_dispositivo).sort();
  return { porSincronizar: porSincronizar.length, rechazados, fotosPorSubir, masAntiguo: horas[0] ?? null };
}

let actual: ContadoresCola = VACIO;
const oyentes = new Set<() => void>();
let suscripcion: { unsubscribe: () => void } | null = null;

function iguales(a: ContadoresCola, b: ContadoresCola): boolean {
  return a.porSincronizar === b.porSincronizar && a.rechazados === b.rechazados && a.fotosPorSubir === b.fotosPorSubir && a.masAntiguo === b.masAntiguo;
}

function suscribir(avisar: () => void): () => void {
  oyentes.add(avisar);
  if (!suscripcion) {
    suscripcion = liveQuery(leerContadores).subscribe({
      next: (nuevo) => {
        if (iguales(actual, nuevo)) return;
        actual = nuevo;
        oyentes.forEach((o) => o());
      },
      error: () => {},
    });
  }
  return () => {
    oyentes.delete(avisar);
    if (oyentes.size === 0) {
      suscripcion?.unsubscribe();
      suscripcion = null;
    }
  };
}

export function useContadoresCola(): ContadoresCola {
  return useSyncExternalStore(suscribir, () => actual, () => VACIO);
}

function suscribirRed(avisar: () => void): () => void {
  window.addEventListener("online", avisar);
  window.addEventListener("offline", avisar);
  return () => {
    window.removeEventListener("online", avisar);
    window.removeEventListener("offline", avisar);
  };
}

/** `navigator.onLine` reactivo. */
export function useEnLinea(): boolean {
  return useSyncExternalStore(suscribirRed, () => navigator.onLine, () => true);
}
