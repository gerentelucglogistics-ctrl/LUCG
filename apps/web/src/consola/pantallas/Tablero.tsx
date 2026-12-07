import {
  Aviso,
  Boton,
  EstadoLista,
  InsigniaEstado,
  InsigniaMarca,
  Paginador,
  Pestanas,
  Selector,
  Tabla,
  TarjetaIndicador,
  type ColumnaTabla,
} from "@lucg/ui";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import {
  pedirVencimientosXlsx,
  useMunicipios,
  usePendientes,
  useResumen,
  useVencimientos,
  LIMITE_PAGINA,
  type RangoPendiente,
  type TipoVencimiento,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { ErrorApi } from "../lib/errores";
import { textoMarca } from "../lib/etiquetas";
import { fechaHora, pesos } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const POR_CONFIRMAR = "por confirmar: gerencia";
const SIN_DESCARGA = "La descarga no está disponible sin conexión.";

type Pantalla = "pendientes" | "vencidos" | "tarde";
const PANTALLAS: Pantalla[] = ["pendientes", "vencidos", "tarde"];
const RANGOS: RangoPendiente[] = ["0", "1", "2", "3-5", "6+"];
const TIPO_DE: Record<Exclude<Pantalla, "pendientes">, TipoVencimiento> = { vencidos: "VENCIDO", tarde: "TARDE" };
const TODOS = "todos";

const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

type Pendiente = NonNullable<ReturnType<typeof usePendientes>["data"]>["items"][number];
type Vencimiento = NonNullable<ReturnType<typeof useVencimientos>["data"]>["items"][number];

/** Parámetros de la URL: los filtros viven aquí y viajan como query a la API (regla 5). */
function useFiltros() {
  const [params, setParams] = useSearchParams();
  const pantalla = PANTALLAS.find((p) => p === params.get("tab")) ?? "pendientes";
  // T-00.3-54: un valor desconocido de la URL no llega a la API.
  const rango = RANGOS.find((r) => r === params.get("rango"));
  const vencido = params.get("vencido") === "si" ? true : params.get("vencido") === "no" ? false : undefined;
  const posicion = Math.max(0, Number.parseInt(params.get("posicion") ?? "0", 10) || 0);

  function poner(cambios: Record<string, string | null>) {
    const siguiente = new URLSearchParams(params);
    for (const [clave, valor] of Object.entries(cambios)) {
      if (valor === null) siguiente.delete(clave);
      else siguiente.set(clave, valor);
    }
    setParams(siguiente, { replace: true });
  }
  return { pantalla, rango, vencido, posicion, poner };
}

function useEnlaceEnvio() {
  const [params] = useSearchParams();
  const cuenta = params.get("cuenta");
  return (id: string) => `/consola/envios/${id}${cuenta ? `?cuenta=${cuenta}` : ""}`;
}

function textoMulta(estado: "CALCULADA" | "POR_CONFIRMAR", monto: string | null) {
  return estado === "CALCULADA" && monto !== null ? pesos(monto) : POR_CONFIRMAR;
}

function useNombreMunicipio() {
  const municipios = useMunicipios();
  const nombres = new Map((municipios.data ?? []).map((m) => [m.codigo, m.nombre]));
  return (codigo: string | null) => (codigo === null ? "—" : (nombres.get(codigo) ?? codigo));
}

function Marcas({ marcas }: { marcas: string[] }) {
  if (marcas.length === 0) return "—";
  return (
    <span className="flex flex-wrap gap-1">
      {marcas.map((m) => (
        <InsigniaMarca key={m} texto={textoMarca(m)} />
      ))}
    </span>
  );
}

function ListaPaginada<T>({
  consulta,
  enLinea,
  vacio,
  filas,
  columnas,
  claveFila,
  etiqueta,
  alPaginar,
}: {
  consulta: { isError: boolean; refetch: () => unknown; data?: { total: number; posicion: number; limite: number } };
  enLinea: boolean;
  vacio: { titulo: string; instruccion: string; accion?: ReactNode };
  filas: T[] | undefined;
  columnas: ColumnaTabla<T>[];
  claveFila: (f: T) => string;
  etiqueta: string;
  alPaginar: (posicion: number) => void;
}) {
  const d = consulta.data;
  if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
  if (consulta.isError) {
    return (
      <EstadoLista
        estado="error"
        mensaje={`No pudimos cargar ${etiqueta.toLowerCase()}. Revisa la conexión y toca «Reintentar».`}
        alReintentar={() => void consulta.refetch()}
      />
    );
  }
  if (!d || !filas) return <EstadoLista estado="cargando" forma="tabla" />;
  if (filas.length === 0) return <EstadoLista estado="vacio" titulo={vacio.titulo} instruccion={vacio.instruccion} accion={vacio.accion} />;
  return (
    <div className="flex flex-col gap-4">
      <Tabla etiqueta={etiqueta} columnas={columnas} filas={filas} claveFila={claveFila} />
      <Paginador total={d.total} posicion={d.posicion} limite={d.limite || LIMITE_PAGINA} alCambiar={alPaginar} />
    </div>
  );
}

function VistaPendientes({
  cuentaId,
  porRango,
}: {
  cuentaId: string | undefined;
  porRango: Record<string, number>;
}) {
  const { rango, vencido, posicion, poner } = useFiltros();
  const enLinea = useEnLinea();
  const consulta = usePendientes(cuentaId, { rango, vencido, posicion });
  const enlace = useEnlaceEnvio();
  const municipio = useNombreMunicipio();
  const hayFiltros = rango !== undefined || vencido !== undefined;
  const limpiar = () => poner({ rango: null, vencido: null, posicion: null });

  const columnas: ColumnaTabla<Pendiente>[] = [
    {
      clave: "guia",
      titulo: "Guía IMILE",
      celda: (e) => (
        <Link to={enlace(e.envio_id)} className={ENLACE}>
          {e.guia ?? e.guia_lucg}
        </Link>
      ),
    },
    { clave: "estado", titulo: "Estado", celda: (e) => <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} /> },
    { clave: "llegada", titulo: "Llegada", celda: (e) => (e.llegada ? fechaHora(e.llegada) : "—") },
    { clave: "limite", titulo: "Fecha límite", celda: (e) => (e.fecha_limite ? fechaHora(e.fecha_limite) : "Sin plazo") },
    {
      clave: "antiguedad",
      titulo: "Antigüedad",
      numerica: true,
      celda: (e) => (e.dias_antiguedad === null ? "—" : `${e.dias_antiguedad} d`),
    },
    {
      clave: "plazo",
      titulo: "Plazo",
      celda: (e) =>
        e.vencido ? (
          <span className="inline-flex h-6 items-center rounded-full bg-estado-error-fondo px-2 text-sm font-bold text-estado-error">
            Vencido
          </span>
        ) : (
          "Dentro del plazo"
        ),
    },
    { clave: "municipio", titulo: "Municipio", celda: (e) => municipio(e.municipio_codigo) },
    { clave: "marcas", titulo: "Marcas", celda: (e) => <Marcas marcas={e.marcas} /> },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-5">
        {Object.entries(porRango).map(([clave, cifra]) => (
          <div key={clave} data-testid={`rango-${clave}`} className="contents">
            <TarjetaIndicador
              etiqueta={`${clave} días`}
              cifra={String(cifra)}
              detalle={rango === clave ? "Filtro activo" : undefined}
              alActivar={() => poner({ rango: clave, posicion: null })}
            />
          </div>
        ))}
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta="Plazo"
            valor={vencido === undefined ? TODOS : vencido ? "si" : "no"}
            alCambiar={(v) => poner({ vencido: v === TODOS ? null : v, posicion: null })}
            opciones={[
              { valor: TODOS, texto: "Todos" },
              { valor: "si", texto: "Solo vencidos" },
              { valor: "no", texto: "Dentro del plazo" },
            ]}
          />
        </div>
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </div>
      <ListaPaginada
        consulta={consulta}
        enLinea={enLinea}
        filas={consulta.data?.items}
        columnas={columnas}
        claveFila={(e) => e.envio_id}
        etiqueta="Pendientes de IMILE"
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={{
          titulo: "Ningún envío pendiente coincide",
          instruccion: "Cambia el rango o el plazo, o limpia los filtros.",
          accion: hayFiltros ? (
            <Boton variante="secundario" onClick={limpiar}>
              Limpiar filtros
            </Boton>
          ) : undefined,
        }}
      />
    </div>
  );
}

