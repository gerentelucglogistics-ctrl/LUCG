import type { KeyboardEvent, ReactNode } from "react";
import { cn } from "../../lib/utils";

export type ColumnaTabla<T> = {
  clave: string;
  titulo: string;
  numerica?: boolean;
  celda: (fila: T) => ReactNode;
};

export type PropsTabla<T> = {
  columnas: ColumnaTabla<T>[];
  filas: T[];
  claveFila: (fila: T) => string;
  alActivarFila?: (fila: T) => void;
  etiqueta: string;
};

/** Tabla desde 768 px; debajo se muestra una tarjeta por fila (D-06). Filas accionables de 44 px. */
export function Tabla<T>({ columnas, filas, claveFila, alActivarFila, etiqueta }: PropsTabla<T>) {
  const propsActivable = (fila: T) =>
    alActivarFila
      ? {
          tabIndex: 0,
          onClick: () => alActivarFila(fila),
          onKeyDown: (e: KeyboardEvent) => {
            if (e.key === "Enter") alActivarFila(fila);
          },
        }
      : {};
  const claseActivable = alActivarFila
    ? "min-h-tactil cursor-pointer hover:bg-paper focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco"
    : "";

  return (
    <>
      <table className="hidden w-full border-collapse text-sm text-ink md:table">
        <caption className="sr-only">{etiqueta}</caption>
        <thead>
          <tr>
            {columnas.map((c) => (
              <th
                key={c.clave}
                scope="col"
                className={cn("bg-paper px-3 py-3 text-sm font-bold text-muted", c.numerica ? "text-right" : "text-left")}
              >
                {c.titulo}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {filas.map((fila) => (
            <tr key={claveFila(fila)} className={cn("border-b border-line", claseActivable)} {...propsActivable(fila)}>
              {columnas.map((c) => (
                <td key={c.clave} className={cn("px-3 py-2 text-sm text-ink", c.numerica && "text-right tabular-nums")}>
                  {c.celda(fila)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <ul aria-label={etiqueta} className="flex flex-col gap-3 md:hidden">
        {filas.map((fila) => (
          <li
            key={claveFila(fila)}
            className={cn("flex flex-col gap-2 rounded-tarjeta border border-line bg-white p-4", claseActivable)}
            {...propsActivable(fila)}
          >
            {columnas.map((c) => (
              <div key={c.clave} className="flex items-baseline justify-between gap-3 text-sm">
                <span className="text-muted">{c.titulo}</span>
                <span className={cn("min-w-0 break-words text-ink", c.numerica && "tabular-nums")}>{c.celda(fila)}</span>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </>
  );
}
