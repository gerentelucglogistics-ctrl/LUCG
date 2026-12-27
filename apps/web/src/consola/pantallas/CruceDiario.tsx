import { Aviso, Boton, EstadoLista, InsigniaMarca, Selector, Tabla, type ColumnaTabla, type TipoAviso } from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { EstadoConsulta, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import { useDiaCruce, useDiferenciasCruce, useYo } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaHoraCorta } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import {
  avisoDelDia,
  efectoDia,
  entradaHistorial,
  lineaEntregasSinHoja,
  lineaReconteo,
  lineasArchivo,
  lineasPlataforma,
  TEXTOS_DIA_CRUCE as T,
  textoConcepto,
  textoSituacionCruce,
  type DetalleDiaCruce,
  type DiferenciaCruce,
  type SituacionCruce,
} from "../lib/textosCruce";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";
import { ResultadoCruceInsignia } from "./CrucesDiarios";
import { DialogoAnotarCausa, DialogoCorregirCausa, DialogoErrorCorregido } from "./DialogosCruce";

// Solo presentación (regla 5): resultado, cifras, diferencias y acciones permitidas los da la API. De cada diferencia se
// muestran la guía y los estados, nunca datos del destinatario (T-4.4-45).

const CAJA = "rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta";
const ENLACE_BLOQUE = `${ENLACE} inline-flex min-h-tactil items-center`;
// Una fila ilegible o rechazada puede traer una guía muy larga: se parte y no aplasta las demás columnas.
const GUIA = "tabular-nums [overflow-wrap:anywhere] md:min-w-44 md:max-w-72";
const D = T.diferencias;
const C = D.columnas;

/** `AAAA-MM-DD` de un día que existe. */
function esDia(valor: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(valor)) return false;
  const fecha = new Date(`${valor}T00:00:00Z`);
  return !Number.isNaN(fecha.getTime()) && fecha.toISOString().startsWith(valor);
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section aria-label={titulo} className={`flex flex-col gap-3 ${CAJA}`}>
      <h2 className="font-display text-xl font-bold text-navy-900">{titulo}</h2>
      {children}
    </section>
  );
}

function Archivos({ dia }: { dia: DetalleDiaCruce }) {
  const { conCuenta } = useParamsUrl();
  return (
    <Seccion titulo={T.archivos.titulo}>
      <dl className="grid gap-4 md:grid-cols-2">
        {(["LLEGADA", "ENTREGAS"] as const).map((tipo) => {
          const archivos = dia.archivos.filter((a) => a.tipo === tipo);
          return (
            <div key={tipo} className="flex min-w-0 flex-col gap-2">
              <dt className="text-sm font-bold text-muted">{T.archivos[tipo]}</dt>
              {archivos.length === 0 ? <dd className="text-base text-ink">{T.archivos.sinCargar}</dd> : null}
              {archivos.map((a) => {
                const nombre = a.nombre ?? "Sin nombre";
                return (
                  <dd key={a.importacion_id} className="flex flex-col items-start text-base text-ink">
                    <span className="max-w-full break-all">{nombre}</span>
                    <span className="text-sm text-muted">{T.archivos.cargado(a.cargado_en)}</span>
                    <Link
                      to={`/consola/imile/importaciones/${a.importacion_id}${conCuenta}`}
                      aria-label={`${T.archivos.verImportacion} de ${nombre}`}
                      className={ENLACE_BLOQUE}
                    >
                      {T.archivos.verImportacion}
                    </Link>
                  </dd>
                );
              })}
            </div>
          );
        })}
      </dl>
    </Seccion>
  );
}

