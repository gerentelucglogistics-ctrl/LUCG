import { useEffect, type RefObject } from "react";

/**
 * Lleva el foco a `destino` cuando hay `aviso`, al cerrar un diálogo. Radix devuelve el foco al botón en una tarea
 * posterior al cierre: este va después.
 */
export function useEnfocarTrasDialogo(destino: RefObject<HTMLElement | null>, aviso: string | null) {
  useEffect(() => {
    if (!aviso) return;
    const espera = setTimeout(() => destino.current?.focus(), 0);
    return () => clearTimeout(espera);
  }, [destino, aviso]);
}