function VistaVencimientos({ cuentaId, tipo }: { cuentaId: string | undefined; tipo: TipoVencimiento }) {
  const { posicion, poner } = useFiltros();
  const enLinea = useEnLinea();
  const consulta = useVencimientos(cuentaId, tipo, posicion);
  const enlace = useEnlaceEnvio();
  const municipio = useNombreMunicipio();
  const [ocupado, setOcupado] = useState(false);
  const [falloDescarga, setFalloDescarga] = useState<string | null>(null);

  async function bajar() {
    if (!cuentaId) return;
    setOcupado(true);
    setFalloDescarga(null);
    try {
      await descargar(pedirVencimientosXlsx(cuentaId, tipo), "vencimientos.xlsx");
    } catch (e) {
      setFalloDescarga(e instanceof ErrorApi && e.detalle ? e.detalle : "No pudimos descargar el archivo. Inténtalo de nuevo.");
    } finally {
      setOcupado(false);
    }
  }

  const columnas: ColumnaTabla<Vencimiento>[] = [
    {
      clave: "guia",
      titulo: "Guía IMILE",
      celda: (e) => (
        <Link to={enlace(e.envio_id)} className={ENLACE}>
          {e.guia ?? e.guia_lucg}
        </Link>
      ),
    },
    { clave: "estado", titulo: "Estado", celda: (e) => <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} /> },
    { clave: "limite", titulo: "Fecha límite", celda: (e) => fechaHora(e.fecha_limite) },
    ...(tipo === "TARDE"
      ? [{ clave: "entregado", titulo: "Entregado", celda: (e: Vencimiento) => (e.entregado_en ? fechaHora(e.entregado_en) : "—") }]
      : []),
    { clave: "retraso", titulo: "Retraso", numerica: true, celda: (e) => `${e.dias_retraso} d (${e.retraso_horas} h)` },
    { clave: "multa", titulo: "Multa", numerica: true, celda: (e) => textoMulta(e.multa_estado, e.multa_monto) },
    { clave: "municipio", titulo: "Municipio", celda: (e) => municipio(e.municipio_codigo) },
    { clave: "marcas", titulo: "Marcas", celda: (e) => <Marcas marcas={e.marcas} /> },
  ];

  const multa = consulta.data?.multa;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-2 md:flex-row md:items-center md:justify-between">
        {multa ? (
          <p className="text-base text-ink">
            Multa del conjunto: <strong data-testid="multa-conjunto">{textoMulta(multa.estado, multa.total)}</strong>
          </p>
        ) : (
          <span />
        )}
        <div className="flex flex-col items-start gap-1 md:items-end">
          <Boton variante="secundario" onClick={() => void bajar()} disabled={!enLinea} ocupado={ocupado}>
            Descargar .xlsx
          </Boton>
          {enLinea ? null : <span className="text-sm text-muted">{SIN_DESCARGA}</span>}
        </div>
      </div>
      {falloDescarga ? <Aviso tipo="error">{falloDescarga}</Aviso> : null}
      <ListaPaginada
        consulta={consulta}
        enLinea={enLinea}
        filas={consulta.data?.items}
        columnas={columnas}
        claveFila={(e) => e.envio_id}
        etiqueta={tipo === "VENCIDO" ? "Envíos vencidos" : "Entregados tarde"}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={{
          titulo: tipo === "VENCIDO" ? "No hay envíos vencidos" : "No hay envíos entregados tarde",
          instruccion: "Cuando un envío pase su fecha límite aparecerá aquí con su retraso y su multa.",
        }}
      />
    </div>
  );
}

