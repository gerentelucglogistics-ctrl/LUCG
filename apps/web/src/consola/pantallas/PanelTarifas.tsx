import type { components } from "@lucg/api-client";
import { Boton, EstadoLista, Tabla, type ColumnaTabla } from "@lucg/ui";
import { Link, useNavigate } from "react-router-dom";
import { LineaSinConexion } from "../lib/componentes";
import { useYo } from "../lib/consultas";
import { fechaCorta, pesos } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  ESTADO_TARIFA,
  nombreDestino,
  TEXTOS_TARIFAS as T,
  textoCorregida,
  textoValorTarifa,
} from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

type Panel = components["schemas"]["PanelTarifasOut"];
type Resumen = components["schemas"]["TarifaResumenOut"];
type Valores = components["schemas"]["ValoresTarifaOut"];
type Excepcion = components["schemas"]["ExcepcionTarifaOut"];
type FilaValores = Valores & { clave: string; destino: string | null };

const CLASE_ESTADO: Record<Resumen["estado"], string> = {
  VIGENTE: "bg-estado-ok-fondo",
  PROGRAMADA: "bg-estado-info-fondo",
  CERRADA: "border border-line bg-paper",
};

/** Insignia con texto (no solo color): la situación la calcula la API. */
export function InsigniaTarifa({ estado }: { estado: Resumen["estado"] }) {
  return (
    <span className={`inline-flex h-6 items-center rounded-full px-2 text-sm font-bold text-ink ${CLASE_ESTADO[estado]}`}>
      {ESTADO_TARIFA[estado]}
    </span>
  );
}

/** «etiqueta: antes → después»: la flecha no se lee y el lector de pantalla oye «de … a …». */
export function CambioValor({ etiqueta, antes, despues }: { etiqueta: string; antes: string; despues: string }) {
  return (
    <span className="text-base wrap-anywhere text-ink tabular-nums">
      {`${etiqueta}: `}
      <span className="sr-only">de </span>
      {antes}
      <span aria-hidden="true"> → </span>
      <span className="sr-only"> a </span>
      {despues}
    </span>
  );
}

const C = T.columnasValores;
const S = T.subtitulosValores;

const COLUMNAS_VALORES: ColumnaTabla<FilaValores>[] = [
  {
    clave: "destino",
    titulo: C.destino,
    celda: (f) => <span className={f.destino ? "wrap-anywhere" : "font-bold"}>{f.destino ?? T.todosLosDestinos}</span>,
  },
  { clave: "base", titulo: C.base, subtitulo: S.base, numerica: true, celda: (f) => pesos(f.base) },
  {
    clave: "kilosIncluidos",
    titulo: C.kilosIncluidos,
    numerica: true,
    celda: (f) => textoValorTarifa("KILOS_INCLUIDOS", f.kilos_incluidos),
  },
  {
    clave: "kiloAdicional",
    titulo: C.kiloAdicional,
    subtitulo: S.kiloAdicional,
    numerica: true,
    celda: (f) => textoValorTarifa("KILO_ADICIONAL", f.kilo_adicional),
  },
  {
    clave: "bultoAdicional",
    titulo: C.bultoAdicional,
    subtitulo: S.bultoAdicional,
    numerica: true,
    celda: (f) => textoValorTarifa("BULTO_ADICIONAL", f.bulto_adicional),
  },
  { clave: "devolucion", titulo: C.devolucion, numerica: true, celda: (f) => textoValorTarifa("DEVOLUCION", f.devolucion) },
];

