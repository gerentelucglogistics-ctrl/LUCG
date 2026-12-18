// Guía previa a la cámara (D-11, R45; T-3.3-58, T-3.4-52): el repartidor la confirma antes de la primera foto de la
// entrega o de la novedad. El texto cambia con la pantalla; la regla es la misma: sin rostros ni documentos.
import { Boton } from "@lucg/ui";
import { Camera, ShieldAlert } from "lucide-react";

export const TEXTO_GUIA_FOTOS = "Fotografía el bulto y la puerta. Sin rostros ni documentos.";
/** Novedad (D-02): la fachada o la puerta prueban la visita. */
export const TEXTO_GUIA_NOVEDAD = "Toma la fachada o la puerta, sin rostros ni documentos.";
/** Novedad por bulto dañado: la foto es del bulto. */
export const TEXTO_GUIA_DANO = "Toma el bulto dañado, sin rostros ni documentos.";

/** Panel con la regla de las fotos y el botón que abre la cámara (el `click()` del input va dentro de este toque). */
export function GuiaFotos({ alConfirmar, texto = TEXTO_GUIA_FOTOS }: { alConfirmar: () => void; texto?: string }) {
  return (
    <div role="group" aria-labelledby="guia-fotos-titulo" className="flex flex-col gap-3 rounded-tarjeta border border-line border-l-4 border-l-estado-info bg-paper p-4">
      <p id="guia-fotos-titulo" className="flex items-center gap-2 text-lg font-bold text-ink">
        <ShieldAlert className="size-5 shrink-0 text-estado-info" aria-hidden="true" />
        Antes de la foto
      </p>
      <p className="text-base text-ink">{texto}</p>
      <Boton type="button" tamano="pwa" onClick={alConfirmar}>
        <Camera className="size-5" aria-hidden="true" />
        Entendido, tomar foto
      </Boton>
    </div>
  );
}
