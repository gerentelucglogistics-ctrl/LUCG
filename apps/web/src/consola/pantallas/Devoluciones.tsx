import { Aviso, Boton, InsigniaEstado, Pestanas, Selector, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import {
  useAccionesDevolucion,
  useCuentasFiltro,
  useLotesDevolucion,
  useMotivosDevolucion,
  usePorDevolver,
} from "../lib/consultas";
import { fechaHora } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import {
  ESTADO_LOTE,
  TEXTOS_DEVOLUCIONES,
  TEXTOS_LOTE,
  TEXTOS_MARCAR,
  TEXTOS_TARJETA,
  rutaLoteDevolucion,
  type EstadoLote,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import { useListaPorMarcar } from "../lib/useListaPorMarcar";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";
import {
  BotonesDevolucion,
  DialogoAbrirLote,
  DialogosDecisionDevolucion,
  type DecisionDevolucion,
} from "./DialogosDevolucion";
import { MarcarEnvios } from "./MarcarEnvios";

// Devoluciones (4.1; UI-SPEC, superficie 2): solo presentación. Las filas, su orden, las acciones y las cifras vienen de
// la API (regla 5); los filtros, la pestaña y la página viven en la URL.

const T = TEXTOS_DEVOLUCIONES;
const ESTADOS = Object.keys(ESTADO_LOTE) as EstadoLote[];

/** Estado del lote con su punto de color; el nombre siempre en texto (nunca solo color). */
export function EstadoLoteInsignia({ estado }: { estado: EstadoLote }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm font-bold text-ink">
      <span className={`size-2.5 shrink-0 rounded-full ${ESTADO_LOTE[estado].punto}`} aria-hidden="true" />
      {ESTADO_LOTE[estado].texto}
    </span>
  );
}

export function Devoluciones() {
  const enLinea = useEnLinea();
  const { params, poner } = useParamsUrl();
  const { puede } = useAccionesDevolucion();
  const [abrirLote, setAbrirLote] = useState(false);
  // La lista por marcar vive aquí: se conserva al cambiar de pestaña y se pierde al recargar.
  const porMarcar = useListaPorMarcar();
  const pestanas = [
    { valor: "por-devolver", titulo: T.pestanas.porDevolver, contenido: <PorDevolver /> },
    { valor: "lotes", titulo: T.pestanas.lotes, contenido: <Lotes /> },
    ...(puede("devoluciones.decidir")
      ? [{ valor: "marcar", titulo: T.pestanas.marcar, contenido: <MarcarEnvios lista={porMarcar} /> }]
      : []),
  ];
  // Una pestaña desconocida, o una que el usuario no tiene, muestra la primera.
  const pestana = pestanas.find((p) => p.valor === params.get("tab"))?.valor ?? "por-devolver";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
          <p className="text-sm text-muted">{T.descripcion}</p>
        </div>
        {/* En «Marcar envíos» la acción principal es marcar. */}
        {puede("devoluciones.armar") && pestana !== "marcar" ? (
          <Boton disabled={!enLinea} onClick={() => setAbrirLote(true)}>
            {T.abrirLote}
          </Boton>
        ) : null}
      </div>
      {puede("devoluciones.armar") || puede("devoluciones.decidir") ? <LineaSinConexion /> : null}
      <Pestanas valor={pestana} alCambiar={(v) => poner({ tab: v, posicion: null })} pestanas={pestanas} />
      <DialogoAbrirLote abierto={abrirLote} alCerrar={() => setAbrirLote(false)} />
    </div>
  );
}

