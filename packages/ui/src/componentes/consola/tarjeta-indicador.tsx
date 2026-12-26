import type { MouseEvent } from "react";
import { cn } from "../../lib/utils";
import { NIVELES } from "./semaforo-plazo";

export type PropsTarjetaIndicador = {
  etiqueta: string;
  cifra: string;
  detalle?: string;
  href?: string;
  alActivar?: () => void;
  /** Pide atención: borde izquierdo de color e ícono del semáforo junto a la etiqueta. */
  nivel?: "alerta" | "error";
};

const BASE =
  "flex min-h-tactil flex-col gap-1 rounded-tarjeta border border-line bg-white p-4 text-left shadow-tarjeta md:p-6 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/**
 * Tarjeta del tablero. Con `href` es un enlace; con `alActivar`, un botón; si no, un bloque informativo.
 * Con `href` y `alActivar` es un enlace que navega sin recargar y con Ctrl, Cmd, Mayús o botón central deja
 * actuar al navegador.
 */
export function TarjetaIndicador({ etiqueta, cifra, detalle, href, alActivar, nivel }: PropsTarjetaIndicador) {
  const estado = nivel ? NIVELES[nivel] : null;
  const clase = cn(BASE, estado && ["border-l-4", estado.bordeIzquierdo]);
  // Sin esto el lector de pantalla pega las piezas: «Vencidos123 sin asignar».
  const nombre = nivel || (href && alActivar) ? [etiqueta, cifra, detalle].filter(Boolean).join(", ") : undefined;
  const contenido = (
    <>
      <span className="text-sm text-muted">
        {estado ? <estado.Icono aria-hidden className={cn("mr-1 inline size-4", estado.color)} /> : null}
        {etiqueta}
      </span>
      <span className="text-2xl font-bold tabular-nums text-navy-900">{cifra}</span>
      {detalle ? <span className="text-sm text-ink">{detalle}</span> : null}
    </>
  );
  if (href) {
    const alPulsar = alActivar
      ? (e: MouseEvent) => {
          if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
          e.preventDefault();
          alActivar();
        }
      : undefined;
    return (
      <a href={href} onClick={alPulsar} aria-label={nombre} className={cn(clase, "hover:bg-paper")}>
        {contenido}
      </a>
    );
  }
  if (alActivar) {
    return (
      <button type="button" onClick={alActivar} aria-label={nombre} className={cn(clase, "hover:bg-paper")}>
        {contenido}
      </button>
    );
  }
  return <div className={clase}>{contenido}</div>;
}
