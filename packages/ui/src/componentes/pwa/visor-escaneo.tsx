import type { ReactNode, Ref } from "react";

export interface PropsVisorEscaneo {
  refVideo: Ref<HTMLVideoElement>;
  escaneados: number;
  total: number;
  textoProgreso: string;
  resultado?: ReactNode;
  ayuda?: string;
}

/** Marco del escáner: solo pinta. La cámara y la lectura de códigos viven en apps/driver. */
export function VisorEscaneo({ refVideo, escaneados, total, textoProgreso, resultado, ayuda }: PropsVisorEscaneo) {
  const porcentaje = total > 0 ? Math.min(100, (escaneados / total) * 100) : 0;
  return (
    <div className="flex flex-col gap-3">
      <div className="relative overflow-hidden rounded-control bg-ink">
        <video ref={refVideo} playsInline muted className="aspect-[4/3] w-full object-cover" />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-6 rounded-control border-2 border-white"
        />
      </div>
      {ayuda ? <p className="text-base text-ink">{ayuda}</p> : null}
      <div className="flex flex-col gap-1">
        <p className="text-base font-medium tabular-nums text-ink">
          {escaneados} de {total}
        </p>
        <div
          role="progressbar"
          aria-valuenow={escaneados}
          aria-valuemin={0}
          aria-valuemax={total}
          aria-label={textoProgreso}
          className="h-2 w-full overflow-hidden rounded-full bg-line"
        >
          <div className="h-full bg-brand-700" style={{ width: `${porcentaje}%` }} />
        </div>
        <p className="text-base text-ink">{textoProgreso}</p>
      </div>
      {resultado}
    </div>
  );
}
