import { Aviso, Boton, Selector, type ColumnaTabla } from "@lucg/ui";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ListaPaginada } from "../lib/componentes";
import { estaEnCurso, useImportaciones, type EstadoImportacion, type TipoArchivo } from "../lib/consultas";
import { TEXTO_ESTADO_IMPORTACION, TEXTO_TIPO_ARCHIVO, textoEstadoImportacion, textoTipoArchivo } from "../lib/etiquetas";
import { fechaHora } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import { useCuenta } from "../lib/useCuenta";
import { useParamsUrl } from "../lib/useParamsUrl";
import { ReporteImportacion } from "./ReporteImportacion";

const TIPOS = Object.keys(TEXTO_TIPO_ARCHIVO) as TipoArchivo[];
const ESTADOS = Object.keys(TEXTO_ESTADO_IMPORTACION) as EstadoImportacion[];

type Importacion = NonNullable<ReturnType<typeof useImportaciones>["data"]>["items"][number];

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
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const { cuentaId } = useCuenta();
  // Un valor desconocido de la URL no llega a la API.
  const tipo = TIPOS.find((t) => t === params.get("tipo"));
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useImportaciones(cuentaId, { tipo, estado, posicion });
  const hayFiltros = tipo !== undefined || estado !== undefined;
  const limpiar = () => poner({ tipo: null, estado: null, posicion: null });
  const botonCargar = <Boton onClick={() => navegar(`/consola/imile/carga${conCuenta}`)}>Cargar archivo</Boton>;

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
      <ListaPaginada
        consulta={consulta}
        etiqueta="Importaciones"
        queCargar="las importaciones"
        columnas={COLUMNAS}
        claveFila={(i) => i.id}
        alActivarFila={(i) => navegar(`/consola/imile/importaciones/${i.id}${conCuenta}`)}
        alPaginar={(p) => poner({ posicion: String(p) })}
        encima={(d) =>
          d.items.some((i) => estaEnCurso(i.estado)) ? (
            <Aviso tipo="info">Hay una importación en curso. Esta lista se actualiza sola.</Aviso>
          ) : null
        }
        vacio={
          hayFiltros
            ? {
                titulo: "Ninguna importación coincide",
                instruccion: "Cambia el tipo o el estado, o limpia los filtros.",
                accion: (
                  <Boton variante="secundario" onClick={limpiar}>
                    Limpiar filtros
                  </Boton>
                ),
              }
            : {
                titulo: "Aún no hay importaciones de esta cuenta",
                instruccion: "Carga un archivo de llegada o de entregas de IMILE para empezar.",
                accion: botonCargar,
              }
        }
      />
    </div>
  );
}

/** Reporte por fila de una importación ya cargada. */
export function DetalleImportacion() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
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
