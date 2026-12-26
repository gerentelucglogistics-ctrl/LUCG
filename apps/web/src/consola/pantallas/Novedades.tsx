import type { components } from "@lucg/api-client";
import { Aviso, Boton, Casilla, EstadoLista, InsigniaMarca, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState, type ComponentType } from "react";
import { Link } from "react-router-dom";
import { EstadoConsulta } from "../lib/componentes";
import {
  useAccionesDevolucion,
  useCuentasAdmin,
  useNovedades,
  useYo,
  type DecisionNovedad,
  type FiltrosNovedades,
} from "../lib/consultas";
import { fechaCorta } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import { textoEstadoOperativo } from "../lib/textosBodega";
import {
  ESTADOS_NOVEDAD,
  TEXTOS_NOVEDADES as T,
  textoCausa,
  textoIntentos,
  textoVentana,
} from "../lib/textosNovedades";
import { TEXTOS_DEVOLVER } from "../lib/textosDevolucion";
import { TEXTOS_PLAZO } from "../lib/textosOperacion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { BotonesDevolucion, DialogosDecisionDevolucion, type DecisionDevolucion } from "./DialogosDevolucion";
import { PlazoEntrega } from "./Envio";
import { DialogoIntentoExtra, DialogoReintentar, DialogoReprogramar, type PropsDialogoNovedad } from "./DialogosNovedades";

// Lista «Novedades» de la sección Rutas (D-15): solo presentación. Agotado, ventana, intentos, fecha acordada y causa
// los calcula la API (regla 5, T-3.4-60); las acciones se muestran con `novedades.decidir` (T-3.4-58) y son exactamente
// las `decisiones_permitidas` de cada fila, calculadas con la misma validación del POST (WR-08 de la revisión de 3.4):
// el navegador no deduce cuáles proceden. Los filtros viven en la URL y viajan tal cual.
// «Devolver» y «Cancelar devolución» (4.1, D-05) siguen la misma regla con `acciones_devolucion` y sus permisos.

type Novedad = components["schemas"]["NovedadOut"];
type Accion = { decision: DecisionNovedad; novedad: Novedad };

const SI = "si";
const NO = "no";
const PENDIENTE = "pendiente";

const DIALOGOS: Record<DecisionNovedad, ComponentType<PropsDialogoNovedad>> = {
  REINTENTAR: DialogoReintentar,
  INTENTO_EXTRA: DialogoIntentoExtra,
  REPROGRAMAR: DialogoReprogramar,
};

function InsigniaAgotado() {
  return (
    <span className="inline-flex items-center gap-1 rounded-control border border-line border-l-4 border-l-estado-error bg-white px-2 py-0.5 text-sm text-ink">
      <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-estado-error" />
      {T.insigniaAgotado}
    </span>
  );
}

/** Se monta solo con `cuentas.ver`: bodega entra a la lista y no lo tiene, así que para ella no se piden las cuentas. */
function FiltroCuenta({ valor, alCambiar }: { valor: string | null; alCambiar: (cuentaId: string | null) => void }) {
  const cuentas = useCuentasAdmin(undefined, undefined);
  return (
    <div className="md:w-60">
      <Selector
        etiqueta={T.filtroCuenta}
        valor={valor ?? TODOS}
        alCambiar={(v) => alCambiar(v === TODOS ? null : v)}
        opciones={[{ valor: TODOS, texto: T.todas }, ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))]}
      />
    </div>
  );
}

