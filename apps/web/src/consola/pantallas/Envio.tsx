import type { components } from "@lucg/api-client";
import { Aviso, Boton, Campo, EstadoLista, Esqueleto, InsigniaEstado, InsigniaMarca, LineaEventos, SemaforoPlazo, Tarjeta, textoTiempo } from "@lucg/ui";
import { ArrowLeft, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AvisoSinActualizar, BotonImprimir } from "../lib/componentes";
import { falloReemplaza } from "../lib/conector";
import {
  useAccionesDevolucion,
  useCustodia,
  useEntregas,
  useEnvio,
  usePruebaNovedad,
  useResolver,
  useResumenConflictos,
  useYo,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { textoEvento, textoControl } from "../lib/etiquetas";
import { fechaCorta, fechaHora } from "../lib/formato";
import { ENLACE, SIN_CONEXION } from "../lib/textos";
import { TEXTOS_CONFLICTOS } from "../lib/textosConflictos";
import { rutaLoteDevolucion, TEXTOS_DEVOLVER, TEXTOS_TARJETA } from "../lib/textosDevolucion";
import { textoCausa, textoFotosPendientes } from "../lib/textosNovedades";
import { textoEntregadoTarde, textoLimiteEntrega, TEXTOS_PLAZO } from "../lib/textosOperacion";
import { TEXTOS_PQR, textoPqrSinCerrar } from "../lib/textosPqr";
import { textoPesoEnvio, TEXTOS_PESO, TEXTOS_PRECIO } from "../lib/textosTarifas";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoAsignarTarifa } from "./DialogoAsignarTarifa";
import { DialogoCorregirPeso } from "./DialogoCorregirPeso";
import { DialogoCorregirZona, DialogoDesbloquear, DialogoRetener } from "./DialogosBodega";
import { BotonesDevolucion, DialogosDecisionDevolucion, type DecisionDevolucion } from "./DialogosDevolucion";
import { TarjetaPrecio } from "./TarjetaPrecio";

const ENLACE_VOLVER =
  "inline-flex min-h-tactil items-center gap-2 text-sm font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/** Buscador (D-01.9): la referencia va tal cual a GET /envios/resolver; la API la recorta y la mide (T-01.5-22). */
export function BuscarEnvio() {
  const { params, poner, conCuenta } = useParamsUrl();
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { cuentaId, resuelta } = useCuenta();
  const ref = params.get("ref") ?? "";
  const [texto, setTexto] = useState(ref);
  const resolucion = useResolver(ref, cuentaId, resuelta);
  const unico = resolucion.data?.resultado === "ENCONTRADO" ? resolucion.data.candidatos[0]?.envio_id : undefined;

  useEffect(() => {
    if (unico) navegar(`/consola/envios/${unico}${conCuenta}`);
  }, [unico, navegar, conCuenta]);

  function buscar(e: FormEvent) {
    e.preventDefault();
    poner({ ref: texto.trim() });
  }

  function resultado() {
    if (ref === "") {
      return <EstadoLista estado="vacio" titulo="Busca un envío" instruccion="Escribe una guía LUCG, una guía del aliado, un bulto o un pedido." />;
    }
    if (!enLinea && !resolucion.data) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (resolucion.isError) {
      if (resolucion.error instanceof ErrorApi && resolucion.error.status === 404) {
        return (
          <EstadoLista
            estado="vacio"
            titulo="No encontramos un envío con esa referencia"
            instruccion="Revisa que esté completa y sin espacios, o prueba con otra referencia del envío."
          />
        );
      }
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos buscar el envío. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void resolucion.refetch()}
        />
      );
    }
    if (!resolucion.data) return <EstadoLista estado="cargando" />;
    if (resolucion.data.resultado === "AMBIGUO") {
      return (
        <Tarjeta className="flex flex-col gap-3">
          <h2 className="text-xl font-bold text-navy-900">Varios envíos coinciden</h2>
          {resolucion.data.truncado ? <p className="text-sm text-muted">Hay más coincidencias de las que se muestran. Escribe una referencia más específica.</p> : null}
          <ul className="flex flex-col">
            {resolucion.data.candidatos.map((c) => (
              <li key={c.envio_id}>
                <Link to={`/consola/envios/${c.envio_id}${conCuenta}`} className={ENLACE_VOLVER}>
                  {c.guia_lucg}
                </Link>
              </li>
            ))}
          </ul>
        </Tarjeta>
      );
    }
    return <EstadoLista estado="cargando" />;
  }

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Buscar envío</h1>
      <form onSubmit={buscar} className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-96">
          <Campo etiqueta="Referencia" value={texto} onChange={(e) => setTexto(e.target.value)} autoComplete="off" />
        </div>
        <Boton type="submit">Buscar</Boton>
      </form>
      {resultado()}
    </div>
  );
}