/** «Cuenta» (la de la fila, no la de trabajo del marco), el filtro propio de la pestaña y «Limpiar filtros». */
function Filtros({
  etiqueta,
  valor,
  opciones,
  alCambiar,
  hayFiltros,
  limpiar,
}: {
  etiqueta: string;
  valor: string | undefined;
  opciones: { valor: string; texto: string }[];
  alCambiar: (valor: string | null) => void;
  hayFiltros: boolean;
  limpiar: () => void;
}) {
  const { params, poner } = useParamsUrl();
  const cuentas = useCuentasFiltro("devoluciones");
  return (
    <>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroCuenta}
            valor={params.get("cuenta_id") ?? TODOS}
            alCambiar={(v) => poner({ cuenta_id: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todas" }, ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={etiqueta}
            valor={valor ?? TODOS}
            alCambiar={(v) => alCambiar(v === TODOS ? null : v)}
            opciones={[{ valor: TODOS, texto: "Todos" }, ...opciones]}
          />
        </div>
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          {T.limpiar}
        </Boton>
      </div>
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
    </>
  );
}

function vacioConFiltros(titulo: string, limpiar: () => void) {
  return {
    titulo,
    instruccion: T.vacioFiltrosInstruccion,
    accion: (
      <Boton variante="secundario" onClick={limpiar}>
        {T.limpiar}
      </Boton>
    ),
  };
}

type EnvioPorDevolver = NonNullable<ReturnType<typeof usePorDevolver>["data"]>["items"][number];

function PorDevolver() {
  const textos = T.porDevolver;
  const enLinea = useEnLinea();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const devoluciones = useAccionesDevolucion();
  const decide = devoluciones.puede("devoluciones.decidir");
  const motivos = useMotivosDevolucion({ enUso: true });
  const cuentaId = params.get("cuenta_id") ?? undefined;
  // Solo se mira la forma, la misma de la API: un motivo que ya nadie tiene filtra y no devuelve nada.
  const motivo = params.get("motivo")?.match(/^(INTENTO|CATALOGO):[A-Z0-9_]{1,60}$/)?.[0];
  const opcionesMotivo = (motivos.data ?? []).map((m) => ({ valor: m.valor, texto: m.nombre }));
  if (motivo && !motivos.isPending && !opcionesMotivo.some((o) => o.valor === motivo)) {
    opcionesMotivo.push({ valor: motivo, texto: T.motivoDelFiltro });
  }
  const consulta = usePorDevolver({ cuenta_id: cuentaId, motivo, posicion });
  useNoQuedarEnPaginaVacia(consulta.data, posicion, (p) => poner({ posicion: p === 0 ? null : String(p) }));
  const [decision, setDecision] = useState<DecisionDevolucion | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const hayFiltros = cuentaId !== undefined || motivo !== undefined;
  const limpiar = () => poner({ cuenta_id: null, motivo: null, posicion: null });

  const c = textos.columnas;
  const columnas: ColumnaTabla<EnvioPorDevolver>[] = [
    {
      clave: "guia",
      titulo: c.guia,
      celda: (e) => (
        <Link to={`/consola/envios/${e.envio_id}${conCuenta}`} className={ENLACE}>
          {e.guia}
        </Link>
      ),
    },
    { clave: "referencia", titulo: c.referencia, celda: (e) => e.referencia ?? "—" },
    { clave: "cuenta", titulo: c.cuenta, celda: (e) => e.cuenta },
    { clave: "bultos", titulo: c.bultos, numerica: true, celda: (e) => String(e.bultos) },
    { clave: "motivo", titulo: c.motivo, celda: (e) => e.motivo },
    {
      clave: "decidido",
      titulo: c.decidido,
      celda: (e) => [fechaHora(e.decidido_en), e.decidido_por_nombre].filter(Boolean).join(" · "),
    },
    { clave: "estado", titulo: c.estado, celda: (e) => <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} /> },
    {
      clave: "lote",
      titulo: c.lote,
      celda: (e) =>
        e.lote ? (
          <Link to={rutaLoteDevolucion(e.lote.id, conCuenta)} className={ENLACE}>
            {TEXTOS_TARJETA.enlaceLote(e.lote.numero)}
          </Link>
        ) : (
          "—"
        ),
    },
    ...(decide
      ? [
          {
            clave: "acciones",
            titulo: c.acciones,
            celda: (e: EnvioPorDevolver) => (
              <div className="flex flex-wrap gap-2">
                <BotonesDevolucion
                  envio={{ envio_id: e.envio_id, guia: e.guia }}
                  acciones={devoluciones.permitidas(e.acciones_devolucion)}
                  disabled={!enLinea}
                  alElegir={(d) => {
                    setExito(null);
                    setDecision(d);
                  }}
                />
              </div>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="flex flex-col gap-4">
      <Filtros
        etiqueta={T.filtroMotivo}
        valor={motivo}
        opciones={opcionesMotivo}
        alCambiar={(v) => poner({ motivo: v, posicion: null })}
        hayFiltros={hayFiltros}
        limpiar={limpiar}
      />
      {motivos.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void motivos.refetch()}>
              {TEXTOS_LOTE.reintentar}
            </Boton>
          }
        >
          {TEXTOS_MARCAR.motivosFallidos}
        </Aviso>
      ) : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <DialogosDecisionDevolucion decision={decision} alCerrar={() => setDecision(null)} alHecho={setExito} />
      <ListaPaginada
        consulta={consulta}
        etiqueta={textos.etiquetaTabla}
        queCargar={textos.queCargar}
        columnas={columnas}
        claveFila={(e) => e.envio_id}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={
          hayFiltros
            ? vacioConFiltros(textos.vacioFiltrosTitulo, limpiar)
            : {
                titulo: textos.vacioTitulo,
                instruccion: decide ? textos.vacioInstruccion : textos.vacioInstruccionBodega,
              }
        }
      />
    </div>
  );
}

type FilaLote = NonNullable<ReturnType<typeof useLotesDevolucion>["data"]>["items"][number];

function Lotes() {
  const textos = T.lotes;
  const navegar = useNavigate();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const cuentaId = params.get("cuenta_id") ?? undefined;
  // Un estado desconocido de la URL no llega a la API.
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useLotesDevolucion({ cuenta_id: cuentaId, estado, posicion });
  useNoQuedarEnPaginaVacia(consulta.data, posicion, (p) => poner({ posicion: p === 0 ? null : String(p) }));
  const hayFiltros = cuentaId !== undefined || estado !== undefined;
  const limpiar = () => poner({ cuenta_id: null, estado: null, posicion: null });

  const c = textos.columnas;
  const columnas: ColumnaTabla<FilaLote>[] = [
    {
      clave: "numero",
      titulo: c.numero,
      numerica: true,
      // El enlace no deja que la fila navegue por segunda vez.
      celda: (l) => (
        <Link
          to={rutaLoteDevolucion(l.id, conCuenta)}
          className={ENLACE}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
        >
          {l.numero}
        </Link>
      ),
    },
    { clave: "cuenta", titulo: c.cuenta, celda: (l) => l.cuenta },
    {
      clave: "referencia",
      titulo: c.referencia,
      // La escribe el aliado: sin espacios no puede ensanchar la tabla.
      celda: (l) => <span className="[overflow-wrap:anywhere]">{l.referencia_aliado ?? "—"}</span>,
    },
    { clave: "estado", titulo: c.estado, celda: (l) => <EstadoLoteInsignia estado={l.estado} /> },
    { clave: "bultos", titulo: c.bultos, numerica: true, celda: (l) => String(l.bultos) },
    { clave: "cerrado", titulo: c.cerrado, celda: (l) => (l.cerrado_en ? fechaHora(l.cerrado_en) : "—") },
    { clave: "salida", titulo: c.salida, celda: (l) => (l.salida_en ? fechaHora(l.salida_en) : "—") },
    { clave: "diferencias", titulo: c.diferencias, numerica: true, celda: (l) => (l.diferencias ? String(l.diferencias) : "—") },
  ];

  return (
    <div className="flex flex-col gap-4">
      <Filtros
        etiqueta={T.filtroEstado}
        valor={estado}
        opciones={ESTADOS.map((e) => ({ valor: e, texto: ESTADO_LOTE[e].texto }))}
        alCambiar={(v) => poner({ estado: v, posicion: null })}
        hayFiltros={hayFiltros}
        limpiar={limpiar}
      />
      <ListaPaginada
        consulta={consulta}
        etiqueta={textos.etiquetaTabla}
        queCargar={textos.queCargar}
        columnas={columnas}
        claveFila={(l) => l.id}
        alActivarFila={(l) => navegar(rutaLoteDevolucion(l.id, conCuenta))}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={
          hayFiltros
            ? vacioConFiltros(textos.vacioFiltrosTitulo, limpiar)
            : { titulo: textos.vacioTitulo, instruccion: textos.vacioInstruccion }
        }
      />
    </div>
  );
}
