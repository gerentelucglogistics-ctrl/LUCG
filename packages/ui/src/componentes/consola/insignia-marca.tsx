import { Flag } from "lucide-react";

/** Marca de control de calidad o transversal («Entrega urgente», «PQR»). El texto viene en los datos. */
export function InsigniaMarca({ texto }: { texto: string }) {
  return (
    <span className="inline-flex items-center gap-1 rounded-control border border-line bg-white px-2 py-0.5 text-sm text-ink">
      <Flag aria-hidden className="size-4 shrink-0 text-estado-alerta" />
      {texto}
    </span>
  );
}
