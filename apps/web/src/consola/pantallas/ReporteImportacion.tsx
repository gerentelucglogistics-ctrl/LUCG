import { Aviso, Boton, EstadoLista, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { estaEnCurso, useImportacion, type ResultadoFila } from "../lib/consultas";
import { TEXTO_RESULTADO_FILA, textoMotivoFila, textoTipoArchivo } from "../lib/etiquetas";
import { fechaHora } from "../lib/formato";
import { useEnLinea } from "../lib/useEnLinea";

type Fila = NonNullable<ReturnType<typeof useImportacion>["filas"]["data"]>["pages"][number]["filas"][number];

const TODAS = "todas";
const FILTROS: { valor: string; texto: string }[] = [
  { valor: "error", texto: "Con error" },
  { valor: "conflicto", texto: "Conflictos" },
  { valor: "repetida", texto: "Repetidas" },
  { valor: "creada", texto: "Creadas" },
  { valor: "aplicada", texto: "Aplicadas" },
  { valor: TODAS, texto: "Todas" },
];

const COLUMNAS: ColumnaTabla<Fila>[] = [
  { clave: "fila", titulo: "Fila", numerica: true, celda: (f) => String(f.fila) },
  { clave: "guia", titulo: "Guía", celda: (f) => f.guia ?? "—" },
  { clave: "resultado", titulo: "Resultado", celda: (f) => TEXTO_RESULTADO_FILA[f.resultado] ?? f.resultado },
  { clave: "motivo", titulo: "Motivo", celda: (f) => textoMotivoFila(f.motivo) },
];

function Cifra({ clave, etiqueta, valor }: { clave: string; etiqueta: string; valor: number }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd data-testid={`cifra-${clave}`} className="text-2xl font-bold tabular-nums text-navy-900">
        {valor}
      </dd>
    </div>
  );
}

/**
 * Estado, cifras y reporte por fila de una importación. La API cuenta y clasifica; aquí solo se muestra. Se refresca
 * cada 2 s mientras esté PENDIENTE o PROCESANDO y se detiene en un estado final.
 */
export function ReporteImportacion({ id }: { id: string }) {
  const enLinea = useEnLinea();
  const [filtro, setFiltro] = useState<string>("error");
  const resultado = filtro === TODAS ? undefined : (filtro as ResultadoFila);
  const { cabecera, filas: consulta } = useImportacion(id, resultado);
  const primera = cabecera.data ?? consulta.data?.pages[0];

  if (!primera) {
    if (!enLinea) {
      return <EstadoLista estado="sin-conexion" mensaje="Sin conexión. Reintentaremos al volver la conexión." />;
    }
    if (cabecera.isError || consulta.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el reporte de la importación. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void Promise.all([cabecera.refetch(), consulta.refetch()])}
        />
      );
    }
    return <EstadoLista estado="cargando" forma="tabla" />;
  }

  const c = primera.conteos;
  const filas = (consulta.data?.pages ?? []).flatMap((p) => p.filas);
  const enCurso = estaEnCurso(primera.estado);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-xl font-bold text-navy-900">Reporte de importación</h2>
        <p className="text-sm text-muted">
          {primera.nombre_archivo ?? "Archivo sin nombre"} · {textoTipoArchivo(primera.tipo)} ·{" "}
          {fechaHora(primera.creado_en)} (hora de Bogotá)
        </p>
      </div>

      {enCurso ? (
        <Aviso tipo="info">
          {primera.estado === "PENDIENTE" ? "En cola…" : "Procesando…"} Puedes cerrar esta página: la importación sigue
          en el servidor.
        </Aviso>
      ) : null}
      {primera.estado === "COMPLETADA" ? (
        <Aviso tipo="ok">
          Importación completada: {c.creadas} creadas, {c.repetidas} repetidas, {c.errores} con error.
        </Aviso>
      ) : null}
      {primera.estado === "COMPLETADA_CON_ERRORES" ? (
        <Aviso tipo="alerta">
          Importación completada con errores: {c.errores} filas con error y {c.conflictos} conflictos. Revisa el reporte.
        </Aviso>
      ) : null}
      {primera.estado === "FALLIDA" ? (
        <Aviso tipo="error">
          La importación falló{primera.error ? `: ${primera.error}` : ""}. Revisa que sea el Excel de IMILE sin modificar
          y vuelve a cargarlo: se crea una importación nueva.
        </Aviso>
      ) : null}

      <dl className="grid grid-cols-2 gap-3 md:grid-cols-6">
        <Cifra clave="creadas" etiqueta="Creadas" valor={c.creadas} />
        <Cifra clave="aplicadas" etiqueta="Aplicadas" valor={c.aplicadas} />
        <Cifra clave="repetidas" etiqueta="Repetidas" valor={c.repetidas} />
        <Cifra clave="conflictos" etiqueta="Conflictos" valor={c.conflictos} />
        <Cifra clave="errores" etiqueta="Con error" valor={c.errores} />
        <Cifra clave="fuera-cobertura" etiqueta="Fuera de cobertura" valor={c.fuera_cobertura} />
      </dl>

      <div className="md:w-60">
        <Selector etiqueta="Filas" valor={filtro} alCambiar={setFiltro} opciones={FILTROS} />
      </div>
      {filas.length === 0 ? (
        <EstadoLista
          estado="vacio"
          titulo={enCurso ? "Aún no hay filas para mostrar" : "Ninguna fila coincide"}
          instruccion={
            enCurso ? "El reporte se llena mientras se procesa el archivo." : "Cambia el filtro de filas para ver otros resultados."
          }
        />
      ) : (
        <Tabla etiqueta="Filas de la importación" columnas={COLUMNAS} filas={filas} claveFila={(f) => String(f.fila)} />
      )}
      {consulta.hasNextPage ? (
        <Boton variante="secundario" ocupado={consulta.isFetchingNextPage} onClick={() => void consulta.fetchNextPage()}>
          Ver más
        </Boton>
      ) : null}
    </div>
  );
}
