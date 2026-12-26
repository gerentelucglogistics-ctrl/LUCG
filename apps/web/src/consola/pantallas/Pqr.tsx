import { AreaTexto, Aviso, Boton, EstadoLista, Esqueleto, InsigniaEstado, InsigniaMarca, Tarjeta } from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import {
  useEnvio,
  useNotaPqr,
  usePqr,
  usePqrUrlAdjunto,
  useYo,
  type MovimientoPqr,
  type PqrDetalle,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaCorta, fechaHoraCorta, pesosExactos } from "../lib/formato";
import { abrirVentanaPdf } from "../lib/imprimir";
import { EstadoPqrInsignia, PlazoPqr } from "../lib/InsigniaPqr";
import { ENLACE } from "../lib/textos";
import { TEXTOS_PLAZO } from "../lib/textosOperacion";
import {
  ACCION_PQR,
  CANAL_PQR,
  CLASE_PQR,
  FALTAS_PQR,
  MOTIVO_RECLAMO,
  RELACION_PQR,
  TEXTOS_DETALLE_PQR as T,
  TEXTOS_NUEVA_PQR,
  TEXTOS_PQR,
  TEXTOS_REAPERTURA_PQR,
  TEXTOS_SINIESTRO_PQR,
  textoCambio,
  textoErrorPqr,
  textoLimitePqr,
  TIPO_MOVIMIENTO_PQR,
} from "../lib/textosPqr";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoCorregir, DialogoReabrir, DialogoResponder, DialogoResponsable, DialogoSiniestro } from "./DialogosPqr";
import { PlazoEntrega } from "./Envio";

// Todo lo que pasó con una PQR (D-03, D-05). Plazos, «a tiempo», nombres y acciones permitidas vienen de la API
// (regla 5); el texto libre lo escapa React (T-4.3-51). No existe «quitar»: una PQR no se borra.

type Cual = "responsable" | "corregir" | "responder" | "reabrir" | "siniestro";

const ENLACE_VOLVER = `${ENLACE} inline-flex min-h-tactil items-center gap-2 self-start text-sm`;

/** Botones junto al título, en el orden en que salen; la API dice cuáles. */
const ACCIONES_CABECERA = [
  ["RESPONDER", "responder", "principal"],
  ["REABRIR", "reabrir", "secundario"],
  ["CORREGIR", "corregir", "secundario"],
] as const;

