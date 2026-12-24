import { useEffect } from "react";

/**
 * Si la lista se acortó y dejó vacía la página en la que se está, lleva a la última que tiene algo en vez de decir que
 * la lista está vacía. `irA` puede cambiar el estado o la URL.
 */
export function useNoQuedarEnPaginaVacia(
  d: { items: unknown[]; total: number; posicion: number; limite: number } | undefined,
  posicion: number,
  irA: (posicion: number) => void,
) {
  const vacia = d !== undefined && d.posicion === posicion && posicion > 0 && d.items.length === 0;
  const destino = vacia
    ? Math.max(0, Math.min(posicion - d.limite, Math.floor((d.total - 1) / d.limite) * d.limite))
    : null;
  useEffect(() => {
    if (destino !== null) irA(destino);
    // Solo cuando cambia el destino: `irA` se crea en cada render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [destino, posicion]);
}
