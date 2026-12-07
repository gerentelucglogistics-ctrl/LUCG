import { Aviso, Boton, EstadoLista, Paginador, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  LIMITE_PAGINA,
  useImportaciones,
  type EstadoImportacion,
  type TipoArchivo,
} from "../lib/consultas";
import { TEXTO_ESTADO_IMPORTACION, TEXTO_TIPO_ARCHIVO, textoEstadoImportacion, textoTipoArchivo } from "../lib/etiquetas";
import { fechaHora } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { ReporteImportacion } from "./ReporteImportacion";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const TODOS = "todos";
const TIPOS = Object.keys(TEXTO_TIPO_ARCHIVO) as TipoArchivo[];
const ESTADOS = Object.keys(TEXTO_ESTADO_IMPORTACION) as EstadoImportacion[];

type Importacion = NonNullable<ReturnType<typeof useImportaciones>["data"]>["items"][number];

const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

const COLUMNAS: ColumnaTabla<Importacion>[] = [
  { clave: "fecha", titulo: "Fecha", celda: (i) => fechaHora(i.creado_en) },
  { clave: "archivo", titulo: "Archivo", celda: (i) => i.nombre_archivo ?? "Sin nombre" },
  { clave: "tipo", titulo: "Tipo", celda: (i) => textoTipoArchivo(i.tipo) },
  { clave: "estado", titulo: "Estado", celda: (i) => textoEstadoImportacion(i.estado) },
  { clave: "creadas", titulo: "Creadas", numerica: true, celda: (i) => String(i.conteos.creadas) },
  { clave: "repetidas", titulo: "Repetidas", numerica: true, celda: (i) => String(i.conteos.repetidas) },
  { clave: "conflictos", titulo: "Conflictos", numerica: true, celda: (i) => String(i.conteos.conflictos) },
  { clave: "errores", titulo: "Con error", numerica: true, celda: (i) => String(i.conteos.errores) },
];

/** Historial de importaciones de la cuenta (D-01.2): filtros y página viven en la URL y viajan como query. */
export function ListaImportaciones() {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const [params, setParams] = useSearchParams();
  const { cuentaId } = useCuenta();
  // Un valor desconocido de la URL no llega a la API.
  const tipo = TIPOS.find((t) => t === params.get("tipo"));
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const posicion = Math.max(0, Number.parseInt(params.get("posicion") ?? "0", 10) || 0);
  const consulta = useImportaciones(cuentaId, { tipo, estado, posicion });
  const d = consulta.data;

  function poner(cambios: Record<string, string | null>) {
    const siguiente = new URLSearchParams(params);
    for (const [clave, valor] of Object.entries(cambios)) {
      if (valor === null) siguiente.delete(clave);
      else siguiente.set(clave, valor);
    }
    setParams(siguiente, { replace: true });
  }
  const conCuenta = params.get("cuenta") ? `?cuenta=${params.get("cuenta")}` : "";
  const hayFiltros = tipo !== undefined || estado !== undefined;
  const limpiar = () => poner({ tipo: null, estado: null, posicion: null });
  const botonCargar = (
    <Boton onClick={() => navegar(`/consola/imile/carga${conCuenta}`)}>Cargar archivo</Boton>
  );

  function contenido() {
    if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (consulta.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar las importaciones. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void consulta.refetch()}
        />
      );
    }
    if (!d) return <EstadoLista estado="cargando" forma="tabla" />;
    if (d.items.length === 0) {
      return hayFiltros ? (
        <EstadoLista
          estado="vacio"
          titulo="Ninguna importación coincide"
          instruccion="Cambia el tipo o el estado, o limpia los filtros."
          accion={
            <Boton variante="secundario" onClick={limpiar}>
              Limpiar filtros
            </Boton>
          }
        />
      ) : (
        <EstadoLista
          estado="vacio"
          titulo="Aún no hay importaciones de esta cuenta"
          instruccion="Carga un archivo de llegada o de entregas de IMILE para empezar."
          accion={botonCargar}
        />
      );
    }
    return (
      <div className="flex flex-col gap-4">
        {d.items.some((i) => i.estado === "PENDIENTE" || i.estado === "PROCESANDO") ? (
          <Aviso tipo="info">Hay una importación en curso. Esta lista se actualiza sola.</Aviso>
        ) : null}
        <Tabla
          etiqueta="Importaciones"
          columnas={COLUMNAS}
          filas={d.items}
          claveFila={(i) => i.id}
          alActivarFila={(i) => navegar(`/consola/imile/importaciones/${i.id}${conCuenta}`)}
        />
        <Paginador
          total={d.total}
          posicion={d.posicion}
          limite={d.limite || LIMITE_PAGINA}
          alCambiar={(p) => poner({ posicion: String(p) })}
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Importaciones IMILE</h1>
        {botonCargar}
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta="Tipo"
            valor={tipo ?? TODOS}
            alCambiar={(v) => poner({ tipo: v === TODOS ? null : v, posicion: null })}
            opciones={[
              { valor: TODOS, texto: "Todos" },
              ...TIPOS.map((t) => ({ valor: t, texto: textoTipoArchivo(t) })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta="Estado"
            valor={estado ?? TODOS}
            alCambiar={(v) => poner({ estado: v === TODOS ? null : v, posicion: null })}
            opciones={[
              { valor: TODOS, texto: "Todos" },
              ...ESTADOS.map((e) => ({ valor: e, texto: textoEstadoImportacion(e) })),
            ]}
          />
        </div>
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </div>
      {contenido()}
    </div>
  );
}

/** Reporte por fila de una importación ya cargada. */
export function DetalleImportacion() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const conCuenta = params.get("cuenta") ? `?cuenta=${params.get("cuenta")}` : "";
  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/imile/importaciones${conCuenta}`} className={ENLACE}>
        Volver a las importaciones
      </Link>
      <h1 className="text-2xl font-bold text-navy-900">Importación IMILE</h1>
      {id ? <ReporteImportacion id={id} /> : null}
    </div>
  );
}