/** Marcas que el servidor deja en `payload._servidor` al recibir un evento de la cola del teléfono (D-15, ADR-030 §4). */
const TEXTO_HORA_DESCARTADA: Record<string, string> = {
  FUTURA: "Hora del teléfono descartada: el teléfono tenía una hora futura",
  ANTERIOR_A_ASIGNACION: "Hora del teléfono descartada: anterior a la asignación",
};
const SUBIDO_DESDE_REVOCADO = "Subido desde un teléfono desactivado";
const SIN_COORDENADAS = "Sin coordenadas";

/**
 * Textos de las marcas del servidor de un evento; sin `_servidor` no hay ninguna. Cuando la hora del teléfono se
 * descartó, la hora que se muestra ya es `hora_servidor` (la consola siempre pinta esa): la marca lo explica.
 */
function marcasServidor(payload: Record<string, unknown>): string[] {
  const servidor = payload._servidor;
  if (typeof servidor !== "object" || servidor === null) return [];
  const { hora_dispositivo_descartada: descartada, dispositivo_revocado: revocado } = servidor as {
    hora_dispositivo_descartada?: unknown;
    dispositivo_revocado?: unknown;
  };
  const marcas: string[] = [];
  if (typeof descartada === "string") marcas.push(TEXTO_HORA_DESCARTADA[descartada] ?? "Hora del teléfono descartada");
  if (revocado === true) marcas.push(SUBIDO_DESDE_REVOCADO);
  return marcas;
}

/**
 * Línea secundaria del evento: el motivo de una corrección, quién recibió una entrega y la marca «Sin coordenadas»
 * (D-04), la causa de un intento fallido y las marcas del servidor. La prueba de una entrega ya no viene en el payload
 * del evento (WR-06): sale de GET /envios/{id}/entregas (`entregas.ver`), unida por `entrega_id`; sin ese permiso no se
 * muestra. La causa de la novedad sí viene en el payload (Hallazgo 5): todos la ven; su nombre lo da la API en el
 * evento (`causa_nombre`, WR-06) o en la prueba de la novedad con `entregas.ver` (unida por `novedad_id`).
 * El lote de una devolución viene en el payload; quién recibió, en el evento (`recibio_nombre`), que la API solo
 * llena para quien puede verlo.
 */
function detalleEvento(
  tipo: string,
  payload: Record<string, unknown>,
  causaNombre: string | null | undefined,
  recibio: string | null | undefined,
  prueba?: PruebaEntregaOut,
  novedad?: PruebaNovedadOut,
): string | undefined {
  const entrega = tipo === "INTENTO_EXITOSO" ? prueba : undefined;
  const causa = tipo === "INTENTO_FALLIDO" && typeof payload.causa === "string" ? payload.causa : undefined;
  const partes = [
    ...(tipo === "CORRECCION" && typeof payload.motivo === "string" ? [payload.motivo] : []),
    ...(entrega ? [`Recibió ${entrega.receptor_nombre}`] : []),
    ...(entrega?.marca_ubicacion === "SIN_COORDENADAS" ? [SIN_COORDENADAS] : []),
    ...(causa ? [`Causa: ${textoCausa(causa, causaNombre ?? novedad?.causa_nombre)}`] : []),
    ...textoDevolucion(tipo, payload, recibio),
    ...marcasServidor(payload),
  ];
  return partes.length > 0 ? partes.join(" · ") : undefined;
}

/** «Lote N.º {n}» y, según el evento, el motivo o quién recibió (4.1). Sin número de lote no hay línea. */
function textoDevolucion(tipo: string, payload: Record<string, unknown>, recibio: string | null | undefined): string[] {
  const { lote_numero: lote, motivo } = payload;
  if ((tipo !== "LOTE_DEVOLUCION" && tipo !== "DEVUELTO") || typeof lote !== "number") return [];
  if (tipo === "LOTE_DEVOLUCION" && typeof motivo === "string") return [TEXTOS_TARJETA.eventoLote(lote, motivo)];
  return [recibio ? TEXTOS_TARJETA.eventoDevuelto(lote, recibio) : TEXTOS_TARJETA.enlaceLote(lote)];
}

