import { Boton, InsigniaEstado, InsigniaMarca, SemaforoPlazo, Selector, textoTiempo, type ColumnaTabla } from "@lucg/ui";
import { Link } from "react-router-dom";
import { ErrorCuentas, ListaPaginada } from "../lib/componentes";
import {
  LIMITE_PAGINA,
  useCuentasAdmin,
  usePendientesOperacion,
  type FiltroPlazoPendiente,
  type GrupoPendiente,
  type PendienteOperacion,
} from "../lib/consultas";
import { ENLACE, TODOS } from "../lib/textos";
import {
  GRUPO_PENDIENTE,
  PLAZO_PENDIENTE,
  TEXTOS_PENDIENTES as T,
  TEXTOS_PLAZO,
  textoLimiteEntrega,
} from "../lib/textosOperacion";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): la situación, el nivel y el orden los da la API; el tiempo se escribe contra la hora de su
// respuesta, nunca contra el reloj del equipo. Sin acciones: se decide en Novedades, en la hoja de ruta o en el envío.

const PLAZOS = Object.keys(PLAZO_PENDIENTE) as FiltroPlazoPendiente[];
const GRUPOS = Object.keys(GRUPO_PENDIENTE) as GrupoPendiente[];
/** El plazo que la API usa sin filtro: la URL no lo escribe. */
const POR_DEFECTO: FiltroPlazoPendiente = "por_atender";

/** Lista de pendientes de todas las cuentas (D-14): adonde llevan las tarjetas del tablero «Operación». */
export default function Pendientes() {
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  // `cuenta_id` es el filtro; `cuenta` es la cuenta de trabajo del marco. Un valor desconocido no llega a la API.
  const cuentaId = params.get("cuenta_id") || undefined;
  const plazo = PLAZOS.find((p) => p === params.get("plazo")) ?? POR_DEFECTO;
  const grupo = GRUPOS.find((g) => g === params.get("grupo"));
  const asignacion = params.get("asignacion") === "sin_asignar" ? "sin_asignar" : undefined;
  const cuentas = useCuentasAdmin(undefined, undefined);
  const consulta = usePendientesOperacion({
    cuenta_id: cuentaId,
    plazo: plazo === POR_DEFECTO ? undefined : plazo,
    grupo,
    asignacion,
    posicion,
  });

  const d = consulta.data;
  // La API no devuelve la posición: la de una respuesta vigente es la pedida (la anterior, mientras carga, no cuenta).
  const pagina = d && { items: d.filas, total: d.total, posicion, limite: LIMITE_PAGINA };
  const irA = (p: number) => poner({ posicion: p ? String(p) : null });
  useNoQuedarEnPaginaVacia(consulta.isPlaceholderData ? undefined : pagina, posicion, irA);

  const cambiar = (clave: string, valor: string, sinFiltro: string) =>
    poner({ [clave]: valor === sinFiltro ? null : valor, posicion: null });
  const sinOtros = cuentaId === undefined && grupo === undefined && asignacion === undefined;
  const hayFiltros = !sinOtros || plazo !== POR_DEFECTO;
  const limpiar = () => poner({ cuenta_id: null, plazo: null, grupo: null, asignacion: null, posicion: null });

  const columnas: ColumnaTabla<PendienteOperacion>[] = [
    {
      clave: "guia",
      titulo: T.columnaGuia,
      celda: (e) => (
        <span className="flex flex-col">
          <Link to={`/consola/envios/${e.envio_id}${conCuenta}`} className={ENLACE}>
            {e.guia_lucg}
          </Link>
          {e.referencia ? <span className="text-muted">{e.referencia}</span> : null}
        </span>
      ),
    },
    { clave: "cuenta", titulo: T.columnaCuenta, celda: (e) => e.cuenta_nombre },
    {
      clave: "estado",
      titulo: T.columnaEstado,
      celda: (e) => (
        <span className="flex flex-wrap gap-1">
          <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} />
          {e.por_devolver ? <InsigniaMarca texto={T.porDevolver} /> : null}
        </span>
      ),
    },
    {
      clave: "plazo",
      titulo: T.columnaPlazo,
      celda: (e) =>
        d && e.fecha_limite && e.nivel ? (
          <SemaforoPlazo
            compacto
            nivel={e.nivel}
            fechaLimite={textoLimiteEntrega(e.fecha_limite)}
            tiempoRestante={textoTiempo(e.fecha_limite, d.calculado_en)}
          />
        ) : (
          TEXTOS_PLAZO.sinPlazo
        ),
    },
    { clave: "municipio", titulo: T.columnaMunicipio, celda: (e) => e.municipio ?? TEXTOS_PLAZO.sinDato },
    { clave: "repartidor", titulo: T.columnaRepartidor, celda: (e) => e.repartidor ?? TEXTOS_PLAZO.sinDato },
  ];

  const botonLimpiar = (
    <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
      {T.limpiarFiltros}
    </Boton>
  );
  const vacio =
    sinOtros && plazo === POR_DEFECTO
      ? {
          ...T.vacioPorAtender,
          accion: (
            <Boton variante="secundario" onClick={() => poner({ plazo: "todos", posicion: null })}>
              {T.vacioPorAtender.accion}
            </Boton>
          ),
        }
      : sinOtros && plazo === "todos"
        ? T.vacioTodos
        : { ...T.vacioFiltros, accion: botonLimpiar };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroCuenta}
            valor={cuentaId ?? TODOS}
            alCambiar={(v) => cambiar("cuenta_id", v, TODOS)}
            opciones={[
              { valor: TODOS, texto: T.todas },
              ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroPlazo}
            valor={plazo}
            alCambiar={(v) => cambiar("plazo", v, POR_DEFECTO)}
            opciones={PLAZOS.map((p) => ({ valor: p, texto: PLAZO_PENDIENTE[p] }))}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroEstado}
            valor={grupo ?? TODOS}
            alCambiar={(v) => cambiar("grupo", v, TODOS)}
            opciones={[{ valor: TODOS, texto: T.todos }, ...GRUPOS.map((g) => ({ valor: g, texto: GRUPO_PENDIENTE[g] }))]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroAsignacion}
            valor={asignacion ?? TODOS}
            alCambiar={(v) => cambiar("asignacion", v, TODOS)}
            opciones={[
              { valor: TODOS, texto: T.todas },
              { valor: "sin_asignar", texto: T.sinAsignar },
            ]}
          />
        </div>
        {botonLimpiar}
      </div>
      {plazo === POR_DEFECTO ? <p className="text-sm text-muted">{T.ayudaPorAtender}</p> : null}
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      <ListaPaginada
        consulta={{ ...consulta, data: pagina }}
        etiqueta={T.titulo}
        queCargar="los pendientes"
        columnas={columnas}
        claveFila={(e) => e.envio_id}
        alPaginar={irA}
        vacio={vacio}
      />
    </div>
  );
}
