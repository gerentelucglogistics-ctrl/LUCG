import { FileSpreadsheet, type LucideIcon } from "lucide-react";
import { useId, useRef, useState, type DragEvent } from "react";
import { cn } from "../../lib/utils";
import { Boton } from "../base/boton";

export type PropsCargaArchivo = {
  alElegir: (archivo: File) => void;
  deshabilitado?: boolean;
  motivoDeshabilitado?: string;
  /** Extensiones del selector de archivos (atributo `accept`). Por defecto, el Excel de IMILE. */
  aceptar?: string;
  /** Texto de la zona. */
  texto?: string;
  /** Nombre accesible del campo de archivo. */
  etiquetaArchivo?: string;
  /** Ícono de la zona. */
  icono?: LucideIcon;
};

/** Zona de carga. Solo entrega el `File`; no lo lee ni valida su contenido (regla 5). */
export function CargaArchivo({
  alElegir,
  deshabilitado,
  motivoDeshabilitado,
  aceptar = ".xlsx",
  texto = "Arrastra aquí el archivo de IMILE (.xlsx) o selecciónalo",
  etiquetaArchivo = "Archivo de IMILE",
  icono: Icono = FileSpreadsheet,
}: PropsCargaArchivo) {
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
        <Icono aria-hidden className="size-6 text-navy-900" />
        <p className="text-base text-ink">{texto}</p>
        <input
          ref={entrada}
          type="file"
          accept={aceptar}
          className="sr-only"
          tabIndex={-1}
          aria-label={etiquetaArchivo}
          disabled={deshabilitado}
          onChange={(e) => {
            const archivo = e.target.files?.[0];
            if (archivo) alElegir(archivo);
            e.target.value = "";
          }}
        />
        <Boton
          variante="secundario"
          disabled={deshabilitado}
          aria-describedby={deshabilitado && motivoDeshabilitado ? idMotivo : undefined}
          onClick={() => entrada.current?.click()}
        >
          Seleccionar archivo
        </Boton>
      </div>
      {deshabilitado && motivoDeshabilitado ? (
        <p id={idMotivo} className="text-sm text-ink">
          {motivoDeshabilitado}
        </p>
      ) : null}
    </div>
  );
}
