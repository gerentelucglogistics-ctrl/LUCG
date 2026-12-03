import { cn } from "../../lib/utils";
import type { GrupoPanel } from "../../tipos";

// Mapa estático (Tailwind no detecta clases armadas con plantillas). El grupo lo calcula la API (D-04).
const CLASES_GRUPO: Record<GrupoPanel, string> = {
  "por-recibir": "bg-grupo-por-recibir-fondo text-grupo-por-recibir",
  "en-inventario": "bg-grupo-en-inventario-fondo text-grupo-en-inventario",
  asignados: "bg-grupo-asignados-fondo text-grupo-asignados",
  "en-ruta": "bg-grupo-en-ruta-fondo text-grupo-en-ruta",
  "con-novedades": "bg-grupo-con-novedades-fondo text-grupo-con-novedades",
  "devueltos-bodega": "bg-grupo-devueltos-bodega-fondo text-grupo-devueltos-bodega",
  "en-devolucion": "bg-grupo-en-devolucion-fondo text-grupo-en-devolucion",
  entregados: "bg-grupo-entregados-fondo text-grupo-entregados",
  cerrados: "bg-grupo-cerrados-fondo text-grupo-cerrados",
};

export function InsigniaEstado({ nombre, grupo }: { nombre: string; grupo: GrupoPanel }) {
  return (
    <span
      className={cn("inline-flex h-6 items-center rounded-full px-2 text-sm font-bold", CLASES_GRUPO[grupo])}
    >
      {nombre}
    </span>
  );
}