export default function Novedades() {
  const { params, poner, conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const permisos = useYo().data?.permisos ?? [];
  const puedeDecidir = permisos.includes("novedades.decidir");
  // Un valor desconocido de la URL no llega a la API.
  const estado = ESTADOS_NOVEDAD.find((e) => e === params.get("estado"));
  const agotados = [SI, NO].find((v) => v === params.get("agotados"));
  const sinDecidir = params.get("decision") === PENDIENTE;
  // El filtro de cuenta es de esta lista (`cuenta_id`); `cuenta`, la de trabajo del encabezado, no filtra aquí.
  const cuentaId = params.get("cuenta_id");
  const filtros: FiltrosNovedades = {
    ...(estado ? { estado } : {}),
    ...(agotados ? { agotados: agotados === SI } : {}),
    ...(sinDecidir ? { decision: PENDIENTE } : {}),
    ...(cuentaId ? { cuenta_id: cuentaId } : {}),
  };
  const consulta = useNovedades(filtros);
  const [accion, setAccion] = useState<Accion | null>(null);
  const devoluciones = useAccionesDevolucion();
  const [devolucion, setDevolucion] = useState<DecisionDevolucion | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const hayFiltros = Object.keys(filtros).length > 0;

  const abrir = (a: Accion) => {
    setExito(null);
    setAccion(a);
  };
  const decidirDevolucion = (d: DecisionDevolucion) => {
    setExito(null);
    setDevolucion(d);
  };
  const decidido = (texto: string) => {
    setAccion(null);
    setExito(texto);
  };

  const columnas: ColumnaTabla<Novedad>[] = [
    {
      clave: "guia",
      titulo: T.columnas.guia,
      celda: (n) => (
        <Link to={`/consola/envios/${n.envio_id}${conCuenta}`} className={ENLACE}>
          {n.guia}
        </Link>
      ),
    },
    { clave: "cuenta", titulo: T.columnas.cuenta, celda: (n) => n.cuenta_nombre },
    { clave: "causa", titulo: T.columnas.causa, celda: (n) => (n.causa ? textoCausa(n.causa, n.causa_nombre) : T.sinCausa) },
    { clave: "plazo", titulo: TEXTOS_PLAZO.etiqueta, celda: (n) => <PlazoEntrega envio={n} compacto /> },
    {
      clave: "intentos",
      titulo: T.columnas.intentos,
      celda: (n) => (
        <span className="flex flex-wrap items-center gap-2">
          <span className="tabular-nums">{textoIntentos(n.intentos_usados, n.intentos_maximo)}</span>
          {n.agotado ? <InsigniaAgotado /> : null}
        </span>
      ),
    },
    { clave: "ventana", titulo: T.columnas.ventana, celda: (n) => (n.ventana_vence ? textoVentana(n.ventana_vence) : T.vacio) },
    {
      clave: "fecha",
      titulo: T.columnas.fechaAcordada,
      celda: (n) => (n.fecha_acordada ? fechaCorta(n.fecha_acordada) : T.vacio),
    },
    { clave: "repartidor", titulo: T.columnas.repartidor, celda: (n) => n.repartidor_nombre ?? T.vacio },
    {
      clave: "estado",
      titulo: T.columnas.estado,
      celda: (n) => (
        <span className="flex flex-wrap items-center gap-2">
          {textoEstadoOperativo(n.estado_envio)}
          {n.por_devolver ? <InsigniaMarca texto={TEXTOS_DEVOLVER.marcaPorDevolver} /> : null}
        </span>
      ),
    },
    ...(puedeDecidir || devoluciones.puede("devoluciones.decidir")
      ? [
          {
            clave: "acciones",
            titulo: T.columnas.acciones,
            celda: (n: Novedad) => (
              <div className="flex flex-wrap gap-2">
                {(puedeDecidir ? n.decisiones_permitidas : []).map((decision) => (
                  <Boton
                    key={decision}
                    variante="secundario"
                    disabled={!enLinea}
                    aria-label={`${T.acciones[decision]} ${n.guia}`}
                    onClick={() => abrir({ decision, novedad: n })}
                  >
                    {T.acciones[decision]}
                  </Boton>
                ))}
                <BotonesDevolucion
                  envio={{ envio_id: n.envio_id, guia: n.guia }}
                  acciones={devoluciones.permitidas(n.acciones_devolucion)}
                  disabled={!enLinea}
                  alElegir={decidirDevolucion}
                />
              </div>
            ),
          },
        ]
      : []),
  ];

  const Dialogo = accion ? DIALOGOS[accion.decision] : null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap md:items-end">
        {permisos.includes("cuentas.ver") ? <FiltroCuenta valor={cuentaId} alCambiar={(v) => poner({ cuenta_id: v })} /> : null}
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroEstado}
            valor={estado ?? TODOS}
            alCambiar={(v) => poner({ estado: v === TODOS ? null : v })}
            opciones={[
              { valor: TODOS, texto: "Todos" },
              ...ESTADOS_NOVEDAD.map((e) => ({ valor: e, texto: textoEstadoOperativo(e) })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroIntentos}
            valor={agotados ?? TODOS}
            alCambiar={(v) => poner({ agotados: v === TODOS ? null : v })}
            opciones={[
              { valor: TODOS, texto: T.opcionesIntentos.todos },
              { valor: SI, texto: T.opcionesIntentos.si },
              { valor: NO, texto: T.opcionesIntentos.no },
            ]}
          />
        </div>
        <Casilla
          etiqueta={T.filtroSinDecidir}
          marcada={sinDecidir}
          alCambiar={(m) => poner({ decision: m ? PENDIENTE : null })}
        />
        <Boton
          variante="secundario"
          onClick={() => poner({ estado: null, agotados: null, decision: null, cuenta_id: null })}
          disabled={!hayFiltros}
        >
          {T.limpiar}
        </Boton>
      </div>
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <DialogosDecisionDevolucion decision={devolucion} alCerrar={() => setDevolucion(null)} alHecho={setExito} />
      <EstadoConsulta consulta={consulta} queCargar={T.queCargar}>
        {(novedades) =>
          novedades.length === 0 ? (
            hayFiltros ? (
              <EstadoLista estado="vacio" titulo={T.vacioFiltrosTitulo} instruccion={T.vacioFiltrosInstruccion} />
            ) : (
              <EstadoLista estado="vacio" titulo={T.vacioTitulo} instruccion={T.vacioInstruccion} />
            )
          ) : (
            <Tabla
              etiqueta={T.etiquetaTabla}
              columnas={columnas}
              filas={novedades}
              claveFila={(n) => n.envio_id}
              desplazable
              anchoMinimo="min-w-[76rem]"
            />
          )
        }
      </EstadoConsulta>
      {accion && Dialogo ? (
        <Dialogo novedad={accion.novedad} abierto alCerrar={() => setAccion(null)} alDecidir={decidido} />
      ) : null}
    </div>
  );
}
