import { Aviso, Boton, CargaArchivo, EstadoLista, Tarjeta } from "@lucg/ui";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useSubirImportacion } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { ReporteImportacion } from "./ReporteImportacion";

const SIN_CARGA = "La carga no está disponible sin conexión.";

function tamanoTexto(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function textoFallo(e: unknown): string {
  if (e instanceof ErrorApi && e.detalle) return e.detalle;
  return "No pudimos enviar el archivo. Revisa la conexión e inténtalo de nuevo.";
}

/** Carga de un archivo IMILE (D-01.1): la web solo lo envía; la API detecta el tipo, valida y procesa (regla 5). */
export default function Carga() {
  const enLinea = useEnLinea();
  const [params, setParams] = useSearchParams();
  const { cuentaId, cuentas } = useCuenta();
  const subir = useSubirImportacion();
  const [archivo, setArchivo] = useState<File | null>(null);
  const importacion = params.get("importacion") ?? undefined;

  function cargar() {
    if (!archivo || !cuentaId) return;
    subir.mutate(
      { archivo, cuentaId },
      {
        onSuccess: (creada) => {
          const siguiente = new URLSearchParams(params);
          siguiente.set("importacion", creada.id);
          setParams(siguiente, { replace: true });
          setArchivo(null);
        },
      },
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Carga de archivos IMILE</h1>
        <div className="flex flex-col items-start gap-1 md:items-end">
          <Boton ocupado={subir.isPending} disabled={!archivo || !cuentaId || !enLinea || subir.isPending} onClick={cargar}>
            {subir.isPending ? "Cargando…" : "Cargar"}
          </Boton>
        </div>
      </div>

      <p className="text-sm text-muted">
        Se aceptan dos tipos de archivo de IMILE: Archivo de llegada y Archivo de entregas. Subir el mismo archivo dos
        veces no duplica nada.
      </p>

      {cuentas.isError ? (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar la cuenta IMILE. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void cuentas.refetch()}
        />
      ) : null}
      {cuentas.isSuccess && cuentas.data.length === 0 ? (
        <Aviso tipo="alerta">No hay una cuenta IMILE configurada. Sigue el runbook de arranque para crearla.</Aviso>
      ) : null}

      <CargaArchivo alElegir={setArchivo} deshabilitado={!enLinea} motivoDeshabilitado={SIN_CARGA} />

      {subir.isError ? <Aviso tipo="error">{textoFallo(subir.error)}</Aviso> : null}

      {archivo ? (
        <Tarjeta className="flex flex-col gap-1">
          <p className="text-base font-bold text-ink" data-testid="archivo-nombre">
            {archivo.name}
          </p>
          <p className="text-sm text-muted">{tamanoTexto(archivo.size)}</p>
        </Tarjeta>
      ) : null}

      {importacion ? (
        <Tarjeta>
          <ReporteImportacion id={importacion} />
        </Tarjeta>
      ) : null}
    </div>
  );
}