/** Tablero IMILE (D-01.3): indicadores de GET /seguimiento/resumen; la web solo los presenta (regla 5). */
export default function Tablero() {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { pantalla, poner } = useFiltros();
  const { cuentaId, cuenta, cuentas } = useCuenta();
  const resumen = useResumen(cuentaId);
  const r = resumen.data;

  const botonCargar = <Boton onClick={() => navegar("/consola/imile/carga")}>Cargar archivo</Boton>;

  function contenido() {
    // Sin conexión se evalúa antes que isPending: una consulta pausada queda pending y mostraría el esqueleto.
    if (!enLinea && !r) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (cuentas.isError || resumen.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el resumen de IMILE. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void Promise.all([cuentas.refetch(), cuentaId ? resumen.refetch() : undefined])}
        />
      );
    }
    if (cuentas.isSuccess && cuentas.data.length === 0) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="No hay una cuenta IMILE configurada"
          instruccion="Sigue el runbook de arranque para crear la cuenta y su contrato."
        />
      );
    }
    if (!r) return <EstadoLista estado="cargando" forma="tarjetas" />;

    const sinCifras =
      r.ultima_entrega_importada === null &&
      r.pendientes === 0 &&
      r.vencidos === 0 &&
      r.entregados_tarde === 0 &&
      r.sin_plazo === 0;
    if (sinCifras) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Aún no hay envíos de IMILE"
          instruccion="Carga un archivo de llegada o de entregas para ver los pendientes."
          accion={botonCargar}
        />
      );
    }

    const multa = r.multa.estado === "CALCULADA" && r.multa.total !== null ? pesos(r.multa.total) : (r.multa.leyenda ?? POR_CONFIRMAR);
    return (
      <>
        {r.ultima_entrega_importada ? (
          <Aviso tipo="info">Última entrega importada: {fechaHora(r.ultima_entrega_importada)} (hora de Bogotá)</Aviso>
        ) : (
          <Aviso tipo="alerta">Aún no hay entregas importadas</Aviso>
        )}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div data-testid="indicador-pendientes" className="contents">
            <TarjetaIndicador etiqueta="Pendientes de entrega" cifra={String(r.pendientes)} />
          </div>
          <div data-testid="indicador-vencidos" className="contents">
            <TarjetaIndicador etiqueta="Vencidos" cifra={String(r.vencidos)} />
          </div>
          <div data-testid="indicador-tarde" className="contents">
            <TarjetaIndicador etiqueta="Entregados tarde" cifra={String(r.entregados_tarde)} />
          </div>
          <div data-testid="indicador-sin-plazo" className="contents">
            <TarjetaIndicador etiqueta="Sin plazo" cifra={String(r.sin_plazo)} detalle="Envíos sin llegada importada" />
          </div>
          <div data-testid="indicador-multa" className="contents">
            <TarjetaIndicador etiqueta="Multa estimada" cifra={multa} />
          </div>
        </div>
        <Pestanas
          valor={pantalla}
          alCambiar={(v) => poner({ tab: v, rango: null, vencido: null, posicion: null })}
          pestanas={[
            { valor: "pendientes", titulo: "Pendientes", contenido: <VistaPendientes cuentaId={cuentaId} porRango={r.pendientes_por_rango} /> },
            { valor: "vencidos", titulo: "Vencidos", contenido: <VistaVencimientos cuentaId={cuentaId} tipo={TIPO_DE.vencidos} /> },
            { valor: "tarde", titulo: "Entregados tarde", contenido: <VistaVencimientos cuentaId={cuentaId} tipo={TIPO_DE.tarde} /> },
          ]}
        />
      </>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Tablero IMILE</h1>
        {botonCargar}
      </div>
      {cuenta && !cuenta.contrato_vigente ? <Aviso tipo="alerta">La cuenta no tiene contrato vigente</Aviso> : null}
      {contenido()}
    </div>
  );
}