/** Detalle de la PQR. El título de la pestaña lleva solo el número (T-4.3-52). */
export default function Pqr() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = usePqr(id);
  const ubicacion = useLocation();
  const navegar = useNavigate();
  const registrada = (ubicacion.state as { pqrRegistrada?: { numero: number; venceEn: string } } | null)?.pqrRegistrada;
  const enLinea = useEnLinea();
  const [exito, setExito] = useState(() =>
    registrada ? TEXTOS_NUEVA_PQR.exito(registrada.numero, registrada.venceEn) : null,
  );
  const pqr = consulta.data;
  const numero = pqr?.numero;
  const [dialogo, setDialogo] = useState<Cual | null>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const huboDialogo = useRef(false);

  // El diálogo devuelve el foco a su botón; si el botón ya no está, queda en la página y pasa al h1.
  useEffect(() => {
    if (dialogo !== null) {
      huboDialogo.current = true;
      return;
    }
    if (!huboDialogo.current) return;
    const espera = setTimeout(() => {
      if (document.activeElement === document.body) titulo.current?.focus();
    });
    return () => clearTimeout(espera);
  }, [dialogo]);

  function abrir(cual: Cual) {
    setExito(null);
    setDialogo(cual);
  }
  const cerrar = () => setDialogo(null);
  function hecho(texto: string) {
    setExito(texto);
    cerrar();
  }

  // El aviso se lee una vez: se quita de la historia para que no vuelva al recargar.
  useEffect(() => {
    if (registrada) navegar(`${ubicacion.pathname}${ubicacion.search}`, { replace: true, state: null });
  }, [registrada, ubicacion.pathname, ubicacion.search, navegar]);

  useEffect(() => {
    if (numero === undefined) return;
    const previo = document.title;
    document.title = TEXTOS_PQR.numero(numero);
    return () => {
      document.title = previo;
    };
  }, [numero]);

  const volver = (
    <Link to={`/consola/pqr${conCuenta}`} className={ENLACE_VOLVER}>
      <ArrowLeft className="size-4" aria-hidden="true" />
      {T.volverALista}
    </Link>
  );

  // Con la ficha en pantalla, un refresco que falla no la reemplaza: se perdería lo que se está escribiendo.
  if (!pqr) {
    const noExiste = consulta.error instanceof ErrorApi && consulta.error.status === 404;
    return (
      <div className="flex flex-col gap-4">
        {volver}
        {noExiste ? (
          <EstadoLista estado="error" mensaje={T.noEncontrada} />
        ) : (
          <EstadoConsulta consulta={consulta} queCargar="la PQR" forma="tarjetas">
            {() => null}
          </EstadoConsulta>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {volver}
      <div className="flex flex-col gap-3">
        <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <h1 ref={titulo} tabIndex={-1} className="font-display text-2xl font-bold text-navy-900">
            {TEXTOS_PQR.numero(pqr.numero)}
          </h1>
          <div className="flex flex-wrap gap-2">
            {ACCIONES_CABECERA.filter(([accion]) => pqr.acciones_permitidas.includes(accion)).map(
              ([accion, cual, variante]) => (
                <Boton key={accion} variante={variante} disabled={!enLinea} onClick={() => abrir(cual)}>
                  {ACCION_PQR[accion]}
                </Boton>
              ),
            )}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-base text-ink">
          <EstadoPqrInsignia estado={pqr.estado} />
          <span>{CLASE_PQR[pqr.clase].texto}</span>
          {pqr.responde_aliado ? <InsigniaMarca texto={TEXTOS_PQR.respondeAliado} /> : null}
        </div>
        <div>
          <PlazoPqr plazo={pqr.plazo} />
        </div>
      </div>
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <Solicitud pqr={pqr} alCambiarResponsable={() => abrir("responsable")} />
      {pqr.envio ? <Envio envio={pqr.envio} cuenta={pqr.cuenta_nombre} /> : null}
      <Investigacion pqr={pqr} alDeclararSiniestro={() => abrir("siniestro")} />
      <Respuestas pqr={pqr} />
      <Historial movimientos={pqr.movimientos} />
      {dialogo === "responsable" ? <DialogoResponsable pqr={pqr} alCerrar={cerrar} alHecho={hecho} /> : null}
      {dialogo === "corregir" ? <DialogoCorregir pqr={pqr} alCerrar={cerrar} alHecho={hecho} /> : null}
      {dialogo === "responder" ? <DialogoResponder pqr={pqr} alCerrar={cerrar} alHecho={hecho} /> : null}
      {dialogo === "reabrir" ? <DialogoReabrir pqr={pqr} alCerrar={cerrar} alHecho={hecho} /> : null}
      {dialogo === "siniestro" ? <DialogoSiniestro pqr={pqr} alCerrar={cerrar} alHecho={hecho} /> : null}
    </div>
  );
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <Tarjeta className="flex flex-col gap-4">
        <h2 id={id} className="font-display text-xl font-bold text-navy-900">
          {titulo}
        </h2>
        {children}
      </Tarjeta>
    </section>
  );
}

function Dato({ etiqueta, children, ancho }: { etiqueta: string; children: ReactNode; ancho?: boolean }) {
  return (
    <div className={`flex flex-col ${ancho ? "sm:col-span-2" : ""}`}>
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base break-words text-ink">{children}</dd>
    </div>
  );
}

const DATOS = "grid grid-cols-1 gap-3 sm:grid-cols-2";

const porPerdidaODano = (pqr: PqrDetalle) => pqr.motivo_reclamo === "PERDIDA" || pqr.motivo_reclamo === "DANO";

function Solicitud({ pqr, alCambiarResponsable }: { pqr: PqrDetalle; alCambiarResponsable: () => void }) {
  const enLinea = useEnLinea();
  const conValor = porPerdidaODano(pqr);
  return (
    <Seccion titulo={T.seccionSolicitud}>
      <dl className={DATOS}>
        <Dato etiqueta={T.quePide} ancho>
          <span className="whitespace-pre-wrap">{pqr.descripcion}</span>
        </Dato>
        {pqr.motivo_reclamo ? <Dato etiqueta={T.motivoReclamo}>{MOTIVO_RECLAMO[pqr.motivo_reclamo]}</Dato> : null}
        {conValor ? (
          <Dato etiqueta={T.valorDeclarado}>
            {pqr.valor_declarado === null ? T.noDeclarado : pesosExactos(pqr.valor_declarado)}
          </Dato>
        ) : null}
        <Dato etiqueta={T.quienPresenta}>{`${pqr.nombre} · ${RELACION_PQR[pqr.relacion]}`}</Dato>
        <Dato etiqueta={T.contacto}>{[pqr.telefono, pqr.correo].filter(Boolean).join(" · ")}</Dato>
        <Dato etiqueta={T.canal}>{CANAL_PQR[pqr.canal]}</Dato>
        <Dato etiqueta={T.recibida}>{fechaCorta(pqr.recibida_en)}</Dato>
        <Dato etiqueta={T.registrada}>{fechaHoraCorta(pqr.creado_en)}</Dato>
        <Dato etiqueta={T.registradaPor}>{pqr.registrado_por_nombre ?? "—"}</Dato>
        <Dato etiqueta={T.responsable}>
          <span className="flex flex-wrap items-center gap-3">
            {pqr.responsable?.nombre ?? "—"}
            {pqr.acciones_permitidas.includes("RESPONSABLE") ? (
              <Boton
                variante="secundario"
                aria-label={T.cambiarResponsable}
                disabled={!enLinea}
                onClick={alCambiarResponsable}
              >
                {ACCION_PQR.RESPONSABLE}
              </Boton>
            ) : null}
          </span>
        </Dato>
        <Dato etiqueta={T.cuenta}>{pqr.cuenta_nombre ?? TEXTOS_PQR.sinCuenta}</Dato>
      </dl>
    </Seccion>
  );
}

/** El envío de la PQR. El plazo de entrega sale de la ficha del envío: la de la PQR no dice si ya se entregó. */
function Envio({ envio: e, cuenta }: { envio: NonNullable<PqrDetalle["envio"]>; cuenta: string | null }) {
  const { conCuenta } = useParamsUrl();
  const ficha = useEnvio(e.id);
  return (
    <Seccion titulo={T.seccionEnvio}>
      <dl className={DATOS}>
        <Dato etiqueta={T.guia}>
          <Link to={`/consola/envios/${e.id}${conCuenta}`} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
            {e.guia_lucg}
          </Link>
        </Dato>
        <Dato etiqueta={T.cuenta}>{cuenta ?? TEXTOS_PQR.sinCuenta}</Dato>
        <Dato etiqueta={T.estadoEnvio}>
          <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} />
        </Dato>
        <Dato etiqueta={TEXTOS_PLAZO.etiqueta}>
          {ficha.data ? (
            <PlazoEntrega envio={ficha.data} />
          ) : ficha.isError ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" onClick={() => void ficha.refetch()}>
                  Reintentar
                </Boton>
              }
            >
              No pudimos cargar el plazo.
            </Aviso>
          ) : (
            <Esqueleto className="h-6 w-32" />
          )}
        </Dato>
      </dl>
    </Seccion>
  );
}

