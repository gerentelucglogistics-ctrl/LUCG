import { FileSpreadsheet } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";
import { cn } from "../../lib/utils";

export type PropsCargaArchivo = {
  alElegir: (archivo: File) => void;
  deshabilitado?: boolean;
  motivoDeshabilitado?: string;
};

/** Zona de carga. Solo entrega el `File`; no lo lee ni valida su contenido (regla 5). */
export function CargaArchivo({ alElegir, deshabilitado, motivoDeshabilitado }: PropsCargaArchivo) {
  const entrada = useRef<HTMLInputElement>(null);
  const [arrastrando, setArrastrando] = useState(false);
  const idMotivo = useId();

  const soltar = (e: DragEvent) => {
    e.preventDefault();
    setArrastrando(false);
    const archivo = e.dataTransfer.files[0];
    if (!deshabilitado && archivo) alElegir(archivo);
  };

  return (
    <div className="flex flex-col gap-2">
      <div
        onDragOver={(e) => {
          e.preventDefault();
          if (!deshabilitado) setArrastrando(true);
        }}
        onDragLeave={() => setArrastrando(false)}
        onDrop={soltar}
        className={cn(
          "flex h-40 flex-col items-center justify-center gap-3 rounded-tarjeta border-2 border-dashed px-4 text-center",
          arrastrando ? "border-navy-900 bg-navy-50" : "border-borde-campo bg-white",
          deshabilitado && "opacity-50",
        )}
      >
        <FileSpreadsheet aria-hidden className="size-6 text-navy-900" />
        <p className="text-base text-ink">Arrastra aquí el archivo de IMILE (.xlsx) o selecciónalo</p>
        <input
          ref={entrada}
          type="file"
          accept=".xlsx"
          className="sr-only"
          tabIndex={-1}
          aria-label="Archivo de IMILE"
          disabled={deshabilitado}
          onChange={(e) => {
            const archivo = e.target.files?.[0];
            if (archivo) alElegir(archivo);
            e.target.value = "";
          }}
        />
        <button
          type="button"
          disabled={deshabilitado}
          aria-describedby={deshabilitado && motivoDeshabilitado ? idMotivo : undefined}
          onClick={() => entrada.current?.click()}
          className="inline-flex h-tactil items-center justify-center rounded-control border border-borde-campo bg-white px-4 text-sm font-bold text-navy-900 hover:bg-navy-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco disabled:cursor-not-allowed disabled:opacity-50"
        >
          Seleccionar archivo
        </button>
      </div>
      {deshabilitado && motivoDeshabilitado ? (
        <p id={idMotivo} className="text-sm text-ink">
          {motivoDeshabilitado}
        </p>
      ) : null}
    </div>
  );
}
