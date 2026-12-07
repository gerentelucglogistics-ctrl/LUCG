import {
  Aviso,
  Boton,
  EstadoLista,
  Paginador,
  Selector,
  Tabla,
  TarjetaIndicador,
  type ColumnaTabla,
} from "@lucg/ui";
import { useState, type ReactNode } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  LIMITE_PAGINA,
  pedirExportableCsv,
  pedirExportableXlsx,
  periodoPorDefecto,
  useCargos,
  useMunicipios,
  usePeriodos,
  useResumenLiquidacion,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { textoConceptoCargo } from "../lib/etiquetas";
import { fechaHora, mesTexto, pesos } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const SIN_DESCARGA = "La descarga no está disponible sin conexión.";
const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

type Resumen = NonNullable<ReturnType<typeof useResumenLiquidacion>["data"]>;
type FilaRepartidor = Resumen["por_repartidor"][number];
type Cargo = NonNullable<ReturnType<typeof useCargos>["data"]>["items"][number];

function SinPeriodos() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Liquidación</h1>
      <EstadoLista
        estado="vacio"
        titulo="Aún no hay periodos de liquidación"
        instruccion="Aún no hay periodos de liquidación. Se crean al importar entregas."
      />
    </div>
  );
}

/** `/consola/liquidacion` sin periodo: el ABIERTO más reciente o, si no queda ninguno, el más reciente (solo lectura). */
function LiquidacionSinPeriodo() {
  const enLinea = useEnLinea();
  const { search } = useLocation();
  const periodos = usePeriodos();
  const d = periodos.data;
  if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
  if (periodos.isError) {
    return (
      <EstadoLista
        estado="error"
        mensaje="No pudimos cargar los periodos. Revisa la conexión y toca «Reintentar»."
        alReintentar={() => void periodos.refetch()}
      />
    );
  }
  if (!d) return <EstadoLista estado="cargando" forma="tabla" />;
  const destino = periodoPorDefecto(d, "abierto-mas-reciente");
  if (destino === undefined) return <SinPeriodos />;
  return <Navigate replace to={`/consola/liquidacion/${destino}${search}`} />;
}

function DetalleCargos({ periodo, repartidor, nombre, cuentaId }: { periodo: string; repartidor: string; nombre: string; cuentaId: string | undefined }) {
  const enLinea = useEnLinea();
  const [posicion, setPosicion] = useState(0);
  const consulta = useCargos(periodo, repartidor, cuentaId, posicion);
  const municipios = useMunicipios();
  const nombres = new Map((municipios.data ?? []).map((m) => [m.codigo, m.nombre]));
  const d = consulta.data;

  const columnas: ColumnaTabla<Cargo>[] = [
    { clave: "fecha", titulo: "Fecha de entrega", celda: (c) => c.fecha_entrega },
    { clave: "concepto", titulo: "Concepto", celda: (c) => textoConceptoCargo(c.concepto) },
    {
      clave: "municipio",
      titulo: "Municipio",
      celda: (c) => (c.municipio_codigo === null ? "—" : (nombres.get(c.municipio_codigo) ?? c.municipio_codigo)),
    },
    { clave: "cantidad", titulo: "Cantidad", numerica: true, celda: (c) => String(c.cantidad) },
    { clave: "unitario", titulo: "Valor unitario", numerica: true, celda: (c) => pesos(c.valor_unitario) },
    { clave: "valor", titulo: "Valor", numerica: true, celda: (c) => pesos(c.valor) },
    {
      clave: "marca",
      titulo: "Marca",
      celda: (c) =>
        [c.revierte_cargo_id ? "Reverso" : null, c.de_periodo_anterior ? "De un periodo anterior" : null]
          .filter((m) => m !== null)
          .join(", ") || "—",
    },
  ];

  let cuerpo: ReactNode;
  if (!enLinea && !d) cuerpo = <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
  else if (consulta.isError) {
    cuerpo = (
      <EstadoLista
        estado="error"
        mensaje="No pudimos cargar los cargos. Revisa la conexión y toca «Reintentar»."
        alReintentar={() => void consulta.refetch()}
      />
    );
  } else if (!d) cuerpo = <EstadoLista estado="cargando" forma="tabla" />;
  else if (d.items.length === 0) {
    cuerpo = (
      <EstadoLista
        estado="vacio"
        titulo="Este repartidor aún no tiene cargos en el periodo"
        instruccion="Los cargos se generan después de importar sus entregas y de que tengan tarifa."
      />
    );
  } else {
    cuerpo = (
      <div className="flex flex-col gap-4">
        <Tabla etiqueta={`Cargos de ${nombre}`} columnas={columnas} filas={d.items} claveFila={(c) => c.id} />
        <Paginador total={d.total} posicion={d.posicion} limite={d.limite || LIMITE_PAGINA} alCambiar={setPosicion} />
      </div>
    );
  }
  return (
    <section className="flex flex-col gap-3" aria-label={`Detalle de ${nombre}`}>
      <h2 className="text-xl font-bold text-navy-900">Detalle de {nombre}</h2>
      {cuerpo}
    </section>
  );
}