function Investigacion({ pqr, alDeclararSiniestro }: { pqr: PqrDetalle; alDeclararSiniestro: () => void }) {
  const notas = pqr.movimientos.filter((m) => m.tipo === "NOTA");
  return (
    <Seccion titulo={T.seccionInvestigacion}>
      {notas.length > 0 ? (
        <ul className="flex flex-col gap-3">
          {notas.map((m) => (
            <li key={m.id} className="flex flex-col border-l-4 border-line pl-3">
              <span className="text-base break-words whitespace-pre-wrap text-ink">{m.texto}</span>
              <span className="text-sm text-muted">{autor(m)}</span>
            </li>
          ))}
        </ul>
      ) : null}
      <FormularioNota id={pqr.id} permitida={pqr.acciones_permitidas.includes("NOTA")} />
      <Siniestro pqr={pqr} alDeclarar={alDeclararSiniestro} />
    </Seccion>
  );
}

/** El botón si la API permite declarar; si el envío ya no tiene bultos que lo admitan, por qué no sale (D-03). */
function Siniestro({ pqr, alDeclarar }: { pqr: PqrDetalle; alDeclarar: () => void }) {
  const enLinea = useEnLinea();
  const puede = (useYo().data?.permisos ?? []).includes("envios.siniestro");

  if (pqr.acciones_permitidas.includes("SINIESTRO")) {
    return (
      <Boton variante="secundario" className="self-start" disabled={!enLinea} onClick={alDeclarar}>
        {ACCION_PQR.SINIESTRO}
      </Boton>
    );
  }
  if (!puede || !porPerdidaODano(pqr) || pqr.estado === "CERRADA" || pqr.envio?.bultos_siniestrables.length !== 0) {
    return null;
  }
  return <p className="text-base text-ink">{TEXTOS_SINIESTRO_PQR.noAdmite(pqr.envio.estado_nombre)}</p>;
}

