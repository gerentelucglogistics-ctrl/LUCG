import { Aviso, Boton, Campo, EstadoLista, Pestanas, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { ErrorCuentas, EstadoConsulta } from "../lib/componentes";
import {
  pedirIndicadoresXlsx,
  useCuentasAdmin,
  useIndicadores,
  type FilaIndicadores,
  type FiltrosIndicadores,
  type Indicadores as Reporte,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { ErrorApi } from "../lib/errores";
import { diaAnterior, fechaHora } from "../lib/formato";
import { SIN_DESCARGA, TODOS } from "../lib/textos";
import {
  COLUMNAS_INDICADORES as C,
  COMO_SE_CALCULA,
  NOTA_INDICADORES,
  PESTANAS_INDICADORES,
  TEXTOS_INDICADORES as T,
  textoEnviosRecibidos,
  textoErrorIndicadores,
  textoOrigenes,
  textoPorcentaje,
  textoRangoMaximo,
  textoSinLeer,
  type PestanaIndicadores,
} from "../lib/textosIndicadores";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5, D-13, PR-11): las cifras, los porcentajes y el orden de las filas son los de la API.

const FECHA = /^\d{4}-\d{2}-\d{2}$/;
const DIA_MS = 86_400_000;

/** Los últimos siete días hasta ayer en Bogotá: el día de hoy está incompleto. */
function rangoPorDefecto() {
  const hoy = fechaHora(new Date().toISOString()).slice(0, 10);
  const hasta = diaAnterior(hoy);
  let desde = hasta;
  for (let i = 0; i < 6; i++) desde = diaAnterior(desde);
  return { hoy, desde, hasta };
}

type Faltas = { desde?: string; hasta?: string };

/** Lo que impide consultar. El máximo de días lo da la API; mientras no lo haya dicho, responde ella con un 422. */
function faltasDelRango(desde: string, hasta: string, hoy: string, maximo: number | undefined): Faltas {
  if (desde > hasta) return { desde: T.desdePosterior };
  if (hasta > hoy) return { hasta: T.fechaFutura };
  if (maximo !== undefined && (Date.parse(hasta) - Date.parse(desde)) / DIA_MS >= maximo) {
    return { hasta: textoRangoMaximo(maximo) };
  }
  return {};
}

/** El 422 del rango, en el campo que diga la API (`extra.campo`). */
function faltasDeLaApi(error: unknown): Faltas {
  if (!(error instanceof ErrorApi) || error.status !== 422) return {};
  const campo = error.extra?.campo;
  if (campo !== "desde" && campo !== "hasta") return {};
  return { [campo]: textoErrorIndicadores(error, T.errorCarga) };
}

const columnaPorcentaje = (
  clave: "entrega_sobre_recibidos" | "cumplimiento" | "tasa_novedades",
): ColumnaTabla<FilaIndicadores> => ({
  clave,
  ...C[clave],
  numerica: true,
  celda: (f) => <span className="whitespace-nowrap">{textoPorcentaje(f[clave])}</span>,
});

const columnaCifra = (
  clave: "intentos" | "pendientes_cierre" | "entregados" | "entregas_sin_hoja",
): ColumnaTabla<FilaIndicadores> => ({ clave, ...C[clave], numerica: true, celda: (f) => f[clave] });

const COLUMNAS: ColumnaTabla<FilaIndicadores>[] = [
  {
    clave: "recibidos",
    ...C.recibidos,
    numerica: true,
    celda: (f) => (
      <span className="whitespace-nowrap">
        <span className="block">{f.recibidos}</span>
        <span className="block text-muted">{textoEnviosRecibidos(f.envios_recibidos)}</span>
      </span>
    ),
  },
  columnaPorcentaje("entrega_sobre_recibidos"),
  columnaPorcentaje("cumplimiento"),
  columnaPorcentaje("tasa_novedades"),
  {
    clave: "novedades_por_origen",
    ...C.novedades_por_origen,
    celda: (f) => (
      <span className="whitespace-nowrap">
        {textoOrigenes(f.novedades_por_origen).map((linea) => (
          <span key={linea} className="block">
            {linea}
          </span>
        ))}
      </span>
    ),
  },
  columnaCifra("intentos"),
  columnaCifra("pendientes_cierre"),
  columnaCifra("entregados"),
  columnaCifra("entregas_sin_hoja"),
];

const FILAS: Record<PestanaIndicadores, (r: Reporte) => FilaIndicadores[]> = {
  repartidor: (r) => r.por_repartidor,
  municipio: (r) => r.por_municipio,
  cuenta: (r) => r.por_cuenta,
};
const PESTANAS = Object.keys(PESTANAS_INDICADORES) as PestanaIndicadores[];

const hayFilas = (r: Reporte) => PESTANAS.some((p) => FILAS[p](r).length > 0);

function TablaIndicadores({ pestana, filas }: { pestana: PestanaIndicadores; filas: FilaIndicadores[] }) {
  if (filas.length === 0) {
    return <EstadoLista estado="vacio" titulo={T.vacioTitulo} instruccion={T.vacioInstruccion} />;
  }
  const { pestana: etiqueta, columna } = PESTANAS_INDICADORES[pestana];
  return (
    <Tabla
      etiqueta={etiqueta}
      columnas={[{ clave: "nombre", titulo: columna, celda: (f) => f.nombre }, ...COLUMNAS]}
      filas={filas}
      // La fila no trae id y dos personas pueden llamarse igual.
      claveFila={(f) => String(filas.indexOf(f))}
      desplazable
      anchoMinimo="min-w-[76rem]"
    />
  );
}

/** Se monta con `key` por filtros: el fallo de un rango no se queda en otro. */
function Descarga({ filtros, habilitada }: { filtros: FiltrosIndicadores; habilitada: boolean }) {
  const enLinea = useEnLinea();
  const [fallo, setFallo] = useState<string | null>(null);
  const [descargando, setDescargando] = useState(false);

  function bajar() {
    setFallo(null);
    setDescargando(true);
    descargar(pedirIndicadoresXlsx(filtros), `indicadores-${filtros.desde}-a-${filtros.hasta}.xlsx`)
      .catch((e: unknown) => setFallo(textoErrorIndicadores(e, T.falloDescarga)))
      .finally(() => setDescargando(false));
  }

  return (
    <div className="flex flex-col gap-2 md:items-end">
      <Boton
        variante="secundario"
        ocupado={descargando}
        disabled={!habilitada || !enLinea || descargando}
        onClick={bajar}
      >
        {T.descargar}
      </Boton>
      {enLinea ? null : <p className="text-sm text-ink">{SIN_DESCARGA}</p>}
      {fallo ? <Aviso tipo="error">{fallo}</Aviso> : null}
    </div>
  );
}

/** Indicadores (D-10 a D-13): tres tablas por rango libre, con sus fórmulas y sin calificar a nadie. */
export default function Indicadores() {
  const { params, poner } = useParamsUrl();
  const porDefecto = rangoPorDefecto();
  const deLaUrl = (clave: "desde" | "hasta") => {
    const valor = params.get(clave);
    return valor && FECHA.test(valor) ? valor : porDefecto[clave];
  };
  // `cuenta_id` es el filtro; `cuenta` es la cuenta de trabajo del marco.
  const filtros = { desde: deLaUrl("desde"), hasta: deLaUrl("hasta"), cuenta_id: params.get("cuenta_id") || undefined };
  const pedida = params.get("tab");
  const pestana = PESTANAS.find((p) => p === pedida) ?? "repartidor";

  const [maximo, setMaximo] = useState<number>();
  const faltas = faltasDelRango(filtros.desde, filtros.hasta, porDefecto.hoy, maximo);
  const valido = !faltas.desde && !faltas.hasta;
  const cuentas = useCuentasAdmin(undefined, undefined);
  const consulta = useIndicadores(filtros, { activo: valido });
  if (consulta.data && consulta.data.maximo_dias !== maximo) setMaximo(consulta.data.maximo_dias);

  const reporte = valido && !consulta.isError ? consulta.data : undefined;
  const rechazo = faltasDeLaApi(consulta.error);
  const errores = valido ? rechazo : faltas;
  // Con un campo rechazado no hay nada que cargar ni que reintentar.
  const conTabla = valido && !rechazo.desde && !rechazo.hasta;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
          <p className="text-sm text-muted">{T.descripcion}</p>
        </div>
        <Descarga
          key={JSON.stringify(filtros)}
          filtros={filtros}
          habilitada={reporte !== undefined && hayFilas(reporte)}
        />
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-start">
        <div className="md:w-60">
          <Campo
            type="date"
            etiqueta={T.filtroDesde}
            value={filtros.desde}
            error={errores.desde}
            onChange={(e) => poner({ desde: e.target.value })}
          />
        </div>
        <div className="md:w-60">
          <Campo
            type="date"
            etiqueta={T.filtroHasta}
            value={filtros.hasta}
            max={porDefecto.hoy}
            error={errores.hasta}
            onChange={(e) => poner({ hasta: e.target.value })}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroCuenta}
            valor={filtros.cuenta_id ?? TODOS}
            alCambiar={(v) => poner({ cuenta_id: v === TODOS ? null : v })}
            opciones={[
              { valor: TODOS, texto: T.todas },
              ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
            ]}
          />
        </div>
      </div>
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      <Aviso tipo="info">{T.avisoUltimosDias}</Aviso>
      {reporte && reporte.no_derivables > 0 ? (
        <Aviso tipo="alerta">{textoSinLeer(reporte.no_derivables)}</Aviso>
      ) : null}
      <Pestanas
        valor={pestana}
        alCambiar={(v) => poner({ tab: v })}
        pestanas={PESTANAS.map((p) => ({
          valor: p,
          titulo: PESTANAS_INDICADORES[p].pestana,
          contenido: conTabla ? (
            <EstadoConsulta consulta={consulta} queCargar="los indicadores">
              {(r) => <TablaIndicadores pestana={p} filas={FILAS[p](r)} />}
            </EstadoConsulta>
          ) : null,
        }))}
      />
      <section className="flex flex-col gap-3">
        <h2 className="font-display text-xl font-bold text-navy-900">{T.tituloComoSeCalcula}</h2>
        <dl className="flex flex-col gap-3">
          {COMO_SE_CALCULA.map(([indicador, texto]) => (
            <div key={indicador}>
              <dt className="text-base font-bold text-ink">{indicador}</dt>
              <dd className="text-base text-ink">{texto}</dd>
            </div>
          ))}
        </dl>
      </section>
      <p className="text-sm text-muted">{NOTA_INDICADORES}</p>
    </div>
  );
}
