import { cn } from "../../lib/utils";
import type { GrupoPanel } from "../../tipos";

// Mapa estático: Tailwind no detecta clases armadas con plantillas. El punto usa el color de texto del grupo.
const BG_GRUPO: Record<GrupoPanel, string> = {
  "por-recibir": "bg-grupo-por-recibir",
  "en-inventario": "bg-grupo-en-inventario",
  asignados: "bg-grupo-asignados",
  "en-ruta": "bg-grupo-en-ruta",
  "con-novedades": "bg-grupo-con-novedades",
  "devueltos-bodega": "bg-grupo-devueltos-bodega",
  "en-devolucion": "bg-grupo-en-devolucion",
  entregados: "bg-grupo-entregados",
  cerrados: "bg-grupo-cerrados",
};

export type EventoLinea = {
  id: string;
  nombre: string;
  fecha: string;
  actor: string;
  custodia?: string;
  codigo: string;
  /** Sin grupo (los eventos de la API no lo traen) el punto es neutro. */
  grupo?: GrupoPanel;
};

/** Lista vertical en el orden recibido (la API entrega el más reciente primero). */
export function LineaEventos({ eventos }: { eventos: EventoLinea[] }) {
  return (
    <ol className="flex flex-col gap-4">
      {eventos.map((e) => (
        <li key={e.id} className="flex gap-3">
          <span aria-hidden className={cn("mt-1.5 size-3 shrink-0 rounded-full", e.grupo ? BG_GRUPO[e.grupo] : "bg-muted")} />
          <div className="flex flex-col">
            <span className="text-base font-bold text-ink">{e.nombre}</span>
            <span className="text-sm text-muted">{e.fecha}</span>
            <span className="text-sm text-ink">
              {e.actor}
              {e.custodia ? ` · ${e.custodia}` : ""}
            </span>
            <span className="text-sm text-muted">{e.codigo}</span>
          </div>
        </li>
      ))}
    </ol>
  );
}
