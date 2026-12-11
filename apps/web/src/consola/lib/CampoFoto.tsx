import { Boton } from "@lucg/ui";
import { Camera } from "lucide-react";
import { useRef } from "react";

/** Foto con la cámara o desde un archivo; quien la usa la comprime al guardar (`subirFotoComprimida`). */
export function CampoFoto({ etiqueta, foto, alElegir }: { etiqueta: string; foto: File | null; alElegir: (f: File) => void }) {
  const entrada = useRef<HTMLInputElement>(null);
  return (
    <div className="flex flex-col gap-1">
      <span className="text-sm font-bold text-ink">{etiqueta}</span>
      <input
        ref={entrada}
        type="file"
        accept="image/*"
        className="sr-only"
        tabIndex={-1}
        aria-label={etiqueta}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) alElegir(f);
          e.target.value = "";
        }}
      />
      <div className="flex items-center gap-3">
        <Boton variante="secundario" onClick={() => entrada.current?.click()}>
          <Camera className="size-4" aria-hidden="true" />
          {foto ? "Cambiar foto" : "Tomar o elegir foto"}
        </Boton>
        {foto ? <span className="text-sm text-ink">{foto.name}</span> : null}
      </div>
    </div>
  );
}
