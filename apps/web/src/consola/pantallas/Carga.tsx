import { Aviso, Boton, CargaArchivo, Tarjeta } from "@lucg/ui";
import { useState } from "react";
import { EstadoCuentas } from "../lib/ConConector";
import { SinConector } from "../lib/componentes";
import { esCuentaSinConector } from "../lib/conector";
import { useSubirImportacion } from "../lib/consultas";
import { textoFallo } from "../lib/textos";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { ReporteImportacion } from "./ReporteImportacion";

const SIN_CARGA = "La carga no está disponible sin conexión.";

function tamanoTexto(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

const FALLO_ENVIO = "No pudimos enviar el archivo. Revisa la conexión e inténtalo de nuevo.";

/**
 * Carga de un archivo IMILE (D-01.1): la web solo lo envía; la API detecta el tipo, valida y procesa (regla 5). La pantalla
 * es de una cuenta: si cambia, también sola porque la desactivaron, el archivo elegido se descarta y no va a parar a otra.
 */
export default function Carga() {
  const { cuentaId } = useCuenta();
  if (cuentaId === undefined) return <EstadoCuentas />;
  return <CargaDeCuenta key={cuentaId} cuentaId={cuentaId} />;
}

function CargaDeCuenta({ cuentaId }: { cuentaId: string }) {
  const enLinea = useEnLinea();
  const { params, poner } = useParamsUrl();
  const subir = useSubirImportacion();
  const [archivo, setArchivo] = useState<File | null>(null);
  const importacion = params.get("importacion") ?? undefined;

  function cargar() {
    if (!archivo) return;
    subir.mutate(
      { archivo, cuentaId },
      {
        onSuccess: (creada) => {
          poner({ importacion: creada.id });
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
          <Boton ocupado={subir.isPending} disabled={!archivo || !enLinea || subir.isPending} onClick={cargar}>
            {subir.isPending ? "Cargando…" : "Cargar"}
          </Boton>
        </div>
      </div>

      <p className="text-sm text-muted">
        Se aceptan dos tipos de archivo de IMILE: Archivo de llegada y Archivo de entregas. Subir el mismo archivo dos
        veces no duplica nada.
      </p>

      <CargaArchivo alElegir={setArchivo} deshabilitado={!enLinea} motivoDeshabilitado={SIN_CARGA} />

      {subir.isError ? (
        esCuentaSinConector(subir.error) ? (
          <SinConector />
        ) : (
          <Aviso tipo="error">{textoFallo(subir.error, FALLO_ENVIO)}</Aviso>
        )
      ) : null}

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
