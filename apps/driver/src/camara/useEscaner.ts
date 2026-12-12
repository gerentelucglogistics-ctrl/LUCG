// Cámara de escaneo de una pantalla (Recepción, Cierre de ruta). La cámara se abre en la misma pantalla y no se
// navega con ella abierta (Pitfall 5): `detener` se llama antes de navegar.
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { iniciarEscaneo, precargarEscaner } from "../cola/escaner";

export type EstadoCamara = "ok" | "error" | "sin-permiso";
type AlLeer = (r: { texto: string; ms: number }) => void;

export function useEscaner(video: RefObject<HTMLVideoElement | null>, activo: boolean, alLeer: AlLeer) {
  const detenerCamara = useRef<(() => void) | null>(null);
  const alLeerRef = useRef(alLeer);
  const [camara, setCamara] = useState<EstadoCamara>("ok");
  const [intento, setIntento] = useState(0);
  // Al cerrar y volver a abrir la cámara, el error de la apertura anterior ya no vale: se ajusta al renderizar.
  const [activoVisto, setActivoVisto] = useState(activo);
  if (activo !== activoVisto) {
    setActivoVisto(activo);
    if (activo) setCamara("ok");
  }

  useEffect(() => {
    alLeerRef.current = alLeer;
  });

  useEffect(() => {
    // Si falla, iniciarEscaneo lo vuelve a intentar y muestra el aviso de cámara.
    void precargarEscaner().catch(() => {});
  }, []);

  const detener = useCallback(() => {
    detenerCamara.current?.();
    detenerCamara.current = null;
  }, []);

  useEffect(() => {
    if (!activo || !video.current) return;
    let cancelado = false;
    iniciarEscaneo(video.current, (r) => alLeerRef.current(r)).then(
      (fn) => {
        if (cancelado) fn();
        else detenerCamara.current = fn;
      },
      (e: unknown) => {
        if (!cancelado) setCamara(e instanceof DOMException && e.name === "NotAllowedError" ? "sin-permiso" : "error");
      },
    );
    return () => {
      cancelado = true;
      detener();
    };
  }, [activo, intento, video, detener]);

  const reintentar = useCallback(() => {
    setCamara("ok");
    setIntento((n) => n + 1);
  }, []);

  return { camara, reintentar, detener };
}