function Dato({ etiqueta, valor, className = "" }: { etiqueta: string; valor: ReactNode; className?: string }) {
  return (
    <div className={`flex flex-col ${className}`}>
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

type PlazoDeEnvio = Pick<
  components["schemas"]["EnvioOut"],
  "fecha_limite" | "nivel" | "calculado_en" | "entregado_en" | "entregado_a_tiempo"
>;

/**
 * El plazo de un envío (4.3, D-14), también para la lista de novedades. El nivel y «a tiempo» los da la API, y el tiempo
 * se escribe contra su `calculado_en`, no contra el reloj del equipo. Sin nivel ni entrega (otro estado terminal), «—».
 */
export function PlazoEntrega({ envio: e, compacto }: { envio: PlazoDeEnvio; compacto?: boolean }) {
  const limite = e.fecha_limite;
  if (!limite) return TEXTOS_PLAZO.sinPlazo;
  if (e.entregado_a_tiempo === true) return TEXTOS_PLAZO.entregadoATiempo;
  if (e.entregado_a_tiempo === false && e.entregado_en) return textoEntregadoTarde(limite, e.entregado_en);
  if (!e.nivel || !e.calculado_en) return TEXTOS_PLAZO.sinDato;
  return (
    <SemaforoPlazo
      nivel={e.nivel}
      fechaLimite={textoLimiteEntrega(limite)}
      tiempoRestante={textoTiempo(limite, e.calculado_en)}
      compacto={compacto}
    />
  );
}

/**
 * La devolución del envío tal como la da la API (4.1): lo que aún no existe llega en null y no se pinta. El enlace al
 * lote solo con `devoluciones.ver`.
 */
function TarjetaDevolucion({ devolucion: d, verLote }: { devolucion: DevolucionDelEnvio; verLote: boolean }) {
  const { conCuenta } = useParamsUrl();
  const T = TEXTOS_TARJETA;
  const recibido = [d.recibido_por, d.fecha_recibo ? fechaCorta(d.fecha_recibo) : null].filter(Boolean).join(" · ");
  const lote = d.lote_numero == null ? null : T.enlaceLote(d.lote_numero);
  return (
    <Tarjeta className="flex flex-col gap-2">
      <h2 className="text-xl font-bold text-navy-900">{T.titulo}</h2>
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Dato etiqueta={T.motivo} valor={d.motivo} />
        {d.observacion ? <Dato etiqueta={T.observacion} valor={d.observacion} /> : null}
        {d.decidido_por_nombre ? <Dato etiqueta={T.decididoPor} valor={d.decidido_por_nombre} /> : null}
        <Dato etiqueta={T.decididoEl} valor={fechaHora(d.decidido_en)} />
        {lote ? (
          <Dato
            etiqueta={T.lote}
            valor={
              verLote && d.lote_id ? (
                <Link
                  to={rutaLoteDevolucion(d.lote_id, conCuenta)}
                  className={`${ENLACE} inline-flex min-h-tactil items-center`}
                >
                  {lote}
                </Link>
              ) : (
                lote
              )
            }
          />
        ) : null}
        {d.salida_en ? <Dato etiqueta={T.salida} valor={fechaHora(d.salida_en)} /> : null}
        {recibido ? <Dato etiqueta={T.recibido} valor={recibido} /> : null}
      </dl>
    </Tarjeta>
  );
}

/**
 * Cadena de custodia por bulto (D-14): pinta lo que da GET /envios/{id}/custodia en el orden recibido; tramos, nombres
 * y «supuesto» los resuelve la API (regla 5). Su error no tumba el resto del detalle.
 */
function CadenaCustodia({ envioId }: { envioId: string }) {
  const enLinea = useEnLinea();
  const custodia = useCustodia(envioId);
  const c = custodia.data;

  function contenido() {
    if (!enLinea && !c) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (custodia.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar la cadena de custodia. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void custodia.refetch()}
        />
      );
    }
    if (!c) return <EstadoLista estado="cargando" />;
    if (c.bultos.every((b) => b.tramos.length === 0)) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Este envío aún no tiene custodia registrada"
          instruccion="La custodia aparece cuando el envío se recibe en bodega."
        />
      );
    }
    return (
      <div className="flex flex-col gap-4">
        {c.bultos.map((b) => (
          <section key={b.bulto_id} data-testid="cadena-bulto" className="flex flex-col gap-2">
            <h3 className="text-base font-bold text-navy-900">Bulto {b.codigo}</h3>
            <ol className="flex flex-col gap-2">
              {b.tramos.map((t) => (
                <li key={t.evento_id} data-testid="tramo-custodia" className="flex flex-col border-l-4 border-line pl-3 text-base text-ink">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-bold">{t.custodio_nombre ? `${t.custodia_nombre} · ${t.custodio_nombre}` : t.custodia_nombre}</span>
                    {t.supuesto ? (
                      <span className="rounded-control bg-estado-info-fondo px-2 text-sm text-ink" title="Bodega principal supuesta: el evento no guardó la bodega">
                        supuesto
                      </span>
                    ) : null}
                  </span>
                  <span className="text-sm text-muted">
                    desde {fechaHora(t.desde)} · {t.hasta ? `hasta ${fechaHora(t.hasta)}` : "vigente"}
                  </span>
                  <span className="text-sm text-muted">{textoEvento(t.evento_tipo)}</span>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    );
  }

  return (
    <div data-testid="cadena-custodia">
      <Tarjeta className="flex flex-col gap-4">
        <h2 className="text-xl font-bold text-navy-900">Cadena de custodia</h2>
        {contenido()}
      </Tarjeta>
    </div>
  );
}

type DevolucionDelEnvio = components["schemas"]["DevolucionDelEnvioOut"];
type PruebaEntregaOut = components["schemas"]["PruebaEntregaOut"];
type PruebaNovedadOut = components["schemas"]["PruebaNovedadOut"];
/** Lo que comparten la prueba de entrega y la de la novedad (mismos nombres de campo en la API). */
type UbicacionYEvidencias = Pick<PruebaEntregaOut, "mapa" | "precision_m" | "marca_ubicacion" | "evidencias" | "evidencias_pendientes">;

const ENLACE_EXTERNO = `${ENLACE} inline-flex min-h-tactil items-center self-start text-base`;

/** Abre una URL firmada en una pestaña nueva sin darle acceso a la consola; no se guarda (T-3.3-47). */
function abrir(url: string) {
  window.open(url, "_blank", "noopener,noreferrer");
}

function textoPendientes(n: number): string {
  return n === 1 ? "Falta 1 evidencia por llegar del teléfono" : `Faltan ${n} evidencias por llegar del teléfono`;
}

/**
 * Punto en el mapa, marcas de ubicación, evidencias con URL firmada y las que faltan por subir: tal como las da la API,
 * con la marca ya calculada (regla 5). Molde común de la entrega y de la novedad.
 */
function UbicacionEvidencias({ prueba: p, pendientes }: { prueba: UbicacionYEvidencias; pendientes: (n: number) => string }) {
  const subidas = p.evidencias.filter((ev) => ev.subida && ev.url);
  const fotos = subidas.filter((ev) => ev.clase === "FOTO");
  const firmas = subidas.filter((ev) => ev.clase === "FIRMA");
  const botones = [
    ...fotos.map((ev, i) => ({ ev, texto: `Ver foto ${i + 1}` })),
    ...firmas.map((ev, i) => ({ ev, texto: firmas.length === 1 ? "Ver firma" : `Ver firma ${i + 1}` })),
  ];
  return (
    <>
      {p.mapa ? (
        <a href={p.mapa} target="_blank" rel="noopener noreferrer" className={ENLACE_EXTERNO}>
          Ver punto en el mapa
        </a>
      ) : null}
      {p.marca_ubicacion === "SIN_COORDENADAS" ? <Aviso tipo="alerta">{SIN_COORDENADAS}</Aviso> : null}
      {p.marca_ubicacion === "PRECISION_BAJA" ? (
        <Aviso tipo="alerta">{p.precision_m != null ? `Precisión baja (± ${p.precision_m} m)` : "Precisión baja"}</Aviso>
      ) : null}
      {botones.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {botones.map(({ ev, texto }) => (
            <Boton key={ev.id} variante="secundario" onClick={() => abrir(ev.url!)}>
              {texto}
            </Boton>
          ))}
        </div>
      ) : null}
      {p.evidencias_pendientes > 0 ? <Aviso tipo="info">{pendientes(p.evidencias_pendientes)}</Aviso> : null}
    </>
  );
}

function textoBultos(n: number): string {
  return n === 1 ? "1 bulto" : `${n} bultos`;
}

function horaTelefono(hora: string | null | undefined): string {
  return hora ? fechaHora(hora) : "Sin hora del teléfono";
}

/** Una entrega tal como la da la API: el documento ya viene enmascarado y la marca de ubicación ya calculada (regla 5). */
function SeccionEntrega({ entrega: p }: { entrega: PruebaEntregaOut }) {
  return (
    <section data-testid="entrega" className="flex flex-col gap-3 border-l-4 border-line pl-3">
      <h3 className="text-base font-bold text-navy-900">Entrega del {fechaHora(p.hora)}</h3>
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Dato etiqueta="Hora del teléfono" valor={horaTelefono(p.hora_dispositivo)} />
        <Dato etiqueta="Bultos" valor={textoBultos(p.bultos.length)} />
        <Dato etiqueta="Recibió" valor={`${p.receptor_tipo_nombre ?? p.receptor_tipo} · ${p.receptor_nombre}`} />
        <Dato etiqueta="Documento" valor={p.documento} />
        {p.observaciones ? <Dato etiqueta="Observaciones" valor={p.observaciones} /> : null}
      </dl>
      <UbicacionEvidencias prueba={p} pendientes={textoPendientes} />
    </section>
  );
}

/** Un intento fallido (D-02): causa, nota, repartidor, fotos de la fachada y ubicación, solo con `entregas.ver`. */
function SeccionNovedad({ novedad: p }: { novedad: PruebaNovedadOut }) {
  return (
    <section data-testid="novedad" className="flex flex-col gap-3 border-l-4 border-line pl-3">
      <h3 className="text-base font-bold text-navy-900">Novedad del {fechaHora(p.hora)}</h3>
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Dato etiqueta="Hora del teléfono" valor={horaTelefono(p.hora_dispositivo)} />
        <Dato etiqueta="Bultos" valor={textoBultos(p.bultos.length)} />
        <Dato etiqueta="Causa" valor={textoCausa(p.causa, p.causa_nombre)} />
        <Dato etiqueta="Repartidor" valor={p.repartidor_nombre ?? "—"} />
        {p.nota ? <Dato etiqueta="Nota" valor={p.nota} /> : null}
      </dl>
      <UbicacionEvidencias prueba={p} pendientes={textoFotosPendientes} />
    </section>
  );
}

type ConsultaPrueba<T> = { data?: T[]; isError: boolean; refetch: () => unknown };

/** Tarjeta de una prueba (entrega o novedad) con sus estados; su error no tumba el resto del detalle. */
function TarjetaPrueba<T>({
  testId,
  titulo,
  consulta,
  queCargar,
  vacio,
  children,
}: {
  testId: string;
  titulo: string;
  consulta: ConsultaPrueba<T>;
  queCargar: string;
  vacio: { titulo: string; instruccion: string };
  children: (item: T) => ReactNode;
}) {
  const enLinea = useEnLinea();
  const lista = consulta.data;

  function contenido() {
    if (!enLinea && !lista) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (consulta.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje={`No pudimos cargar ${queCargar}. Revisa la conexión y toca «Reintentar».`}
          alReintentar={() => void consulta.refetch()}
        />
      );
    }
    if (!lista) return <EstadoLista estado="cargando" />;
    if (lista.length === 0) return <EstadoLista estado="vacio" titulo={vacio.titulo} instruccion={vacio.instruccion} />;
    return <div className="flex flex-col gap-4">{lista.map(children)}</div>;
  }

  return (
    <div data-testid={testId}>
      <Tarjeta className="flex flex-col gap-4">
        <h2 className="text-xl font-bold text-navy-900">{titulo}</h2>
        {contenido()}
      </Tarjeta>
    </div>
  );
}

/** Prueba de entrega (D-03, D-04, D-10, D-20): una sección por entrega, en el orden de GET /envios/{id}/entregas. */
function PruebaEntrega({ entregas }: { entregas: ConsultaPrueba<PruebaEntregaOut> }) {
  return (
    <TarjetaPrueba
      testId="prueba-entrega"
      titulo="Prueba de entrega"
      consulta={entregas}
      queCargar="la prueba de entrega"
      vacio={{
        titulo: "Este envío no tiene entregas registradas",
        instruccion: "La prueba aparece cuando el repartidor confirma la entrega desde el teléfono.",
      }}
    >
      {(p) => <SeccionEntrega key={p.entrega_id} entrega={p} />}
    </TarjetaPrueba>
  );
}

/** Prueba de cada novedad (D-02, Hallazgo 5): una sección por intento fallido, en el orden de GET /envios/{id}/novedades. */
function PruebaNovedad({ novedades }: { novedades: ConsultaPrueba<PruebaNovedadOut> }) {
  return (
    <TarjetaPrueba
      testId="prueba-novedad"
      titulo="Novedades"
      consulta={novedades}
      queCargar="las novedades"
      vacio={{
        titulo: "Este envío no tiene novedades registradas",
        instruccion: "La prueba aparece cuando el repartidor reporta una novedad desde el teléfono.",
      }}
    >
      {(p) => <SeccionNovedad key={p.novedad_id} novedad={p} />}
    </TarjetaPrueba>
  );
}

/** Detalle (D-01.9): proyección de la API, referencias, bultos y eventos en el orden recibido, en hora de Bogotá. */
export function DetalleEnvio() {
  const { id = "" } = useParams();
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const envio = useEnvio(id);
  const permisos = useYo().data?.permisos ?? [];
  // Una sola consulta de la prueba para la tarjeta y la línea de tiempo, solo con `entregas.ver` (WR-06).
  const verPrueba = permisos.includes("entregas.ver");
  const entregas = useEntregas(id, { enabled: verPrueba });
  const pruebaPorEntrega = new Map((verPrueba ? (entregas.data ?? []) : []).map((p) => [p.entrega_id, p]));
  // La prueba de la novedad, con el mismo permiso: la tarjeta y el nombre de la causa en la línea de tiempo (Hallazgo 5).
  const novedades = usePruebaNovedad(id, verPrueba);
  const pruebaPorNovedad = new Map((verPrueba ? (novedades.data ?? []) : []).map((p) => [p.novedad_id, p]));
  // «N conflictos» abiertos del envío (D-04), solo con `conflictos.ver`: sin el permiso no se pide (T-3.5-41).
  const verConflictos = permisos.includes("conflictos.ver");
  const conflictos = useResumenConflictos({ envio_id: id }, verConflictos).data?.abiertos ?? 0;
  // La API manda `pqr_sin_cerrar` en null sin `pqr.ver` (T-4.3-55); «Registrar PQR» exige `pqr.gestionar`.
  const registraPqr = permisos.includes("pqr.gestionar");
  const verPqr = permisos.includes("pqr.ver");
  const [dialogo, setDialogo] = useState<"retener" | "desbloquear" | "zona" | "peso" | "asignar" | null>(null);
  const cerrarDialogo = () => setDialogo(null);
  const devoluciones = useAccionesDevolucion();
  const [devolucion, setDevolucion] = useState<DecisionDevolucion | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  // Lo guardado desde «Corregir peso» o «Asignar tarifa»: su aviso recibe el foco, porque el botón puede ya no estar.
  const [guardado, setGuardado] = useState<string | null>(null);
  const cajaGuardado = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!guardado) return;
    // Radix devuelve el foco al botón en una tarea posterior al cierre del diálogo: este va después.
    const espera = setTimeout(() => cajaGuardado.current?.focus(), 0);
    return () => clearTimeout(espera);
  }, [guardado]);
  const abrirDeTarifas = (d: "peso" | "asignar") => {
    setExito(null);
    setGuardado(null);
    setDialogo(d);
  };
  const alGuardar = (mensaje: string) => {
    cerrarDialogo();
    setGuardado(mensaje);
  };
  const decidirDevolucion = (d: DecisionDevolucion) => {
    setExito(null);
    setGuardado(null);
    setDevolucion(d);
  };
  const e = envio.data;
  const pqrSinCerrar = verPqr ? (e?.pqr_sin_cerrar ?? 0) : 0;
  // La cuenta elegida, para los enlaces que ya llevan su propio parámetro.
  const yCuenta = conCuenta ? `&${conCuenta.slice(1)}` : "";
  // «Desbloquear» solo si la API dice que algún bulto está retenido.
  const hayRetenidos = e?.bultos.some((b) => b.estado === "BLOQUEADO_BODEGA") ?? false;

  const volver = (
    <Link to={`/consola/envios${conCuenta}`} className={`${ENLACE_VOLVER} self-start`}>
      <ArrowLeft className="size-4" aria-hidden="true" />
      Buscar otro envío
    </Link>
  );

  if (!enLinea && !e) {
    return (
      <div className="flex flex-col gap-4">
        {volver}
        <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />
      </div>
    );
  }
  if (envio.isError && (!e || falloReemplaza(envio.error))) {
    const noExiste = envio.error instanceof ErrorApi && envio.error.status === 404;
    return (
      <div className="flex flex-col gap-4">
        {volver}
        <EstadoLista
          estado="error"
          mensaje={noExiste ? "No encontramos el envío. Búscalo de nuevo por su referencia." : "No pudimos cargar el envío. Revisa la conexión y toca «Reintentar»."}
          alReintentar={noExiste ? undefined : () => void envio.refetch()}
        />
      </div>
    );
  }
  if (!e) {
    return (
      <div className="flex flex-col gap-4">
        {volver}
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-8 w-1/2" />
          <Esqueleto className="h-64 w-full" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {volver}
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <h1 className="text-2xl font-bold text-navy-900">{e.guia_lucg}</h1>
          <div className="flex flex-wrap items-start gap-3">
            {permisos.includes("etiquetas.imprimir") ? (
              <BotonImprimir pedido={{ envio_id: e.id }}>Imprimir etiquetas</BotonImprimir>
            ) : null}
            {/* Visibilidad por permiso y por el estado que trae la API; la API decide si procede (403/409). */}
            {permisos.includes("envios.bloquear") ? (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("retener")}>
                Retener
              </Boton>
            ) : null}
            {permisos.includes("envios.desbloquear") && hayRetenidos ? (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("desbloquear")}>
                Desbloquear
              </Boton>
            ) : null}
            {permisos.includes("envios.corregir") ? (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("zona")}>
                Corregir zona
              </Boton>
            ) : null}
            <BotonesDevolucion
              envio={{ envio_id: e.id, guia: e.guia_lucg }}
              acciones={devoluciones.permitidas(e.acciones_devolucion)}
              disabled={!enLinea}
              alElegir={decidirDevolucion}
            />
            {registraPqr ? (
              <Boton asChild variante="secundario">
                <Link to={`/consola/pqr/nueva?envio=${e.id}${yCuenta}`}>{TEXTOS_PQR.registrar}</Link>
              </Boton>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} />
          {e.por_devolver ? <InsigniaMarca texto={TEXTOS_DEVOLVER.marcaPorDevolver} /> : null}
          {e.marcas.map((m) => (
            <InsigniaMarca key={m} texto={textoControl(m)} />
          ))}
          {verConflictos && conflictos > 0 ? (
            <Link
              to={`/consola/rutas/conflictos?envio=${e.id}${yCuenta}`}
              className={`${ENLACE} inline-flex min-h-tactil items-center gap-2`}
            >
              <TriangleAlert className="size-4 text-estado-alerta" aria-hidden="true" />
              {TEXTOS_CONFLICTOS.conflictosAbiertos(conflictos)}
            </Link>
          ) : null}
          {pqrSinCerrar > 0 ? (
            <Link to={`/consola/pqr?envio=${e.id}${yCuenta}`} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
              {textoPqrSinCerrar(pqrSinCerrar)}
            </Link>
          ) : null}
        </div>
      </div>
      {envio.isError ? <AvisoSinActualizar que="el envío" alReintentar={() => void envio.refetch()} /> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      {guardado ? (
        <div ref={cajaGuardado} tabIndex={-1}>
          <Aviso tipo="ok">{guardado}</Aviso>
        </div>
      ) : null}
      <DialogosDecisionDevolucion decision={devolucion} alCerrar={() => setDevolucion(null)} alHecho={setExito} />
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Tarjeta className="flex flex-col gap-4">
            <h2 className="text-xl font-bold text-navy-900">Datos del envío</h2>
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Dato etiqueta="Municipio" valor={e.municipio_codigo ?? "—"} />
              <Dato etiqueta="Zona" valor={e.zona?.nombre ?? "Sin zona"} />
              <Dato etiqueta="Creado" valor={fechaHora(e.creado_en)} />
              <Dato etiqueta={TEXTOS_PLAZO.etiqueta} valor={<PlazoEntrega envio={e} />} className="sm:col-span-2" />
              {/* Servicio y peso son del personal de LUCG: a un usuario de cuenta la API no le manda el servicio. */}
              {e.servicio ? (
                <>
                  <Dato etiqueta={TEXTOS_PRECIO.servicio} valor={e.servicio.nombre} />
                  <Dato etiqueta={TEXTOS_PRECIO.peso} valor={textoPesoEnvio(e.peso_kg, e.peso_origen)} />
                </>
              ) : null}
            </dl>
            {e.puede_corregir_peso ? (
              <Boton
                variante="secundario"
                className="self-start"
                disabled={!enLinea}
                aria-label={TEXTOS_PESO.botonGuia(e.guia_lucg)}
                onClick={() => abrirDeTarifas("peso")}
              >
                {TEXTOS_PESO.titulo}
              </Boton>
            ) : null}
          </Tarjeta>
          {/* La API manda `precio` en null sin `tarifas.ver` (D-16 de 5.1). */}
          {e.precio ? (
            <TarjetaPrecio precio={e.precio} guia={e.guia_lucg} alAsignar={() => abrirDeTarifas("asignar")} />
          ) : null}
          <Tarjeta className="flex flex-col gap-2">
            <h2 className="text-xl font-bold text-navy-900">Referencias</h2>
            {e.referencias.length === 0 ? (
              <p className="text-base text-muted">Sin referencias externas</p>
            ) : (
              <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {e.referencias.map((r) => (
                  <Dato key={`${r.tipo}:${r.valor}`} etiqueta={r.tipo} valor={r.valor} />
                ))}
              </dl>
            )}
          </Tarjeta>
          <Tarjeta className="flex flex-col gap-2">
            <h2 className="text-xl font-bold text-navy-900">Bultos</h2>
            {e.bultos.length === 0 ? (
              <p className="text-base text-muted">Sin bultos registrados</p>
            ) : (
              <ul data-testid="bultos" className="flex flex-col gap-1 text-base text-ink">
                {e.bultos.map((b) => (
                  <li key={b.id} className="flex flex-col">
                    <span>{b.codigo}</span>
                    {/* La hoja vigente la da la API (R34); sin hoja no se muestra nada de rutas. */}
                    {b.hoja_ruta ? (
                      <Link
                        to={`/consola/rutas/hojas/${b.hoja_ruta.id}${conCuenta}`}
                        className={`${ENLACE} inline-flex min-h-tactil items-center self-start text-sm`}
                      >
                        {`Hoja ${b.hoja_ruta.numero} · ${fechaCorta(b.hoja_ruta.fecha)} · ${b.hoja_ruta.repartidor_nombre} · ${b.hoja_ruta.vehiculo_placa}`}
                      </Link>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </Tarjeta>
          {e.devolucion ? (
            <TarjetaDevolucion devolucion={e.devolucion} verLote={devoluciones.puede("devoluciones.ver")} />
          ) : null}
          <CadenaCustodia envioId={e.id} />
          {verPrueba ? <PruebaEntrega entregas={entregas} /> : null}
          {verPrueba ? <PruebaNovedad novedades={novedades} /> : null}
        </div>
        <Tarjeta className="flex flex-col gap-4">
          <h2 className="text-xl font-bold text-navy-900">Eventos</h2>
          {e.eventos.length === 0 ? (
            <EstadoLista estado="vacio" titulo="Este envío aún no tiene eventos" instruccion="Los eventos aparecen cuando el envío se recibe en bodega." />
          ) : (
            <LineaEventos
              eventos={e.eventos.map((ev) => ({
                id: ev.id,
                nombre: textoEvento(ev.tipo),
                fecha: fechaHora(ev.hora_servidor),
                actor: ev.actor_tipo,
                custodia: detalleEvento(
                  ev.tipo,
                  ev.payload,
                  ev.causa_nombre,
                  ev.recibio_nombre,
                  typeof ev.payload.entrega_id === "string" ? pruebaPorEntrega.get(ev.payload.entrega_id) : undefined,
                  typeof ev.payload.novedad_id === "string" ? pruebaPorNovedad.get(ev.payload.novedad_id) : undefined,
                ),
                codigo: ev.tipo,
              }))}
            />
          )}
        </Tarjeta>
      </div>
      {/* Los diálogos invalidan el envío al terminar: zona y estados se vuelven a leer de la API. */}
      <DialogoRetener envioId={e.id} abierto={dialogo === "retener"} alCerrar={cerrarDialogo} alRetenido={cerrarDialogo} />
      <DialogoDesbloquear
        envioId={e.id}
        abierto={dialogo === "desbloquear"}
        alCerrar={cerrarDialogo}
        alDesbloqueado={cerrarDialogo}
      />
      {dialogo === "peso" ? (
        <DialogoCorregirPeso
          envio={{ id: e.id, guia: e.guia_lucg, peso: e.peso_kg, origen: e.peso_origen, bultos: e.bultos.length }}
          alCerrar={cerrarDialogo}
          alGuardado={alGuardar}
        />
      ) : null}
      {dialogo === "asignar" ? (
        <DialogoAsignarTarifa
          alcance={{
            tipo: "UNO",
            envioId: e.id,
            cuentaId: e.cuenta_id,
            guia: e.guia_lucg,
            aceptado: e.precio?.aceptado_el ?? null,
            sinMunicipio: e.precio?.motivo === "SIN_DESTINO",
          }}
          alCerrar={cerrarDialogo}
          alAsignada={alGuardar}
        />
      ) : null}
      <DialogoCorregirZona
        envioId={e.id}
        zonaActual={e.zona ?? null}
        abierto={dialogo === "zona"}
        alCerrar={cerrarDialogo}
        alCorregida={cerrarDialogo}
      />
    </div>
  );
}
