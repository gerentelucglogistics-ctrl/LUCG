import { Boton, CargaArchivo } from "@lucg/ui";
import { CircleAlert, FileCheck } from "lucide-react";
import { useId, useRef } from "react";
import { tamanoTexto } from "./formato";
import type { Adjunto } from "./useAdjunto";

// Campo de una foto o un PDF, común al recibo de devolución y a la respuesta de una PQR. El tipo y el tamaño los valida
// la API (T-4.1-51); preparar la foto y subirla una vez es de `useAdjunto`.

type Textos = { titulo: string; textoCarga: string; cambiarArchivo: string };

export function CampoAdjunto({
  adjunto,
  textos,
  textoQuitar,
}: {
  adjunto: Adjunto;
  textos: Textos;
  /** Con él, el adjunto es opcional: se puede quitar y el título va como el de un campo. */
  textoQuitar?: string;
}) {
  const entrada = useRef<HTMLInputElement>(null);
  const idTitulo = useId();
  const idError = useId();
  const { elegida, error, elegir, zona } = adjunto;
  const aceptar = "image/*,application/pdf";
  const Titulo = textoQuitar ? "h3" : "h2";

  return (
    <section
      ref={zona}
      aria-labelledby={idTitulo}
      aria-describedby={error ? idError : undefined}
      className="flex flex-col gap-2"
    >
      <Titulo
        id={idTitulo}
        className={textoQuitar ? "text-sm font-bold text-ink" : "font-display text-xl font-bold text-navy-900"}
      >
        {textos.titulo}
      </Titulo>
      {elegida ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-tarjeta border border-line bg-white p-4">
          <div>
            <p className="text-base font-bold break-all text-ink">{elegida.archivo.name}</p>
            <p className="text-sm text-muted">{tamanoTexto(elegida.archivo.size)}</p>
          </div>
          <input
            ref={entrada}
            type="file"
            accept={aceptar}
            className="sr-only"
            tabIndex={-1}
            aria-label={textos.titulo}
            onChange={(e) => {
              const archivo = e.target.files?.[0];
              if (archivo) elegir(archivo);
              e.target.value = "";
            }}
          />
          <span className="flex flex-wrap gap-2">
            <Boton variante="secundario" onClick={() => entrada.current?.click()}>
              {textos.cambiarArchivo}
            </Boton>
            {textoQuitar ? (
              <Boton variante="fantasma" onClick={adjunto.quitar}>
                {textoQuitar}
              </Boton>
            ) : null}
          </span>
        </div>
      ) : (
        <CargaArchivo
          alElegir={elegir}
          aceptar={aceptar}
          texto={textos.textoCarga}
          etiquetaArchivo={textos.titulo}
          icono={FileCheck}
        />
      )}
      {error ? (
        <p id={idError} role="alert" className="flex items-center gap-1 text-sm text-estado-error">
          <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
          {error}
        </p>
      ) : null}
    </section>
  );
}
