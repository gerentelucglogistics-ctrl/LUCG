import { Aviso, Boton, InsigniaMarca, Selector, type ColumnaTabla } from "@lucg/ui";
import { Link, useNavigate } from "react-router-dom";
import { ErrorCuentas, ListaPaginada } from "../lib/componentes";
import { useCuentasFiltro, useReportesDiarios } from "../lib/consultas";
import { fechaCorta, fechaHora } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import {
  ESTADO_REPORTE,
  estadoReconteo,
  estadoReporte,
  FILTRO_RECONTEO,
  TEXTOS_REPORTES as T,
  type EstadoReconteo,
  type EstadoReporte,
} from "../lib/textosReportes";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): estado, reconteo y cifras de cada reporte los da la API.

const ESTADOS = Object.keys(ESTADO_REPORTE) as EstadoReporte[];
const RECONTEOS = Object.keys(FILTRO_RECONTEO) as EstadoReconteo[];

/** Punto de color y nombre: el texto va en ink, el color solo en el punto (lucg-ui). */
function PuntoYTexto({ texto, punto }: { texto: string; punto: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm font-bold text-ink">
      <span className={`size-2.5 shrink-0 rounded-full ${punto}`} aria-hidden="true" />
      {texto}
    </span>
  );
}

export function EstadoReporteInsignia({ estado }: { estado: EstadoReporte }) {
  return <PuntoYTexto {...estadoReporte(estado)} />;
}

type Reporte = NonNullable<ReturnType<typeof useReportesDiarios>["data"]>["items"][number];

const C = T.columnas;
const columnas: ColumnaTabla<Reporte>[] = [
  { clave: "dia", titulo: C.dia, celda: (r) => fechaCorta(r.dia) },
  { clave: "cuenta", titulo: C.cuenta, celda: (r) => r.cuenta.nombre },
  {
    clave: "estado",
    titulo: C.estado,
    celda: (r) => (
      <span className="flex flex-col items-start gap-1">
        <EstadoReporteInsignia estado={r.estado} />
        {r.datos_incompletos ? <InsigniaMarca texto={T.datosIncompletos} /> : null}
      </span>
    ),
  },
  {
    clave: "reconteo",
    titulo: C.reconteo,
    celda: (r) => <PuntoYTexto {...estadoReconteo(r.reconteo, r.diferencias)} />,
  },
  { clave: "entregados", titulo: C.entregados, numerica: true, celda: (r) => String(r.entregados) },
  { clave: "novedad", titulo: C.conNovedad, numerica: true, celda: (r) => String(r.con_novedad) },
  { clave: "pendientes", titulo: C.pendientes, numerica: true, celda: (r) => String(r.pendientes) },
  { clave: "enviado", titulo: C.enviado, celda: (r) => (r.enviado_en ? fechaHora(r.enviado_en) : "—") },
];

/** Lo que recibió cada cuenta (D-05, D-08, D-17): filtros en la URL, paginada por la API. */
export default function ReportesDiarios() {
  const navegar = useNavigate();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const cuentas = useCuentasFiltro("reportes");
  // `cuenta_id` y no `cuenta`: `?cuenta=` es la cuenta de trabajo del marco.
  const cuentaId = params.get("cuenta_id") ?? undefined;
  // Un código desconocido de la URL no llega a la API.
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const reconteo = RECONTEOS.find((r) => r === params.get("reconteo"));
  const consulta = useReportesDiarios({ cuenta_id: cuentaId, estado, reconteo, posicion });
  // Con «Pendiente de envío», la segunda página se vacía a medida que salen los correos.
  useNoQuedarEnPaginaVacia(consulta.data, posicion, (p) => poner({ posicion: p === 0 ? null : String(p) }));
  // El filtro solo ofrece cuentas con reportes; la de la URL puede no tener ninguno todavía.
  const cuentaSinReportes = cuentaId !== undefined && cuentas.data?.every((c) => c.id !== cuentaId);
  const hayFiltros = cuentaId !== undefined || estado !== undefined || reconteo !== undefined;
  const limpiar = () => poner({ cuenta_id: null, estado: null, reconteo: null, posicion: null });
  const botonLimpiar = (
    <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
      {T.limpiar}
    </Boton>
  );
  type Opciones = { valor: string; texto: string }[];
  const filtro = (etiqueta: string, clave: string, valor: string | undefined, opciones: Opciones) => (
    <div className="md:w-60">
      <Selector
        etiqueta={etiqueta}
        valor={valor ?? TODOS}
        alCambiar={(v) => poner({ [clave]: v === TODOS ? null : v, posicion: null })}
        opciones={opciones}
      />
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      {consulta.data?.falta_telefono ? <Aviso tipo="alerta">{T.faltaTelefono}</Aviso> : null}
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        {filtro(T.filtroCuenta, "cuenta_id", cuentaId, [
          { valor: TODOS, texto: "Todas" },
          ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
          ...(cuentaSinReportes ? [{ valor: cuentaId, texto: T.cuentaSinReportes }] : []),
        ])}
        {filtro(T.filtroEstado, "estado", estado, [
          { valor: TODOS, texto: "Todos" },
          ...ESTADOS.map((e) => ({ valor: e, texto: ESTADO_REPORTE[e].texto })),
        ])}
        {filtro(T.filtroReconteo, "reconteo", reconteo, [
          { valor: TODOS, texto: "Todos" },
          ...RECONTEOS.map((r) => ({ valor: r, texto: FILTRO_RECONTEO[r] })),
        ])}
        {botonLimpiar}
      </div>
      <ListaPaginada
        consulta={consulta}
        etiqueta={T.etiquetaTabla}
        queCargar={T.queCargar}
        columnas={columnas}
        claveFila={(r) => r.id}
        alActivarFila={(r) => navegar(`/consola/reportes/diario/${r.id}${conCuenta}`)}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={
          hayFiltros
            ? { titulo: T.vacioFiltrosTitulo, instruccion: T.vacioFiltrosInstruccion, accion: botonLimpiar }
            : {
                titulo: T.vacioTitulo,
                instruccion: T.vacioInstruccion,
                accion: (
                  <Link to={`/consola/cuentas${conCuenta}`} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
                    {T.irACuentas}
                  </Link>
                ),
              }
        }
      />
    </div>
  );
}
