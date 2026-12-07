import { Boton } from "../base/boton";

export type PropsPaginador = {
  total: number;
  /** Índice base 0 del primer elemento de la página (el `posicion` de la API). */
  posicion: number;
  limite: number;
  alCambiar: (posicion: number) => void;
};

/** Anterior/Siguiente con «{desde}–{hasta} de {total}». Los botones miden 44 px (D-02 de 0.3). */
export function Paginador({ total, posicion, limite, alCambiar }: PropsPaginador) {
  const desde = total === 0 ? 0 : posicion + 1;
  const hasta = Math.min(posicion + limite, total);
  return (
    <nav aria-label="Paginación" className="flex items-center justify-between gap-3">
      <span className="text-sm text-muted tabular-nums">
        {desde}–{hasta} de {total}
      </span>
      <div className="flex gap-2">
        <Boton
          variante="secundario"
          className="min-h-tactil"
          disabled={posicion <= 0}
          onClick={() => alCambiar(Math.max(0, posicion - limite))}
        >
          Anterior
        </Boton>
        <Boton
          variante="secundario"
          className="min-h-tactil"
          disabled={posicion + limite >= total}
          onClick={() => alCambiar(posicion + limite)}
        >
          Siguiente
        </Boton>
      </div>
    </nav>
  );
}