function FormularioNota({ id, permitida }: { id: string; permitida: boolean }) {
  const enviar = useNotaPqr(id);
  const intencion = useIntencion();
  const enLinea = useEnLinea();
  const [texto, setTexto] = useState("");
  const [falta, setFalta] = useState(false);

  function agregar() {
    const cuerpo = { texto: texto.trim() };
    if (cuerpo.texto === "") return setFalta(true);
    const { clave } = intencion(cuerpo);
    enviar.mutate(
      { ...cuerpo, clave },
      {
        onSuccess: () => {
          // La misma nota otra vez es otra intención.
          intencion.olvidar(clave);
          setTexto("");
        },
      },
    );
  }

  const error = enviar.isError ? <Aviso tipo="error">{textoErrorPqr(enviar.error, T.falloNota)}</Aviso> : null;
  // Si otra persona la cerró mientras se escribía, el rechazo se dice aunque el formulario ya no esté.
  // Sin permiso y con algo escrito, queda a la vista para copiarlo.
  if (!permitida) {
    if (texto.trim() === "") return error;
    return (
      <div className="flex flex-col gap-3">
        <AreaTexto etiqueta={T.nota} ayuda={T.notaSoloLectura} value={texto} readOnly />
        {error}
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3">
      <AreaTexto
        etiqueta={T.nota}
        ayuda={T.ayudaNota}
        maxLength={4000}
        value={texto}
        disabled={enviar.isPending}
        error={falta ? FALTAS_PQR.nota : undefined}
        onChange={(e) => {
          setTexto(e.target.value);
          setFalta(false);
        }}
      />
      {error}
      <Boton
        variante="secundario"
        className="self-start"
        ocupado={enviar.isPending}
        disabled={!enLinea || enviar.isPending}
        onClick={agregar}
      >
        {ACCION_PQR.NOTA}
      </Boton>
      <LineaSinConexion />
    </div>
  );
}

const autor = (m: MovimientoPqr) => [m.actor_nombre, fechaHoraCorta(m.registrado_en)].filter(Boolean).join(" · ");

function Respuestas({ pqr }: { pqr: PqrDetalle }) {
  const respuestas = pqr.movimientos.filter((m) => m.tipo === "RESPUESTA");
  return (
    <Seccion titulo={T.seccionRespuestas}>
      {respuestas.length === 0 ? (
        <p className="text-base text-muted">Aún no hay respuestas.</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {respuestas.map((m) => (
            <Respuesta key={m.id} pqrId={pqr.id} respuesta={m} />
          ))}
        </ul>
      )}
    </Seccion>
  );
}

function Respuesta({ pqrId, respuesta: m }: { pqrId: string; respuesta: MovimientoPqr }) {
  const adjunto = usePqrUrlAdjunto(pqrId);
  const enLinea = useEnLinea();

  function ver() {
    // La pestaña se abre en el clic; la URL firmada llega después y no se guarda (T-4.3-44).
    const ventana = abrirVentanaPdf();
    adjunto.mutate(m.id, {
      onSuccess: ({ url }) => {
        if (ventana) ventana.location.href = url;
        else window.open(url, "_blank", "noopener,noreferrer");
      },
      onError: () => ventana?.close(),
    });
  }

  const cabecera = [m.fecha ? fechaCorta(m.fecha) : null, m.canal ? CANAL_PQR[m.canal] : null, m.actor_nombre];
  return (
    <li className="flex flex-col items-start gap-1 border-l-4 border-line pl-3">
      <span className="text-base break-words whitespace-pre-wrap text-ink">{m.texto}</span>
      <span className="text-sm text-muted">{cabecera.filter(Boolean).join(" · ")}</span>
      {m.a_tiempo !== null && m.vence_en ? (
        <span className="text-sm text-ink">
          {`${m.a_tiempo ? T.aTiempo : T.fueraDePlazo} · ${textoLimitePqr(m.vence_en)}`}
        </span>
      ) : null}
      {m.tiene_adjunto ? (
        <Boton variante="secundario" ocupado={adjunto.isPending} disabled={!enLinea || adjunto.isPending} onClick={ver}>
          {T.verAdjunto}
        </Boton>
      ) : null}
      {adjunto.isError ? <Aviso tipo="error">{T.falloAdjunto}</Aviso> : null}
    </li>
  );
}

type Datos = NonNullable<MovimientoPqr["antes"]>;

/** Cada dato que una corrección puede cambiar: su etiqueta en el historial y cómo se escribe. */
const CORREGIBLES: [keyof Datos, string, (d: Datos) => string][] = [
  ["clase", TEXTOS_PQR.columnaClase, (d) => (d.clase ? CLASE_PQR[d.clase].texto : "—")],
  ["motivo_reclamo", T.motivoReclamo, (d) => (d.motivo_reclamo ? MOTIVO_RECLAMO[d.motivo_reclamo] : "—")],
  [
    "valor_declarado",
    T.valorDeclarado,
    (d) => (d.valor_declarado ? pesosExactos(d.valor_declarado) : T.noDeclarado),
  ],
  ["cuenta_nombre", T.cuenta, (d) => d.cuenta_nombre ?? TEXTOS_PQR.sinCuenta],
  ["guia_lucg", T.seccionEnvio, (d) => d.guia_lucg ?? "—"],
  ["recibida_en", T.recibida, (d) => (d.recibida_en ? fechaCorta(d.recibida_en) : "—")],
  ["inicio_plazo", TEXTOS_REAPERTURA_PQR.fecha, (d) => (d.inicio_plazo ? fechaCorta(d.inicio_plazo) : "—")],
  ["vence_en", "Límite", (d) => (d.vence_en ? fechaCorta(d.vence_en) : "—")],
];

/** Las líneas propias de cada movimiento; los ids nunca llegan: la API los resuelve a nombres. */
function detalle(m: MovimientoPqr): string[] {
  const antes = m.antes ?? {};
  const despues = m.despues ?? {};
  switch (m.tipo) {
    case "RESPONSABLE":
      return [textoCambio(T.responsable, antes.responsable_nombre ?? "—", despues.responsable_nombre ?? "—")];
    case "CORRECCION": {
      const cambios = CORREGIBLES.filter(
        ([campo]) =>
          (antes[campo] ?? null) !== (despues[campo] ?? null) &&
          // Sin reapertura el inicio del plazo es la fecha de recepción: no se dice dos veces.
          !(campo === "inicio_plazo" && despues.inicio_plazo === despues.recibida_en),
      ).map(([, etiqueta, texto]) => textoCambio(etiqueta, texto(antes), texto(despues)));
      return [...cambios, `${T.motivo}: ${m.motivo ?? "—"}`];
    }
    case "SINIESTRO":
      return [`${T.bultos}: ${(despues.bultos ?? []).join(", ")}`];
    case "REAPERTURA":
      return [
        m.texto ?? "",
        m.fecha ? `${TEXTOS_REAPERTURA_PQR.fecha}: ${fechaCorta(m.fecha)}` : "",
        m.vence_en ? textoLimitePqr(m.vence_en) : "",
      ].filter(Boolean);
    case "RESPUESTA":
      return [[m.fecha ? fechaCorta(m.fecha) : null, m.canal ? CANAL_PQR[m.canal] : null].filter(Boolean).join(" · ")];
    default:
      return [];
  }
}

/** Todo salvo las notas, que ya están en «Investigación», en el orden de la API. */
function Historial({ movimientos }: { movimientos: MovimientoPqr[] }) {
  return (
    <Seccion titulo={T.seccionHistorial}>
      <ol className="flex flex-col gap-3">
        {movimientos
          .filter((m) => m.tipo !== "NOTA")
          .map((m) => (
            <li key={m.id} className="flex flex-col border-l-4 border-line pl-3">
              <span className="text-base font-bold text-ink">{TIPO_MOVIMIENTO_PQR[m.tipo]}</span>
              {detalle(m).map((linea, i) => (
                <span key={i} className="text-base break-words text-ink">
                  {linea}
                </span>
              ))}
              <span className="text-sm text-muted">{autor(m)}</span>
            </li>
          ))}
      </ol>
    </Seccion>
  );
}
