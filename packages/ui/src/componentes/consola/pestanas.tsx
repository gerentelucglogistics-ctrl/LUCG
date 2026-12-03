import { Tabs } from "radix-ui";
import type { ReactNode } from "react";

export type PropsPestanas = {
  pestanas: { valor: string; titulo: string; contenido: ReactNode }[];
  valor: string;
  alCambiar: (valor: string) => void;
};

/** Pestañas de 44 px; la activa lleva borde inferior de 2 px navy-900 y texto en negrita (sin acento). */
export function Pestanas({ pestanas, valor, alCambiar }: PropsPestanas) {
  return (
    <Tabs.Root value={valor} onValueChange={alCambiar}>
      <Tabs.List className="flex gap-4 border-b border-line">
        {pestanas.map((p) => (
          <Tabs.Trigger
            key={p.valor}
            value={p.valor}
            className="-mb-px inline-flex h-tactil items-center border-b-2 border-transparent px-1 text-sm text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco data-[state=active]:border-navy-900 data-[state=active]:font-bold data-[state=active]:text-navy-900"
          >
            {p.titulo}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      {pestanas.map((p) => (
        <Tabs.Content key={p.valor} value={p.valor} className="pt-4">
          {p.contenido}
        </Tabs.Content>
      ))}
    </Tabs.Root>
  );
}
