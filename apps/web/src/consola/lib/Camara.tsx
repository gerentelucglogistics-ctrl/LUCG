import { Aviso, VisorEscaneo } from "@lucg/ui";
import { useEffect, useRef, useState } from "react";
import { iniciarEscaneo } from "./escaner";

const AYUDA = "Apunta al código del rótulo y mantén el bulto quieto.";

/**
 * Cámara del celular o del portátil: `iniciarEscaneo` ya filtra las repeticiones; se apaga al desmontar. El avance lo
 * arma quien la usa con datos de la API: con `escaneados` y `total` se ve la barra del visor; sin total (p. ej. un
 * conteo, que no sabe cuántos bultos hay) solo el marco y `textoProgreso`.
 */
export function Camara({
  textoProgreso,
  escaneados,
  total,
  alLeer,
}: {
  textoProgreso?: string;
  escaneados?: number;
  total?: number;
  alLeer: (codigo: string) => void;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState(false);
  const alLeerActual = useRef(alLeer);
  useEffect(() => {
    alLeerActual.current = alLeer;
  });
  useEffect(() => {
    const elemento = video.current;
    if (!elemento) return;
    let vivo = true;
    let detener: (() => void) | undefined;
    iniciarEscaneo(elemento, (r) => alLeerActual.current(r.texto)).then(
      (d) => {
        // Si la cámara se cerró mientras abría, se apaga enseguida.
        if (vivo) detener = d;
        else d();
      },
      () => {
        if (vivo) setError(true);
      },
    );
    return () => {
      vivo = false;
      detener?.();
    };
  }, []);
  return (
    <div className="flex max-w-md flex-col gap-2">
      {error ? (
        <Aviso tipo="error">No pudimos abrir la cámara. Revisa el permiso del navegador o usa el lector.</Aviso>
      ) : null}
      {total !== undefined ? (
        <VisorEscaneo
          refVideo={video}
          escaneados={escaneados ?? 0}
          total={total}
          textoProgreso={textoProgreso ?? ""}
          ayuda={AYUDA}
        />
      ) : (
        <div className="flex flex-col gap-3">
          <div className="relative overflow-hidden rounded-control bg-ink">
            <video ref={video} playsInline muted className="aspect-[4/3] w-full object-cover" />
            <div aria-hidden="true" className="pointer-events-none absolute inset-6 rounded-control border-2 border-white" />
          </div>
          <p className="text-base text-ink">{AYUDA}</p>
          {textoProgreso ? <p className="text-base text-ink">{textoProgreso}</p> : null}
        </div>
      )}
    </div>
  );
}
