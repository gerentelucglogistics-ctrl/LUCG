// Contadores de la cola local y estado de red para la cabecera de la PWA (D-17). Sin dependencias nuevas:
// liveQuery de dexie + useSyncExternalStore (el contador se actualiza solo cuando cambia IndexedDB).
import { liveQuery } from "dexie";
import { useSyncExternalStore } from "react";
import { db } from "../db";

export interface ContadoresCola {
  /** Del usuario de la sesión: pendiente + enviando. */
  porSincronizar: number;
  rechazados: number;
  rechazadosNoVistos: number;
  /** Por subir o rechazados sin ver de otro usuario en este teléfono: no se suben ni se borran con esta sesión (D-04). */
  deOtroUsuario: number;
  /** Fotos y firmas de otro usuario por subir o rechazadas sin ver: esperan a su dueño (WR-05). */
  fotosDeOtroUsuario: number;
  /** hora_dispositivo del pendiente más viejo del usuario de la sesión. */
  masAntiguo: string | null;
  alertaDosHoras: boolean;
  /** Fotos y firmas del usuario de la sesión que siguen en el teléfono: «N fotos por subir» (Pitfall 8). */
  fotos: number;
  /** Fotos y firmas del usuario de la sesión que el servidor no aceptó y él aún no vio (WR-04): van en «No se pudo subir». */
  fotosRechazadas: number;
}

export const DOS_HORAS_MS = 2 * 60 * 60 * 1000;
const RELOJ_MS = 60_000;

const VACIO: ContadoresCola = {
  porSincronizar: 0,
  rechazados: 0,
  rechazadosNoVistos: 0,
  deOtroUsuario: 0,
  fotosDeOtroUsuario: 0,
  masAntiguo: null,
  alertaDosHoras: false,
  fotos: 0,
  fotosRechazadas: 0,
};

const conAlerta = (masAntiguo: string | null, ahora: number) => masAntiguo !== null && ahora - Date.parse(masAntiguo) > DOS_HORAS_MS;

export async function leerContadores(ahora: number = Date.now()): Promise<ContadoresCola> {
  const usuario = await db.meta.get("usuario_id");
  // Se cuentan con cursor (sin juntar los bytes de todas las fotos en memoria).
  const fotosEn = (estado: "pendiente" | "rechazada") =>
    typeof usuario?.valor === "string" ? db.fotos_pendientes.where("estado").equals(estado).filter((f) => f.usuario_id === usuario.valor).count() : 0;
  const [eventos, fotos, fotosRechazadas, fotosDeOtroUsuario] = await Promise.all([
    db.eventos_pendientes.where("estado").anyOf("pendiente", "enviando", "rechazado").toArray(),
    fotosEn("pendiente"),
    fotosEn("rechazada"),
    db.fotos_pendientes.where("estado").anyOf("pendiente", "rechazada").filter((f) => f.usuario_id !== usuario?.valor).count(),
  ]);
  const propios = eventos.filter((e) => e.usuario_id === usuario?.valor);
  const porSubir = propios.filter((e) => e.estado !== "rechazado");
  const rechazados = propios.filter((e) => e.estado === "rechazado");
  const masAntiguo = porSubir.map((e) => e.hora_dispositivo).sort()[0] ?? null;
  return {
    porSincronizar: porSubir.length,
    rechazados: rechazados.length,
    rechazadosNoVistos: rechazados.filter((e) => !e.visto).length,
    // Por subir o rechazados que su dueño aún no vio (CR-01): esperan a que esa persona ingrese aquí.
    deOtroUsuario: eventos.filter((e) => e.usuario_id !== usuario?.valor && (e.estado !== "rechazado" || !e.visto)).length,
    fotosDeOtroUsuario,
    masAntiguo,
    alertaDosHoras: conAlerta(masAntiguo, ahora),
    fotos,
    fotosRechazadas,
  };
}

let actual: ContadoresCola = VACIO;
const oyentes = new Set<() => void>();
let suscripcion: { unsubscribe: () => void } | null = null;
let reloj: ReturnType<typeof setInterval> | null = null;

const iguales = (a: ContadoresCola, b: ContadoresCola) => (Object.keys(a) as (keyof ContadoresCola)[]).every((k) => a[k] === b[k]);

function publicar(nuevo: ContadoresCola): void {
  if (iguales(actual, nuevo)) return;
  actual = nuevo;
  oyentes.forEach((o) => o());
}

function suscribir(avisar: () => void): () => void {
  oyentes.add(avisar);
  if (!suscripcion) {
    suscripcion = liveQuery(() => leerContadores()).subscribe({ next: publicar, error: () => {} });
    // La alerta de 2 h cambia con el tiempo aunque IndexedDB no cambie.
    reloj = setInterval(() => publicar({ ...actual, alertaDosHoras: conAlerta(actual.masAntiguo, Date.now()) }), RELOJ_MS);
  }
  return () => {
    oyentes.delete(avisar);
    if (oyentes.size === 0) {
      suscripcion?.unsubscribe();
      suscripcion = null;
      if (reloj) clearInterval(reloj);
      reloj = null;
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