/** Los valores de una tarifa: todos los destinos y después sus excepciones, en el orden de la API. */
export function TablaValores({ valores, excepciones }: { valores: Valores; excepciones: Excepcion[] }) {
  const filas: FilaValores[] = [
    { ...valores, clave: "todos", destino: null },
    ...excepciones.map((e) => ({
      ...e,
      clave: `${e.municipio_codigo}:${e.zona_id ?? ""}`,
      destino: nombreDestino(e.municipio, e.zona),
    })),
  ];
  return (
    <div className="flex flex-col gap-2">
      <Tabla etiqueta={T.tablaValores} columnas={COLUMNAS_VALORES} filas={filas} claveFila={(f) => f.clave} />
      <p className="text-sm text-muted">{T.valoresAntes}</p>
      {excepciones.length > 0 ? <p className="text-sm text-muted">{T.notaExcepciones}</p> : null}
    </div>
  );
}

/** «Nueva tarifa», solo con `tarifas.editar`. `ruta` es la de la cuenta o la de la general. */
export function NuevaTarifa({ ruta }: { ruta: string }) {
  const puedeEditar = useYo().data?.permisos.includes("tarifas.editar") ?? false;
  const enLinea = useEnLinea();
  const navegar = useNavigate();
  const { conCuenta } = useParamsUrl();
  if (!puedeEditar) return null;
  return (
    <Boton disabled={!enLinea} onClick={() => navegar(`${ruta}${conCuenta}`)}>
      {T.nueva}
    </Boton>
  );
}

function Historial({ filas }: { filas: Resumen[] }) {
  const navegar = useNavigate();
  const { conCuenta } = useParamsUrl();
  const destino = (t: Resumen) => `/consola/tarifas/${t.id}${conCuenta}`;
  const H = T.columnasHistorial;
  const columnas: ColumnaTabla<Resumen>[] = [
    {
      clave: "desde",
      titulo: H.desde,
      celda: (t) => (
        // La fila también abre el detalle: sin detener el evento se navegaría dos veces.
        <Link
          to={destino(t)}
          className={ENLACE}
          aria-label={T.verDesde(t.vigente_desde)}
          onClick={(e) => e.stopPropagation()}
          onKeyDown={(e) => e.stopPropagation()}
        >
          {fechaCorta(t.vigente_desde)}
        </Link>
      ),
    },
    {
      clave: "hasta",
      titulo: H.hasta,
      celda: (t) => (t.vigente_hasta ? fechaCorta(t.vigente_hasta) : T.sinFechaDeCierre),
    },
    { clave: "estado", titulo: H.estado, celda: (t) => <InsigniaTarifa estado={t.estado} /> },
    { clave: "base", titulo: H.base, numerica: true, celda: (t) => pesos(t.base) },
    { clave: "excepciones", titulo: H.excepciones, numerica: true, celda: (t) => t.excepciones },
    { clave: "corregida", titulo: H.corregida, celda: (t) => textoCorregida(t.corregida_en) },
  ];
  return (
    <section className="flex flex-col gap-3">
      <h2 className="font-display text-xl font-bold text-navy-900">{T.historial}</h2>
      <Tabla
        etiqueta={T.historial}
        columnas={columnas}
        filas={filas}
        claveFila={(t) => t.id}
        alActivarFila={(t) => navegar(destino(t))}
      />
    </section>
  );
}

/** Lo que comparten la pestaña de la cuenta y «Tarifa general»: valores vigentes e historial, o el vacío. */
export function PanelTarifas({ panel, vacio }: { panel: Panel; vacio: { titulo: string; instruccion: string } }) {
  const { vigente, historial } = panel;
  return (
    <div className="flex flex-col gap-6">
      <LineaSinConexion />
      {vigente ? (
        <section className="flex flex-col gap-3">
          <div className="flex flex-col gap-1">
            <h2 className="font-display text-xl font-bold text-navy-900">{T.vigenteDesde(vigente.vigente_desde)}</h2>
            <p className="text-sm text-muted">{vigente.servicio_nombre}</p>
          </div>
          <TablaValores valores={vigente.valores} excepciones={vigente.excepciones} />
        </section>
      ) : null}
      {historial.length === 0 ? (
        <EstadoLista estado="vacio" titulo={vacio.titulo} instruccion={vacio.instruccion} />
      ) : (
        <Historial filas={historial} />
      )}
    </div>
  );
}
