import {
  Aviso,
  Boton,
  CargaArchivo,
  EstadoLista,
  Tabla,
  Tarjeta,
  useEstadoDemo,
  type ColumnaTabla,
} from "@lucg/ui";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { HISTORIAL_IMPORTACIONES, REPORTE_ENTREGAS, REPORTE_LLEGADA } from "../datos/importaciones";
import type { FilaErrorImportacion, RegistroImportacion } from "../datos/tipos";
import { quitarDemo } from "../etiquetas";

const COLUMNAS_ERRORES: ColumnaTabla<FilaErrorImportacion>[] = [
  { clave: "fila", titulo: "Fila", numerica: true, celda: (f) => String(f.fila) },
  { clave: "guia", titulo: "Guía", celda: (f) => f.guia },
  { clave: "motivo", titulo: "Motivo", celda: (f) => f.motivo },
];

const COLUMNAS_HISTORIAL: ColumnaTabla<RegistroImportacion>[] = [
  { clave: "fecha", titulo: "Fecha", celda: (r) => r.fecha_texto },
  { clave: "archivo", titulo: "Archivo", celda: (r) => r.archivo },
  { clave: "tipo", titulo: "Tipo", celda: (r) => r.tipo_texto },
  { clave: "nuevas", titulo: "Nuevas", numerica: true, celda: (r) => String(r.nuevas) },
  { clave: "repetidas", titulo: "Repetidas", numerica: true, celda: (r) => String(r.repetidas) },
  { clave: "con_error", titulo: "Con error", numerica: true, celda: (r) => String(r.con_error) },
];

type Elegido = { nombre: string; tamano: string };

function tamanoTexto(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function CargaImile() {
  const [params, setParams] = useSearchParams();
  const demo = useEstadoDemo();
  const [archivo, setArchivo] = useState<Elegido | null>(null);
  const [importando, setImportando] = useState(false);
  const [importado, setImportado] = useState(false);
  const temporizador = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (temporizador.current) clearTimeout(temporizador.current);
    },
    [],
  );

  // El prototipo no lee el Excel (regla 5, T-00.3-55): solo usa nombre y tamaño. El tipo detectado y el reporte
  // vienen ya calculados; ?archivo=entregas elige el de entregas.
  const reporte = params.get("archivo") === "entregas" ? REPORTE_ENTREGAS : REPORTE_LLEGADA;
  const sinConexion = demo === "sin-conexion";
  const noReconocido = demo === "error" && archivo !== null;

  function elegir(f: File) {
    setArchivo({ nombre: f.name, tamano: tamanoTexto(f.size) });
    setImportado(false);
  }

  function importar() {
    setImportando(true);
    temporizador.current = setTimeout(() => {
      setImportando(false);
      setImportado(true);
    }, 800);
  }

  function historial() {
    if (demo === "cargando") return <EstadoLista estado="cargando" forma="tabla" />;
    if (demo === "vacio") {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Aún no hay importaciones"
          instruccion="Importa el primer archivo de llegada para empezar."
        />
      );
    }
    return (
      <Tabla
        etiqueta="Historial de importaciones"
        columnas={COLUMNAS_HISTORIAL}
        filas={HISTORIAL_IMPORTACIONES}
        claveFila={(r) => r.archivo}
      />
    );
  }

  const cifras: { clave: string; etiqueta: string; valor: number }[] = [
    { clave: "leidas", etiqueta: "Filas leídas", valor: reporte.filas_leidas },
    { clave: "nuevas", etiqueta: "Nuevas", valor: reporte.nuevas },
    { clave: "repetidas", etiqueta: "Repetidas", valor: reporte.repetidas },
    { clave: "con-error", etiqueta: "Con error", valor: reporte.con_error },
    { clave: "fuera-cobertura", etiqueta: "Fuera de cobertura", valor: reporte.fuera_cobertura },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Carga de archivos IMILE</h1>
        <Boton
          ocupado={importando}
          disabled={!archivo || noReconocido || sinConexion || importando}
          onClick={importar}
        >
          {importando ? "Importando…" : "Importar archivo"}
        </Boton>
      </div>
      {sinConexion ? (
        <p className="text-sm text-ink">Importar no está disponible sin conexión.</p>
      ) : null}

      {demo === "error" && archivo ? (
        <Aviso tipo="error">
          Este archivo no parece de IMILE. Debe ser el Excel de llegada o de entregas sin modificar.
        </Aviso>
      ) : null}

      <p className="text-sm text-muted">
        Se aceptan dos tipos de archivo de IMILE: Archivo de llegada y Archivo de entregas.
      </p>

      <CargaArchivo
        alElegir={elegir}
        deshabilitado={sinConexion}
        motivoDeshabilitado="Sin conexión. Vuelve a intentarlo cuando la conexión regrese."
      />

      {archivo && !noReconocido ? (
        <Tarjeta className="flex flex-col gap-1">
          <p className="text-base font-bold text-ink" data-testid="archivo-nombre">
            {archivo.nombre}
          </p>
          <p className="text-sm text-muted">{archivo.tamano}</p>
          <p className="text-sm text-ink" data-testid="tipo-detectado">
            {reporte.tipo_texto}
          </p>
        </Tarjeta>
      ) : null}

      {importado && !noReconocido ? (
        <Tarjeta className="flex flex-col gap-4">
          <h2 className="text-xl font-bold text-navy-900">Reporte de importación</h2>
          <Aviso tipo="ok">
            Archivo importado: {reporte.nuevas} nuevas, {reporte.repetidas} repetidas, {reporte.con_error} con error.
          </Aviso>
          <dl className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {cifras.map((c) => (
              <div key={c.clave} className="flex flex-col">
                <dt className="text-sm text-muted">{c.etiqueta}</dt>
                <dd data-testid={`cifra-${c.clave}`} className="text-2xl font-bold tabular-nums text-navy-900">
                  {c.valor}
                </dd>
              </div>
            ))}
          </dl>
          {reporte.errores.length > 0 ? (
            <Tabla
              etiqueta="Filas con error"
              columnas={COLUMNAS_ERRORES}
              filas={reporte.errores}
              claveFila={(f) => String(f.fila)}
            />
          ) : null}
        </Tarjeta>
      ) : null}

      <h2 className="text-xl font-bold text-navy-900">Historial de importaciones</h2>
      {demo === "error" && !archivo ? (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el historial. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      ) : (
        historial()
      )}
    </div>
  );
}