type Comparacion = DetalleDiaCruce["comparacion"][number];
const K = T.comparacion.columnas;
const columnasComparacion: ColumnaTabla<Comparacion>[] = [
  { clave: "concepto", titulo: K.concepto, celda: (f) => textoConcepto(f.concepto) },
  {
    clave: "archivo",
    titulo: K.archivo,
    subtitulo: T.comparacion.subtitulos.archivo,
    numerica: true,
    celda: (f) => f.archivo,
  },
  { clave: "plataforma", titulo: K.plataforma, numerica: true, celda: (f) => f.plataforma },
  {
    clave: "propios",
    titulo: K.propios,
    subtitulo: T.comparacion.subtitulos.propios,
    numerica: true,
    celda: (f) => f.propios ?? "—",
  },
  { clave: "diferencias", titulo: K.diferencias, numerica: true, celda: (f) => f.diferencias },
];

/** Las tres fuentes lado a lado (D-09). Las mediciones que no guardaban los totales solo traen el reconteo. */
function ComparacionDelDia({ dia }: { dia: DetalleDiaCruce }) {
  return (
    <Seccion titulo={T.comparacion.titulo}>
      {dia.comparacion.length > 0 ? (
        <>
          <Tabla
            etiqueta={T.comparacion.titulo}
            columnas={columnasComparacion}
            filas={dia.comparacion}
            claveFila={(f) => f.concepto}
          />
          <p className="text-sm text-muted">{T.comparacion.nota}</p>
        </>
      ) : null}
      {dia.reconteo ? <p className="text-base text-ink">{lineaReconteo(dia.reconteo)}</p> : null}
    </Seccion>
  );
}

const lineas = (textos: string[]) => (
  <span className="flex flex-col">
    {textos.map((texto, i) => (
      <span key={i}>{texto}</span>
    ))}
  </span>
);

/** Lo que se veía al abrir un diálogo: la recarga puede quitar la fila y el diálogo sigue. */
type Anotacion =
  | { tipo: "anotar"; medicionId: string; diferencia: DiferenciaCruce }
  | { tipo: "lote"; medicionId: string; cantidad: number; situacion?: SituacionCruce }
  | { tipo: "corregir"; diferencia: DiferenciaCruce };
type Abierto = Anotacion | { tipo: "error-corregido" };

