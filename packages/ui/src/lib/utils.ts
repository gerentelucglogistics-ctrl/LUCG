import { clsx, type ClassValue } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

const GRUPOS_PANEL = [
  "por-recibir",
  "en-inventario",
  "asignados",
  "en-ruta",
  "con-novedades",
  "devueltos-bodega",
  "en-devolucion",
  "entregados",
  "cerrados",
];

// tailwind-merge debe conocer los tokens propios de tokens.css; si no, no resuelve conflictos con ellos.
const twMerge = extendTailwindMerge({
  extend: {
    theme: {
      radius: ["control", "tarjeta"],
      shadow: ["tarjeta", "dialogo"],
      spacing: ["tactil", "tactil-pwa"],
      color: ["foco", "borde-campo", ...GRUPOS_PANEL.flatMap((g) => [`grupo-${g}`, `grupo-${g}-fondo`])],
    },
  },
});

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}
