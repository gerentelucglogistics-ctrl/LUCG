// Instalación de la app (D-18, RESEARCH Patrón 8). En iPhone la app de inicio no comparte almacenamiento con Safari
// (Pitfall 2): se instala antes del ingreso. En Android se recomienda con el aviso del navegador (`beforeinstallprompt`),
// que llega una sola vez y muy temprano: se captura en main.tsx antes de montar React.
import { useSyncExternalStore } from "react";
import { db } from "../db";
import { conReintento } from "../cola/almacen";

/** El evento de Chromium (no está en los tipos del DOM). */
interface AvisoInstalacion extends Event {
  prompt(): Promise<unknown>;
}

interface Estado {
  aviso: AvisoInstalacion | null;
  instalada: boolean;
  descartada: boolean;
}

const INICIAL: Estado = { aviso: null, instalada: false, descartada: false };
let estado: Estado = INICIAL;
const oyentes = new Set<() => void>();

function cambiar(parcial: Partial<Estado>): void {
  estado = { ...estado, ...parcial };
  oyentes.forEach((o) => o());
}

/**
 * Guarda el aviso de instalación del navegador (sin dejar que muestre el suyo) y escucha `appinstalled`. Devuelve la
 * función que quita los oyentes y olvida el estado (pruebas).
 */
export function capturarAvisoInstalacion(): () => void {
  const alAviso = (e: Event) => {
    e.preventDefault();
    cambiar({ aviso: e as AvisoInstalacion });
  };
  const alInstalar = () => cambiar({ aviso: null, instalada: true });
  window.addEventListener("beforeinstallprompt", alAviso);
  window.addEventListener("appinstalled", alInstalar);
  return () => {
    window.removeEventListener("beforeinstallprompt", alAviso);
    window.removeEventListener("appinstalled", alInstalar);
    estado = INICIAL;
  };
}

/** iPhone, iPod o iPad (iPadOS se presenta como «MacIntel» con pantalla táctil). */
export function esIOS(): boolean {
  return /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

export function estaInstalada(): boolean {
  if ((navigator as Navigator & { standalone?: boolean }).standalone === true) return true;
  return window.matchMedia?.("(display-mode: standalone)").matches ?? false;
}

export type Plataforma = "ios" | "android" | "otra";

function plataforma(): Plataforma {
  if (esIOS()) return "ios";
  return /Android/.test(navigator.userAgent) ? "android" : "otra";
}

function suscribir(avisar: () => void): () => void {
  oyentes.add(avisar);
  return () => oyentes.delete(avisar);
}

export function useInstalacion() {
  const actual = useSyncExternalStore(suscribir, () => estado, () => INICIAL);
  return {
    plataforma: plataforma(),
    instalada: actual.instalada || estaInstalada(),
    puedeInstalar: actual.aviso !== null,
    descartada: actual.descartada,
    /** Muestra el aviso del navegador; cada evento sirve una sola vez. Debe llamarse desde un toque. */
    instalar: async () => {
      const aviso = estado.aviso;
      if (!aviso) return;
      cambiar({ aviso: null });
      await aviso.prompt().catch(() => undefined);
    },
    descartar: () => cambiar({ descartada: true }),
  };
}

/**
 * Pide almacenamiento persistente y guarda la respuesta en `meta.persistente` (se envía al registrar el teléfono).
 * Safari suele responder false; no bloquea. Si el navegador no tiene `persist()`, no queda valor (null).
 */
export async function registrarPersistencia(): Promise<boolean | null> {
  const storage = navigator.storage as StorageManager | undefined;
  let valor: boolean | null = null;
  if (typeof storage?.persist === "function") valor = await storage.persist().catch(() => false);
  await conReintento(async () => {
    if (valor === null) await db.meta.delete("persistente");
    else await db.meta.put({ clave: "persistente", valor });
  });
  return valor;
}

/** Lo guardado por `registrarPersistencia` (null si no se pudo saber). */
export async function leerPersistencia(): Promise<boolean | null> {
  const fila = await conReintento(() => db.meta.get("persistente"));
  return typeof fila?.valor === "boolean" ? fila.valor : null;
}