function Diferencias({
  cuenta,
  dia,
  total,
  midiendo,
  alAbrir,
}: {
  cuenta: string;
  dia: string;
  total: number;
  midiendo: boolean;
  alAbrir: (abierto: Anotacion) => void;
}) {
  const enLinea = useEnLinea();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  // Un código que la consola no conoce no viaja: la API lo rechazaría y la pantalla no tendría cómo quitarlo.
  const pedida = params.get("situacion") as SituacionCruce | null;
  const situacion =
    pedida && /^[A-Z_]+$/.test(pedida) && textoSituacionCruce(pedida) !== pedida ? pedida : undefined;
  const causaPedida = params.get("causa");
  const causa = causaPedida === "SIN_CAUSA" || causaPedida === "CON_CAUSA" ? causaPedida : undefined;
  const consulta = useDiferenciasCruce(cuenta, dia, { situacion, causa, posicion });
  useNoQuedarEnPaginaVacia(consulta.data, posicion, (p) => poner({ posicion: p === 0 ? null : String(p) }));

  const datos = consulta.data;
  // Con otro filtro en camino, las filas y las cifras son las del anterior.
  const habilitado = enLinea && !consulta.isPlaceholderData;
  const limpiar = () => poner({ situacion: null, causa: null, posicion: null });
  const filtrado = situacion !== undefined || causa !== undefined;
  const situaciones = [...(datos?.situaciones ?? [])];
  if (situacion && !situaciones.includes(situacion)) situaciones.push(situacion);
  const enLote =
    !midiendo && datos && datos.sin_causa > 1 && datos.items.some((d) => d.acciones_permitidas.includes("ANOTAR_CAUSA"))
      ? datos
      : null;

  const columnas: ColumnaTabla<DiferenciaCruce>[] = [
    {
      clave: "guia",
      titulo: C.guia,
      celda: (d) =>
        d.envio_id ? (
          <Link to={`/consola/envios/${d.envio_id}${conCuenta}`} className={`${ENLACE_BLOQUE} ${GUIA}`}>
            {d.guia}
          </Link>
        ) : (
          <span className={`block ${GUIA}`}>{d.guia}</span>
        ),
    },
    { clave: "situacion", titulo: C.situacion, celda: (d) => textoSituacionCruce(d.situacion) },
    { clave: "archivo", titulo: C.archivo, celda: (d) => lineas(lineasArchivo(d)) },
    { clave: "plataforma", titulo: C.plataforma, celda: (d) => lineas(lineasPlataforma(d)) },
    {
      clave: "causa",
      titulo: C.causa,
      celda: (d) =>
        d.causa ? (
          <span className="flex max-w-xs flex-col [overflow-wrap:anywhere] md:min-w-56">
            <span className="font-bold">{d.causa.nombre}</span>
            <span className="whitespace-pre-wrap text-muted">{d.causa.nota}</span>
            <span className="text-muted">
              {[d.causa.autor, fechaHoraCorta(d.causa.registrada_en)].filter(Boolean).join(" · ")}
            </span>
          </span>
        ) : (
          <InsigniaMarca texto={D.sinCausa} />
        ),
    },
  ];
  if (!midiendo) {
    columnas.push({
      clave: "acciones",
      titulo: C.acciones,
      celda: (d) => (
        <span className="flex flex-col items-start gap-2">
          {d.acciones_permitidas.includes("ANOTAR_CAUSA") ? (
            <Boton
              variante="secundario"
              aria-label={D.nombreAnotar(d.guia)}
              disabled={!habilitado}
              onClick={() => alAbrir({ tipo: "anotar", medicionId: datos!.medicion_id, diferencia: d })}
            >
              {D.anotar}
            </Boton>
          ) : null}
          {d.acciones_permitidas.includes("CORREGIR_CAUSA") && d.causa ? (
            <Boton
              variante="secundario"
              aria-label={D.nombreCorregir(d.guia)}
              disabled={!habilitado}
              onClick={() => alAbrir({ tipo: "corregir", diferencia: d })}
            >
              {D.corregir}
            </Boton>
          ) : null}
        </span>
      ),
    });
  }

  return (
    <section aria-label={D.titulo(total)} className="flex flex-col gap-3">
      <h2 className="font-display text-xl font-bold text-navy-900">{D.titulo(total)}</h2>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={D.filtroSituacion}
            valor={situacion ?? TODOS}
            alCambiar={(v) => poner({ situacion: v === TODOS ? null : v, posicion: null })}
            opciones={[
              { valor: TODOS, texto: D.todas },
              ...situaciones.map((s) => ({ valor: s, texto: textoSituacionCruce(s) })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={D.filtroCausa}
            valor={causa ?? TODOS}
            alCambiar={(v) => poner({ causa: v === TODOS ? null : v, posicion: null })}
            opciones={[
              { valor: TODOS, texto: D.todas },
              ...Object.entries(D.causas).map(([valor, texto]) => ({ valor, texto })),
            ]}
          />
        </div>
        <Boton variante="secundario" disabled={!filtrado} onClick={limpiar}>
          {D.limpiar}
        </Boton>
      </div>
      {enLote ? (
        <Boton
          variante="secundario"
          className="self-start"
          disabled={!habilitado}
          onClick={() =>
            alAbrir({ tipo: "lote", medicionId: enLote.medicion_id, cantidad: enLote.sin_causa, situacion })
          }
        >
          {D.anotarVarias(enLote.sin_causa)}
        </Boton>
      ) : null}
      {midiendo ? null : <LineaSinConexion />}
      <ListaPaginada
        consulta={consulta}
        etiqueta={D.etiquetaTabla}
        queCargar={D.queCargar}
        columnas={columnas}
        claveFila={(d) => `${d.guia}|${d.concepto}|${d.situacion}`}
        alPaginar={(p) => poner({ posicion: String(p) })}
        desplazable
        anchoMinimo="min-w-[72rem]"
        vacio={{
          titulo: D.vacioTitulo,
          instruccion: D.vacioInstruccion,
          accion: (
            <Boton variante="secundario" onClick={limpiar}>
              {D.limpiar}
            </Boton>
          ),
        }}
      />
    </section>
  );
}

/** Entregas de IMILE sin recepción en la app: aparte, porque no son diferencias (D-14). */
function EntregasSinHoja({ cuenta, dia, cantidad }: { cuenta: string; dia: string; cantidad: number }) {
  const { params } = useParamsUrl();
  const verIndicadores = useYo().data?.permisos.includes("indicadores.ver") ?? false;
  const destino = new URLSearchParams({ desde: dia, hasta: dia, cuenta_id: cuenta });
  const enUrl = params.get("cuenta");
  if (enUrl) destino.set("cuenta", enUrl);
  return (
    <Seccion titulo={T.sinHoja.titulo}>
      <p className="text-base text-ink">{lineaEntregasSinHoja(cantidad)}</p>
      {verIndicadores ? (
        <Link to={`/consola/operacion/indicadores?${destino}`} className={`${ENLACE_BLOQUE} self-start`}>
          {T.sinHoja.verPorRepartidor}
        </Link>
      ) : null}
    </Seccion>
  );
}

/** Lo que pasó con el día, en el orden de la API: lo más reciente arriba. Nada se edita. */
function Historial({ entradas }: { entradas: DetalleDiaCruce["historial"] }) {
  return (
    <Seccion titulo={T.historial}>
      <ol className="flex flex-col gap-3">
        {entradas.map((e, i) => {
          const { texto, detalle } = entradaHistorial(e);
          return (
            <li key={`${e.hora}-${i}`} className="flex flex-col border-l-4 border-line pl-3 [overflow-wrap:anywhere]">
              <span className="text-base text-ink">{texto}</span>
              {detalle ? <span className="whitespace-pre-wrap text-base text-ink">{detalle}</span> : null}
              <span className="text-sm text-muted">{[e.autor, fechaHoraCorta(e.hora)].filter(Boolean).join(" · ")}</span>
            </li>
          );
        })}
      </ol>
    </Seccion>
  );
}

type AvisoEscritura = { tipo: TipoAviso; texto: string };

function Detalle({ cuenta, dia }: { cuenta: string; dia: DetalleDiaCruce }) {
  const enLinea = useEnLinea();
  const { conCuenta } = useParamsUrl();
  const [abierto, setAbierto] = useState<Abierto | null>(null);
  const [aviso, setAviso] = useState<AvisoEscritura | null>(null);
  const cajaAviso = useRef<HTMLDivElement>(null);

  // Al desmontarse, el diálogo devuelve el foco a su botón en una tarea posterior: el aviso lo toma después.
  useEffect(() => {
    if (!aviso) return;
    const espera = setTimeout(() => cajaAviso.current?.focus());
    return () => clearTimeout(espera);
  }, [aviso]);

  function abrir(cual: Abierto) {
    setAviso(null);
    setAbierto(cual);
  }
  function cerrar(rechazo?: string) {
    setAbierto(null);
    if (rechazo) setAviso({ tipo: "alerta", texto: rechazo });
  }
  function hecho(texto: string) {
    setAbierto(null);
    setAviso({ tipo: "ok", texto });
  }

  const delDia = avisoDelDia(dia);
  const comparado = dia.resultado !== "EN_ESPERA" && dia.resultado !== "SIN_MOVIMIENTO";
  const comunes = { cuenta, alCerrar: cerrar, alHecho: hecho };

  return (
    <>
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-wrap items-center gap-3">
          <ResultadoCruceInsignia
            resultado={dia.resultado}
            diferencias={dia.diferencias}
            faltaReconteo={dia.falta_reconteo}
          />
          <span className="text-sm text-muted">{efectoDia(dia.efecto, dia.numero)}</span>
          <span className="text-sm text-muted">{T.medido(dia.medido_en)}</span>
        </div>
        {!dia.midiendo && dia.acciones_permitidas.includes("MARCAR_ERROR_CORREGIDO") ? (
          <Boton
            variante="secundario"
            className="self-start"
            disabled={!enLinea}
            onClick={() => abrir({ tipo: "error-corregido" })}
          >
            {D.marcarCorregido}
          </Boton>
        ) : null}
      </div>

      {dia.midiendo ? <Aviso tipo="info">{T.midiendo}</Aviso> : null}
      <Aviso
        tipo={delDia.tipo}
        accion={
          delDia.cargar && !dia.midiendo ? (
            <Link to={`/consola/imile/carga${conCuenta}`} className={ENLACE_BLOQUE}>
              {T.cargar}
            </Link>
          ) : undefined
        }
      >
        {delDia.texto}
      </Aviso>

      <Archivos dia={dia} />
      {comparado ? <ComparacionDelDia dia={dia} /> : null}

      {aviso ? (
        <div ref={cajaAviso} tabIndex={-1}>
          <Aviso tipo={aviso.tipo}>{aviso.texto}</Aviso>
        </div>
      ) : null}
      {comparado && dia.diferencias ? (
        <Diferencias
          cuenta={cuenta}
          dia={dia.dia}
          total={dia.diferencias}
          midiendo={dia.midiendo}
          alAbrir={abrir}
        />
      ) : null}
      {comparado && dia.entregas_sin_hoja ? (
        <EntregasSinHoja cuenta={cuenta} dia={dia.dia} cantidad={dia.entregas_sin_hoja} />
      ) : null}
      {dia.historial.length > 0 ? <Historial entradas={dia.historial} /> : null}

      {abierto?.tipo === "anotar" ? (
        <DialogoAnotarCausa {...comunes} dia={dia.dia} medicionId={abierto.medicionId} diferencia={abierto.diferencia} />
      ) : null}
      {abierto?.tipo === "lote" ? (
        <DialogoAnotarCausa
          {...comunes}
          dia={dia.dia}
          medicionId={abierto.medicionId}
          lote={{ cantidad: abierto.cantidad, situacion: abierto.situacion }}
        />
      ) : null}
      {abierto?.tipo === "corregir" ? <DialogoCorregirCausa {...comunes} diferencia={abierto.diferencia} /> : null}
      {abierto?.tipo === "error-corregido" ? <DialogoErrorCorregido {...comunes} dia={dia.dia} /> : null}
    </>
  );
}

function Cruce({ cuenta, dia }: { cuenta: string | undefined; dia: string }) {
  const consulta = useDiaCruce(cuenta, dia);
  if (consulta.error instanceof ErrorApi && consulta.error.message === "CRUCE_DIA_NO_ENCONTRADO") {
    return <EstadoLista estado="vacio" titulo={T.noEncontrado} />;
  }
  return (
    <EstadoConsulta consulta={consulta} queCargar={T.queCargar} forma="tarjetas">
      {(d) => <Detalle cuenta={cuenta!} dia={d} />}
    </EstadoConsulta>
  );
}

/** Un día del cruce: archivos usados, tres fuentes, diferencias por guía e historial (D-07, D-09). */
export default function CruceDiario() {
  const { dia = "" } = useParams();
  const { cuentaId } = useCuenta();
  const { conCuenta } = useParamsUrl();
  const valido = esDia(dia);

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/imile/cruce${conCuenta}`} className={`${ENLACE_BLOQUE} gap-2 self-start text-sm`}>
        <ArrowLeft className="size-4" aria-hidden="true" />
        {T.volver}
      </Link>
      {valido ? (
        <>
          <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo(dia)}</h1>
          {/* Otra cuenta u otro día empiezan de cero: sin avisos ni diálogos del anterior. */}
          <Cruce key={`${cuentaId}-${dia}`} cuenta={cuentaId} dia={dia} />
        </>
      ) : (
        <EstadoLista estado="vacio" titulo={T.noEncontrado} />
      )}
    </div>
  );
}
