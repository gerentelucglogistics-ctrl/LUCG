import {
  Aviso,
  Boton,
  EstadoLista,
  InsigniaEstado,
  InsigniaMarca,
  Pestanas,
  Selector,
  TarjetaIndicador,
  type ColumnaTabla,
} from "@lucg/ui";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ListaPaginada, SinConector } from "../lib/componentes";
import { esCuentaSinConector } from "../lib/conector";
import {
  pedirVencimientosXlsx,
  useAccionesDevolucion,
  useNombreMunicipio,
  usePendientes,
  useResumen,
  useVencimientos,
  type RangoPendiente,
  type TipoVencimiento,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { textoControl } from "../lib/etiquetas";
import { fechaHora, textoMulta } from "../lib/formato";
import { ENLACE, SIN_CONEXION, SIN_DESCARGA, TODOS, textoFallo } from "../lib/textos";
import {
  rutaLoteDevolucion,
  TEXTOS_DEVOLVER,
  TEXTOS_TARJETA,
  TEXTOS_VENCIDOS_DEVOLUCION,
} from "../lib/textosDevolucion";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

type Pantalla = "pendientes" | "vencidos" | "vencidos-devolucion" | "tarde";
const PANTALLAS: Pantalla[] = ["pendientes", "vencidos", "vencidos-devolucion", "tarde"];
const RANGOS: RangoPendiente[] = ["0", "1", "2", "3-5", "6+"];

type Pendiente = NonNullable<ReturnType<typeof usePendientes>["data"]>["items"][number];
type Vencimiento = NonNullable<ReturnType<typeof useVencimientos>["data"]>["items"][number];

/** Parámetros de la URL: los filtros viven aquí y viajan como query a la API (regla 5). */
function useFiltros() {
  const { params, poner, posicion } = useParamsUrl();
  const pantalla = PANTALLAS.find((p) => p === params.get("tab")) ?? "pendientes";
  // T-00.3-54: un valor desconocido de la URL no llega a la API.
  const rango = RANGOS.find((r) => r === params.get("rango"));
  const vencido = params.get("vencido") === "si" ? true : params.get("vencido") === "no" ? false : undefined;
  return { pantalla, rango, vencido, posicion, poner };
}

function useEnlaceEnvio() {
  const { conCuenta } = useParamsUrl();
  return (id: string) => `/consola/envios/${id}${conCuenta}`;
}

/** Qué cambia en cada tipo de vencimiento. `Record` completo: un tipo nuevo de la API no compila sin su entrada. */
const VISTAS: Record<
  TipoVencimiento,
  {
    etiqueta: string;
    vacioTitulo: string;
    vacioInstruccion?: string;
    nota?: string;
    conEntregado?: boolean;
    conLote?: boolean;
  }
> = {
  VENCIDO: { etiqueta: "Envíos vencidos", vacioTitulo: "No hay envíos vencidos" },
  VENCIDO_EN_DEVOLUCION: {
    etiqueta: TEXTOS_VENCIDOS_DEVOLUCION.pestana,
    vacioTitulo: TEXTOS_VENCIDOS_DEVOLUCION.vacioTitulo,
    vacioInstruccion: TEXTOS_VENCIDOS_DEVOLUCION.vacioInstruccion,
    nota: TEXTOS_VENCIDOS_DEVOLUCION.nota,
    conLote: true,
  },
  TARDE: { etiqueta: "Entregados tarde", vacioTitulo: "No hay envíos entregados tarde", conEntregado: true },
};
const INSTRUCCION_VENCIDOS = "Cuando un envío pase su fecha límite aparecerá aquí con su retraso y su multa.";

function Marcas({ marcas, porDevolver = false }: { marcas: string[]; porDevolver?: boolean }) {
  if (marcas.length === 0 && !porDevolver) return "—";
  return (
    <span className="flex flex-wrap gap-1">
      {porDevolver ? <InsigniaMarca texto={TEXTOS_DEVOLVER.marcaPorDevolver} /> : null}
      {marcas.map((m) => (
        <InsigniaMarca key={m} texto={textoControl(m)} />
      ))}
    </span>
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
  const { conCuenta } = useParamsUrl();
  const verLote = useAccionesDevolucion().puede("devoluciones.ver");
  const vista = VISTAS[tipo];
  const [ocupado, setOcupado] = useState(false);
  const [falloDescarga, setFalloDescarga] = useState<string | null>(null);

  async function bajar() {
    if (!cuentaId) return;
    setOcupado(true);
    setFalloDescarga(null);
    try {
      await descargar(pedirVencimientosXlsx(cuentaId, tipo), "vencimientos.xlsx");
    } catch (e) {
      setFalloDescarga(textoFallo(e, "No pudimos descargar el archivo. Inténtalo de nuevo."));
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
    ...(vista.conEntregado
      ? [{ clave: "entregado", titulo: "Entregado", celda: (e: Vencimiento) => (e.entregado_en ? fechaHora(e.entregado_en) : "—") }]
      : []),
    { clave: "retraso", titulo: "Retraso", numerica: true, celda: (e) => `${e.dias_retraso} d (${e.retraso_horas} h)` },
    { clave: "multa", titulo: "Multa", numerica: true, celda: (e) => textoMulta(e.multa_estado, e.multa_monto) },
    { clave: "municipio", titulo: "Municipio", celda: (e) => municipio(e.municipio_codigo) },
    { clave: "marcas", titulo: "Marcas", celda: (e) => <Marcas marcas={e.marcas} porDevolver={e.por_devolver} /> },
    ...(vista.conLote
      ? [
          {
            clave: "lote",
            titulo: TEXTOS_VENCIDOS_DEVOLUCION.columnaLote,
            celda: (e: Vencimiento) => {
              if (e.lote_numero === null) return "—";
              const texto = TEXTOS_TARJETA.enlaceLote(e.lote_numero);
              return verLote && e.lote_id ? (
                <Link to={rutaLoteDevolucion(e.lote_id, conCuenta)} className={ENLACE}>
                  {texto}
                </Link>
              ) : (
                texto
              );
            },
          },
        ]
      : []),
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
      {vista.nota ? <p className="text-sm text-ink">{vista.nota}</p> : null}
      <ListaPaginada
        consulta={consulta}
        columnas={columnas}
        claveFila={(e) => e.envio_id}
        etiqueta={vista.etiqueta}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={{ titulo: vista.vacioTitulo, instruccion: vista.vacioInstruccion ?? INSTRUCCION_VENCIDOS }}
      />
    </div>
  );
}

/** Tablero IMILE (D-01.3): indicadores de GET /seguimiento/resumen; la web solo los presenta (regla 5). */
export default function Tablero() {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { pantalla, poner } = useFiltros();
  const { conCuenta } = useParamsUrl();
  const { cuentaId, cuenta } = useCuenta();
  const resumen = useResumen(cuentaId);
  const r = resumen.data;

  const botonCargar = <Boton onClick={() => navegar(`/consola/imile/carga${conCuenta}`)}>Cargar archivo</Boton>;

  function contenido() {
    // Sin conexión se evalúa antes que isPending: una consulta pausada queda pending y mostraría el esqueleto.
    if (!enLinea && !r) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (esCuentaSinConector(resumen.error)) return <SinConector />;
    if (resumen.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el resumen de IMILE. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void resumen.refetch()}
        />
      );
    }
    if (!r) return <EstadoLista estado="cargando" forma="tarjetas" />;

    const sinCifras =
      r.ultima_entrega_importada === null &&
      r.pendientes === 0 &&
      r.vencidos === 0 &&
      (r.vencidos_en_devolucion ?? 0) === 0 &&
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

    const multa = textoMulta(r.multa.estado, r.multa.total, r.multa.leyenda);
    // Una API anterior al grupo (durante un despliegue) no trae el campo: ni tarjeta en 0, ni «incluye», ni la
    // pestaña, cuyo tipo esa API rechaza.
    const enDevolucion: number | undefined = r.vencidos_en_devolucion;
    const conGrupo = enDevolucion !== undefined;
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
          {!conGrupo ? null : (
            <div data-testid="indicador-vencidos-devolucion" className="contents">
              <TarjetaIndicador etiqueta={TEXTOS_VENCIDOS_DEVOLUCION.tarjeta} cifra={String(enDevolucion)} />
            </div>
          )}
          <div data-testid="indicador-tarde" className="contents">
            <TarjetaIndicador etiqueta="Entregados tarde" cifra={String(r.entregados_tarde)} />
          </div>
          <div data-testid="indicador-sin-plazo" className="contents">
            <TarjetaIndicador etiqueta="Sin plazo" cifra={String(r.sin_plazo)} detalle="Envíos sin llegada importada" />
          </div>
          <div data-testid="indicador-multa" className="contents">
            <TarjetaIndicador
              etiqueta="Multa estimada"
              cifra={multa}
              detalle={conGrupo ? TEXTOS_VENCIDOS_DEVOLUCION.detalleMulta : undefined}
            />
          </div>
        </div>
        <Pestanas
          valor={pantalla === "vencidos-devolucion" && !conGrupo ? "vencidos" : pantalla}
          alCambiar={(v) => poner({ tab: v, rango: null, vencido: null, posicion: null })}
          pestanas={[
            { valor: "pendientes", titulo: "Pendientes", contenido: <VistaPendientes cuentaId={cuentaId} porRango={r.pendientes_por_rango} /> },
            { valor: "vencidos", titulo: "Vencidos", contenido: <VistaVencimientos cuentaId={cuentaId} tipo="VENCIDO" /> },
            ...(conGrupo
              ? [
                  {
                    valor: "vencidos-devolucion",
                    titulo: TEXTOS_VENCIDOS_DEVOLUCION.pestana,
                    contenido: <VistaVencimientos cuentaId={cuentaId} tipo="VENCIDO_EN_DEVOLUCION" />,
                  },
                ]
              : []),
            { valor: "tarde", titulo: "Entregados tarde", contenido: <VistaVencimientos cuentaId={cuentaId} tipo="TARDE" /> },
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
