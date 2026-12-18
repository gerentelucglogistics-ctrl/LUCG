import type { components } from "@lucg/api-client";
import { Aviso, Boton, Casilla, EstadoLista, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState, type ComponentType } from "react";
import { Link } from "react-router-dom";
import { EstadoConsulta } from "../lib/componentes";
import { useNovedades, useYo, type DecisionNovedad, type FiltrosNovedades } from "../lib/consultas";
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
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoIntentoExtra, DialogoReintentar, DialogoReprogramar, type PropsDialogoNovedad } from "./DialogosNovedades";

// Lista «Novedades» de la sección Rutas (D-15): solo presentación. Agotado, ventana, intentos, fecha acordada y causa
// los calcula la API (regla 5, T-3.4-60); las acciones se muestran con `novedades.decidir` (T-3.4-58) según los campos
// que trae cada fila, y la API vuelve a decidir si proceden. Los filtros viven en la URL y viajan tal cual.

type Novedad = components["schemas"]["NovedadOut"];
type Accion = { decision: DecisionNovedad; novedad: Novedad };

const SI = "si";

const DIALOGOS: Record<DecisionNovedad, ComponentType<PropsDialogoNovedad>> = {
  REINTENTAR: DialogoReintentar,
  INTENTO_EXTRA: DialogoIntentoExtra,
  REPROGRAMAR: DialogoReprogramar,
};

/** Qué decisiones se ofrecen en una fila, leídas de lo que dio la API (la API rechaza las que no proceden). */
function decisionesDe(n: Novedad): DecisionNovedad[] {
  if (n.agotado) return ["INTENTO_EXTRA"];
  const devuelto = n.estado_envio === "DEVUELTO_BODEGA" || n.bultos.some((b) => b.estado === "DEVUELTO_BODEGA");
  return devuelto ? ["REINTENTAR", "REPROGRAMAR"] : ["REPROGRAMAR"];
}

function InsigniaAgotado() {
  return (
    <span className="inline-flex items-center gap-1 rounded-control border border-line border-l-4 border-l-estado-error bg-white px-2 py-0.5 text-sm text-ink">
      <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-estado-error" />
      {T.insigniaAgotado}
    </span>
  );
}

export default function Novedades() {
  const { params, poner, conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const puedeDecidir = (useYo().data?.permisos ?? []).includes("novedades.decidir");
  // Un valor desconocido de la URL no llega a la API.
  const estado = ESTADOS_NOVEDAD.find((e) => e === params.get("estado"));
  const agotados = params.get("agotados") === SI;
  const filtros: FiltrosNovedades = { ...(estado ? { estado } : {}), ...(agotados ? { agotados: true } : {}) };
  const consulta = useNovedades(filtros);
  const [accion, setAccion] = useState<Accion | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const hayFiltros = estado !== undefined || agotados;

  const abrir = (a: Accion) => {
    setExito(null);
    setAccion(a);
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
    { clave: "estado", titulo: T.columnas.estado, celda: (n) => textoEstadoOperativo(n.estado_envio) },
    ...(puedeDecidir
      ? [
          {
            clave: "acciones",
            titulo: T.columnas.acciones,
            celda: (n: Novedad) => (
              <div className="flex flex-wrap gap-2">
                {decisionesDe(n).map((decision) => (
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
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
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
        <Casilla etiqueta={T.filtroAgotados} marcada={agotados} alCambiar={(m) => poner({ agotados: m ? SI : null })} />
        <Boton variante="secundario" onClick={() => poner({ estado: null, agotados: null })} disabled={!hayFiltros}>
          {T.limpiar}
        </Boton>
      </div>
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <EstadoConsulta consulta={consulta} queCargar={T.queCargar}>
        {(novedades) =>
          novedades.length === 0 ? (
            hayFiltros ? (
              <EstadoLista estado="vacio" titulo={T.vacioFiltrosTitulo} instruccion={T.vacioFiltrosInstruccion} />
            ) : (
              <EstadoLista estado="vacio" titulo={T.vacioTitulo} instruccion={T.vacioInstruccion} />
            )
          ) : (
            <Tabla etiqueta={T.etiquetaTabla} columnas={columnas} filas={novedades} claveFila={(n) => n.envio_id} />
          )
        }
      </EstadoConsulta>
      {accion && Dialogo ? (
        <Dialogo novedad={accion.novedad} abierto alCerrar={() => setAccion(null)} alDecidir={decidido} />
      ) : null}
    </div>
  );
}
