import { CircleAlert, CircleCheck } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

export type ItemVerificacion = {
  clave: string;
  texto: string;
  cumplido: boolean;
  /** Un ítem pendiente que bloquea se marca con texto, no solo con color. */
  bloquea: boolean;
  detalle?: ReactNode;
};

export type PropsListaVerificacion = {
  items: ItemVerificacion[];
  /** Nombre accesible de la lista. */
  etiqueta?: string;
  /** Marca del pendiente que bloquea. */
  textoBloqueo?: string;
};

/** Lista de verificación previa (D-02 de 0.3): icono más texto «Cumplido:»/«Pendiente:» para lectores de pantalla. */
export function ListaVerificacion({
  items,
  etiqueta = "Verificación previa",
  textoBloqueo = "Bloquea el cierre",
}: PropsListaVerificacion) {
  return (
    <ul aria-label={etiqueta} className="flex flex-col gap-3">
      {items.map((item) => {
        const Icono = item.cumplido ? CircleCheck : CircleAlert;
        return (
          <li key={item.clave} className="flex items-start gap-3 text-base text-ink">
            <Icono
              className={cn("mt-0.5 size-5 shrink-0", item.cumplido ? "text-estado-ok" : "text-estado-alerta")}
              aria-hidden="true"
            />
            <div className="flex flex-col gap-1">
              <span>
                <span className="sr-only">{item.cumplido ? "Cumplido: " : "Pendiente: "}</span>
                {item.texto}
                {!item.cumplido && item.bloquea ? (
                  <span className="ml-2 inline-flex h-6 items-center rounded-full bg-estado-error-fondo px-2 text-sm font-bold text-ink">
                    {textoBloqueo}
                  </span>
                ) : null}
              </span>
              {item.detalle ? <div className="text-sm text-ink">{item.detalle}</div> : null}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
