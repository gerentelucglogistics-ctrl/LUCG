import { onlineManager } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

/** Estado de red según TanStack Query: las consultas sin red se pausan en vez de fallar (Pitfall 8). */
export function useEnLinea(): boolean {
  return useSyncExternalStore(
    (alCambiar) => onlineManager.subscribe(alCambiar),
    () => onlineManager.isOnline(),
  );
}
