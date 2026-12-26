import { SemaforoPlazo } from "@lucg/ui";
import type { EstadoPqr, PlazoDePqr } from "./consultas";
import { ESTADO_PQR, NIVEL_VENCIDA, RESULTADO_PLAZO_PQR, textoLimitePqr, textoPlazoPqr } from "./textosPqr";

/** Estado de la PQR con su punto de color; el nombre siempre en texto (nunca solo color). */
export function EstadoPqrInsignia({ estado }: { estado: EstadoPqr }) {
  const { texto, punto } = ESTADO_PQR[estado];
  return (
    <span className="inline-flex items-center gap-2 text-sm font-bold text-ink">
      <span className={`size-2.5 shrink-0 rounded-full ${punto}`} aria-hidden="true" />
      {texto}
    </span>
  );
}

/** Plazo de respuesta tal como lo da la API: abierta, semáforo con días hábiles; cerrada, solo el resultado. */
export function PlazoPqr({ plazo: { vence_en, nivel, habiles, resultado } }: { plazo: PlazoDePqr }) {
  if (resultado !== null) return <span className="text-sm text-ink">{RESULTADO_PLAZO_PQR[resultado]}</span>;
  if (nivel === null || habiles === null) return <>—</>;
  return (
    <SemaforoPlazo
      compacto
      nivel={nivel}
      textoNivel={nivel === "error" ? NIVEL_VENCIDA : undefined}
      fechaLimite={textoLimitePqr(vence_en)}
      tiempoRestante={textoPlazoPqr(habiles, nivel)}
    />
  );
}