function LiquidacionPeriodo({ periodo }: { periodo: string }) {
  const enLinea = useEnLinea();
  const navegar = useNavigate();
  const { search } = useLocation();
  const [params, setParams] = useSearchParams();
  const { cuentaId } = useCuenta();
  const periodos = usePeriodos();
  const consulta = useResumenLiquidacion(periodo, cuentaId);
  const [falloDescarga, setFalloDescarga] = useState(false);
  const d = consulta.data;
  const seleccionado = params.get("repartidor");
  const delPeriodo = periodos.data?.find((p) => p.periodo === periodo);
  const cerrado = (d?.estado ?? delPeriodo?.estado) === "CERRADO";
  const cerradoEn = d?.cerrado_en ?? delPeriodo?.cerrado_en ?? null;
  const huella = d?.huella ?? delPeriodo?.huella ?? null;
  const generando = d?.por_repartidor.some((r) => r.entregas_por_generar > 0) === true;

  function elegir(id: string | null) {
    const siguiente = new URLSearchParams(params);
    if (id === null) siguiente.delete("repartidor");
    else siguiente.set("repartidor", id);
    setParams(siguiente, { replace: true });
  }

  function irA(nuevo: string) {
    const siguiente = new URLSearchParams(params);
    siguiente.delete("repartidor");
    const resto = siguiente.toString();
    navegar(`/consola/liquidacion/${nuevo}${resto ? `?${resto}` : ""}`);
  }
  const opcionesPeriodo = [...(periodos.data ?? [{ periodo, estado: "ABIERTO" as const }])]
    .sort((a, b) => b.periodo.localeCompare(a.periodo))
    .map((p) => ({ valor: p.periodo, texto: `${mesTexto(p.periodo)} (${p.estado === "CERRADO" ? "cerrado" : "abierto"})` }));

  function bajar(tipo: "xlsx" | "csv") {
    setFalloDescarga(false);
    const sufijo = cerrado ? "" : "-borrador";
    const pedido = tipo === "xlsx" ? pedirExportableXlsx(periodo) : pedirExportableCsv(periodo);
    descargar(pedido, `liquidacion-${periodo}${sufijo}.${tipo}`).catch(() => setFalloDescarga(true));
  }

  const columnas: ColumnaTabla<FilaRepartidor>[] = [
    {
      clave: "repartidor",
      titulo: "Repartidor",
      celda: (f) => (
        <span className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="min-h-tactil text-left text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco"
            aria-expanded={seleccionado === f.repartidor_id}
            onClick={() => elegir(seleccionado === f.repartidor_id ? null : f.repartidor_id)}
          >
            {f.nombre}
          </button>
          {f.sin_documento ? (
            <span className="inline-flex h-6 items-center rounded-full bg-estado-alerta-fondo px-2 text-sm font-bold text-ink">
              sin documento
            </span>
          ) : null}
        </span>
      ),
    },
    { clave: "liquidadas", titulo: "Liquidables", numerica: true, celda: (f) => String(f.entregas_liquidadas) },
    { clave: "sin-tarifa", titulo: "Sin tarifa", numerica: true, celda: (f) => String(f.entregas_sin_tarifa) },
    { clave: "anterior", titulo: "De periodo anterior", numerica: true, celda: (f) => String(f.de_periodo_anterior) },
    { clave: "reversos", titulo: "Reversos", numerica: true, celda: (f) => String(f.reversos) },
    { clave: "valor", titulo: "Valor bruto", numerica: true, celda: (f) => pesos(f.valor_bruto) },
  ];

  function cuerpo(): ReactNode {
    if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (consulta.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar la liquidación. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void consulta.refetch()}
        />
      );
    }
    if (!d) return <EstadoLista estado="cargando" forma="tabla" />;
    const sinEntregas =
      d.por_repartidor.length === 0 && d.no_liquidables.entregas === 0 && d.pendientes.entregas === 0 && d.no_entregados.entregas === 0;
    if (sinEntregas) {
      return (
        <EstadoLista
          estado="vacio"
          titulo={`No hay entregas para liquidar en ${mesTexto(periodo)}`}
          instruccion="Importa el archivo de entregas del mes para calcular la liquidación."
          accion={
            <Link to={`/consola/imile/carga${search}`} className={ENLACE}>
              Cargar archivo
            </Link>
          }
        />
      );
    }
    const elegido = d.por_repartidor.find((r) => r.repartidor_id === seleccionado);
    return (
      <>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <TarjetaIndicador etiqueta="No liquidables" cifra={String(d.no_liquidables.entregas)} detalle={`${d.no_liquidables.das} DA`} />
          <TarjetaIndicador etiqueta="Pendientes de equivalencia" cifra={String(d.pendientes.entregas)} detalle={`${d.pendientes.das} DA`} />
          <TarjetaIndicador etiqueta="No entregados" cifra={String(d.no_entregados.entregas)} detalle={`${d.no_entregados.das} DA`} />
        </div>
        {d.pendientes.entregas > 0 ? (
          <Aviso
            tipo="alerta"
            accion={
              <Link to={`/consola/imile/equivalencias${search}`} className={ENLACE}>
                Revisar equivalencias
              </Link>
            }
          >
            {d.pendientes.entregas} entregas no se liquidan porque su DA no tiene equivalencia confirmada.
          </Aviso>
        ) : null}
        <Tabla etiqueta="Liquidación por repartidor" columnas={columnas} filas={d.por_repartidor} claveFila={(f) => f.repartidor_id} />
        <p className="text-sm text-ink">Descuentos: {d.descuentos.leyenda}.</p>
        {elegido ? (
          <DetalleCargos key={elegido.repartidor_id} periodo={periodo} repartidor={elegido.repartidor_id} nombre={elegido.nombre} cuentaId={cuentaId} />
        ) : null}
      </>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Liquidación · {mesTexto(periodo)}</h1>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Boton variante="secundario" disabled={!enLinea || !d} onClick={() => bajar("xlsx")}>
            Descargar .xlsx
          </Boton>
          <Boton variante="secundario" disabled={!enLinea || !d} onClick={() => bajar("csv")}>
            Descargar .csv
          </Boton>
        </div>
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_DESCARGA}</p> : null}
      <div className="md:w-60">
        <Selector
          etiqueta="Periodo"
          valor={periodo}
          alCambiar={irA}
          opciones={opcionesPeriodo}
        />
      </div>
      <Aviso tipo="info">
        El reporte IMILE cuenta las entregas por mes de entrega y la liquidación, por periodo de destino. Después del primer
        cierre pueden diferir.
      </Aviso>
      {cerrado ? (
        <Aviso tipo="ok">
          <span className="block">
            Cerrado{cerradoEn ? ` el ${fechaHora(cerradoEn)}` : ""}. La liquidación de este periodo no cambia.
          </span>
          {huella ? (
            <span className="block">
              Huella: <code className="break-all">{huella}</code>
            </span>
          ) : null}
        </Aviso>
      ) : (
        <Aviso tipo="info">Borrador: el periodo sigue abierto y las cifras pueden cambiar.</Aviso>
      )}
      {generando ? <Aviso tipo="info">Generando cargos… Esta pantalla se actualiza sola.</Aviso> : null}
      {falloDescarga ? <Aviso tipo="error">No pudimos descargar el archivo. Inténtalo de nuevo.</Aviso> : null}
      <Link to={`/consola/imile/cierre/${periodo}${search}`} className={ENLACE}>
        Ir al cierre del mes
      </Link>
      {cuerpo()}
    </div>
  );
}

/** Liquidación por periodo (D-01.7): lo que calcula la API; la web no suma ni decide. */
export default function Liquidacion() {
  const { periodo } = useParams();
  return periodo ? <LiquidacionPeriodo periodo={periodo} /> : <LiquidacionSinPeriodo />;
}
