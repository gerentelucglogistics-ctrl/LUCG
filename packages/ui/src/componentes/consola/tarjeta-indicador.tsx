import { cn } from "../../lib/utils";

export type PropsTarjetaIndicador = {
  etiqueta: string;
  cifra: string;
  detalle?: string;
  href?: string;
  alActivar?: () => void;
};

const BASE =
  "flex min-h-tactil flex-col gap-1 rounded-tarjeta border border-line bg-white p-4 text-left shadow-tarjeta md:p-6 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/** Tarjeta del tablero. Con `href` es un enlace; con `alActivar`, un botón; si no, un bloque informativo. */
export function TarjetaIndicador({ etiqueta, cifra, detalle, href, alActivar }: PropsTarjetaIndicador) {
  const contenido = (
    <>
      <span className="text-sm text-muted">{etiqueta}</span>
      <span className="text-2xl font-bold tabular-nums text-navy-900">{cifra}</span>
      {detalle ? <span className="text-sm text-ink">{detalle}</span> : null}
    </>
  );
  if (href) {
    return (
      <a href={href} className={cn(BASE, "hover:bg-paper")}>
        {contenido}
      </a>
    );
  }
  if (alActivar) {
    return (
      <button type="button" onClick={alActivar} className={cn(BASE, "hover:bg-paper")}>
        {contenido}
      </button>
    );
  }
  return <div className={BASE}>{contenido}</div>;
}
