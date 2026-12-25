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
      {/*
        En pantallas angostas los títulos se desplazan en horizontal. `overflow-x` recorta también en vertical: el `p-1`
        (compensado con `-m-1`) y `scroll-px-1` dejan ver el foco, y la línea inferior es un fondo sobre la caja de contenido, no un
        borde, para que el borde activo la tape sin salirse de la lista.
      */}
      <Tabs.List className="-m-1 flex gap-4 overflow-x-auto bg-[linear-gradient(var(--color-line),var(--color-line))] bg-[length:100%_1px] bg-bottom bg-no-repeat bg-origin-content p-1 scroll-px-1">
        {pestanas.map((p) => (
          <Tabs.Trigger
            key={p.valor}
            value={p.valor}
            className="inline-flex h-tactil shrink-0 items-center whitespace-nowrap border-b-2 border-transparent px-1 text-sm text-muted hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco data-[state=active]:border-navy-900 data-[state=active]:font-bold data-[state=active]:text-navy-900"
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
