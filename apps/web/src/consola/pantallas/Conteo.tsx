import { Aviso, Boton, Campo, DialogoConfirmacion, Pestanas, Tabla, type ColumnaTabla } from "@lucg/ui";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { Camara } from "../lib/Camara";
import { EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import {
  useAnularConteo,
  useCerrarConteo,
  useConteo,
  useLeerEnConteo,
  useUrlPdfConteo,
  useYo,
  type LecturaRegistrada,
  type ResultadoLecturaConteo,
} from "../lib/consultas";
import { fechaHora } from "../lib/formato";
import { senalLectura } from "../lib/senal";
import { ENLACE } from "../lib/textos";
import {
  AYUDA_RESULTADO_CONTEO,
  codigoError,
  TEXTO_LECTURA_REGISTRADA,
  TEXTO_RESULTADO_CONTEO,
  textoAlcance,
  textoCustodia,
  textoErrorBodega,
  textoEstadoOperativo,
} from "../lib/textosBodega";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { EstadoConteoInsignia } from "./Conteos";
import { DialogoRetener } from "./DialogosBodega";

// Conteo de inventario (D-07, D-09..D-13). Abierto: solo se escanea; el contador y el resultado de cada lectura los da
// la API y la pantalla nunca muestra qué bultos debían estar (eso lo calcula el cierre). Cerrado: el reporte congelado
// tal como lo guardó la API, con sus grupos y cifras (T-2.5-55); aquí no se agrupa ni se cuenta nada (regla 5).

type Ficha = NonNullable<ReturnType<typeof useConteo>["data"]>;
type Grupo = "PRESENTE" | "NO_ENCONTRADO" | "FUERA_DE_INVENTARIO" | "NO_IDENTIFICADO" | "MOVIDO" | "FUERA_DEL_FILTRO";

/** Renglón del contenido congelado (ADR-028 §5); la API lo manda como objeto libre. */
type Renglon = {
  grupo: Grupo;
  bulto_id: string | null;
  envio_id: string | null;
  cuenta: string | null;
  guia_lucg: string | null;
  codigo_mostrado: string | null;
  estado: string | null;
  custodia_tipo: string | null;
  zona: string | null;
  codigo_leido: string | null;
  veces: number | null;
};
type Contenido = {
  conteo: { abierto_por_nombre?: string | null; cerrado_por_nombre?: string | null };
  totales: Record<string, number>;
  renglones: Renglon[];
};

/** Pestañas del reporte, en el orden de D-11. */
const GRUPOS: { grupo: Grupo; titulo: string; vacio: string }[] = [
  { grupo: "PRESENTE", titulo: "Presentes", vacio: "Ningún bulto presente." },
  { grupo: "NO_ENCONTRADO", titulo: "No encontrados", vacio: "No faltó ningún bulto." },
  { grupo: "FUERA_DE_INVENTARIO", titulo: "Fuera de inventario", vacio: "Ningún bulto leído estaba fuera de inventario." },
  { grupo: "NO_IDENTIFICADO", titulo: "No identificados", vacio: "Todos los códigos leídos se identificaron." },
  { grupo: "MOVIDO", titulo: "Se movieron", vacio: "Ningún bulto se movió durante el conteo." },
  { grupo: "FUERA_DEL_FILTRO", titulo: "Fuera del filtro", vacio: "Ningún bulto leído quedó fuera del filtro." },
];

const RETENER_NO_UBICADO = "Retener como no ubicado";
const CONFIRMAR_CIERRE = "Al cerrar, el reporte queda congelado y no admite más lecturas.";
const YA_CERRADO = "El conteo ya se cerró. El lector quedó deshabilitado.";
const FALLO_LECTURA = "No pudimos registrar la lectura. Revisa la conexión y toca «Reintentar».";
const SIN_RED = "El conteo necesita conexión. Las lecturas no se guardan sin red: espera a que vuelva.";
const MAX_ULTIMAS = 20;

/** Abre una URL firmada en una pestaña nueva sin darle acceso a la consola; no se guarda (T-2.5-57). */
function abrirUrl(url: string) {
  window.open(url, "_blank", "noopener,noreferrer");
}

export default function Conteo() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = useConteo(id);
  // Un 409 CONTEO_CERRADO al leer se recuerda aunque la ficha pase a mostrar el reporte.
  const [cerradoAlLeer, setCerradoAlLeer] = useState(false);
  const integridad = consulta.isError && codigoError(consulta.error) === "INTEGRIDAD_CONTEO";

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/bodega/conteos${conCuenta}`} className={ENLACE}>
        Volver al inventario
      </Link>
      {cerradoAlLeer ? <Aviso tipo="alerta">{YA_CERRADO}</Aviso> : null}
      {integridad ? (
        <Aviso tipo="error">{textoErrorBodega(consulta.error, "")}</Aviso>
      ) : (
        <EstadoConsulta consulta={consulta} queCargar="el conteo" forma="tarjetas">
          {(c) => <FichaConteo conteo={c} cerradoAlLeer={cerradoAlLeer} alCerrarseAlLeer={() => setCerradoAlLeer(true)} />}
        </EstadoConsulta>
      )}
    </div>
  );
}

function FichaConteo({
  conteo,
  cerradoAlLeer,
  alCerrarseAlLeer,
}: {
  conteo: Ficha;
  cerradoAlLeer: boolean;
  alCerrarseAlLeer: () => void;
}) {
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">Conteo de inventario N.º {conteo.numero}</h1>
        <div className="flex flex-wrap items-center gap-3 text-sm text-ink">
          <EstadoConteoInsignia estado={conteo.estado} />
          <span>{conteo.bodega}</span>
          <span>{textoAlcance(conteo)}</span>
        </div>
      </div>
      {conteo.estado === "ABIERTO" ? (
        <>
          <AccionesConteo conteoId={conteo.id} />
          <SesionConteo conteo={conteo} cerrado={cerradoAlLeer} alCerrarse={alCerrarseAlLeer} />
        </>
      ) : null}
      {conteo.estado === "CERRADO" ? <ReporteConteo conteo={conteo} /> : null}
      {conteo.estado === "ANULADO" ? (
        <Aviso tipo="alerta">
          <span className="block font-bold">
            Conteo anulado{conteo.anulado_en ? ` el ${fechaHora(conteo.anulado_en)}` : ""}. No tiene reporte.
          </span>
          {conteo.motivo_anulacion ? <span className="block">Motivo: {conteo.motivo_anulacion}</span> : null}
        </Aviso>
      ) : null}
    </div>
  );
}

// --- conteo abierto ---

/** Cerrar y anular, solo con `inventario.cerrar` (la API responde 403 de todos modos, T-2.5-56). */
function AccionesConteo({ conteoId }: { conteoId: string }) {
  const enLinea = useEnLinea();
  const puedeCerrar = useYo().data?.permisos.includes("inventario.cerrar") ?? false;
  const cerrar = useCerrarConteo(conteoId);
  const anular = useAnularConteo(conteoId);
  // Una clave por acción, fija en los reintentos (regla 4).
  const [claveCierre] = useState(() => crypto.randomUUID());
  const [claveAnulacion] = useState(() => crypto.randomUUID());
  const [dialogo, setDialogo] = useState<"cerrar" | "anular" | null>(null);
  if (!puedeCerrar) return null;
  const ocupado = cerrar.isPending || anular.isPending;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-3">
        <Boton ocupado={cerrar.isPending} disabled={!enLinea || ocupado} onClick={() => setDialogo("cerrar")}>
          Cerrar conteo
        </Boton>
        <Boton variante="secundario" ocupado={anular.isPending} disabled={!enLinea || ocupado} onClick={() => setDialogo("anular")}>
          Anular
        </Boton>
      </div>
      <LineaSinConexion />
      {cerrar.isError ? (
        <Aviso tipo="error">{textoErrorBodega(cerrar.error, "No pudimos cerrar el conteo. Revisa la conexión e inténtalo de nuevo.")}</Aviso>
      ) : null}
      {anular.isError ? (
        <Aviso tipo="error">{textoErrorBodega(anular.error, "No pudimos anular el conteo. Revisa la conexión e inténtalo de nuevo.")}</Aviso>
      ) : null}
      <DialogoConfirmacion
        abierto={dialogo === "cerrar"}
        alCambiarAbierto={(a) => setDialogo(a ? "cerrar" : null)}
        titulo="Cerrar conteo"
        cuerpo={CONFIRMAR_CIERRE}
        textoVolver="Seguir contando"
        textoConfirmar="Cerrar conteo"
        variante="principal"
        alConfirmar={() => cerrar.mutate({ clave: claveCierre })}
      />
      <DialogoConfirmacion
        abierto={dialogo === "anular"}
        alCambiarAbierto={(a) => setDialogo(a ? "anular" : null)}
        titulo="Anular conteo"
        cuerpo="El conteo anulado no tiene reporte y no admite más lecturas. Escribe por qué se anula."
        textoVolver="Volver"
        textoConfirmar="Anular conteo"
        variante="peligro"
        pideMotivo
        alConfirmar={(motivo) => motivo && anular.mutate({ motivo, clave: claveAnulacion })}
      />
    </div>
  );
}

/** Una lectura de esta sesión: la clave y la hora se fijan al leer y se reusan al reintentar (regla 4, regla 7). */
type Lectura = {
  clave: string;
  codigo: string;
  hora: string;
  estado: "enviando" | "hecha" | "fallo";
  resultado?: ResultadoLecturaConteo;
  guia?: string | null;
  codigoMostrado?: string | null;
  fallo?: string;
};

function SesionConteo({ conteo, cerrado, alCerrarse }: { conteo: Ficha; cerrado: boolean; alCerrarse: () => void }) {
  const enLinea = useEnLinea();
  const leerApi = useLeerEnConteo(conteo.id);
  const campo = useRef<HTMLInputElement>(null);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  const [sesion, setSesion] = useState<Lectura[]>([]);
  const [leidosRespuesta, setLeidosRespuesta] = useState(0);
  // Las lecturas guardadas al abrir la pantalla; las nuevas se agregan arriba desde la sesión.
  const [anteriores] = useState<LecturaRegistrada[]>(() => conteo.ultimas);
  const deshabilitado = !enLinea || cerrado;
  // Las cifras vienen de la API: la ficha refrescada o la respuesta de la última lectura, la que vaya más adelante.
  const leidos = Math.max(conteo.leidos, leidosRespuesta);

  const actualizar = (clave: string, cambio: Partial<Lectura>) =>
    setSesion((s) => s.map((l) => (l.clave === clave ? { ...l, ...cambio } : l)));

  async function enviar(l: Lectura) {
    actualizar(l.clave, { estado: "enviando", fallo: undefined });
    try {
      const r = await leerApi.mutateAsync({ codigo: l.codigo, hora_dispositivo: l.hora, clave: l.clave });
      actualizar(l.clave, { estado: "hecha", resultado: r.resultado, guia: r.guia_lucg, codigoMostrado: r.codigo_mostrado });
      setLeidosRespuesta((n) => Math.max(n, r.leidos));
      senalLectura(r.resultado === "LEIDO");
    } catch (e) {
      senalLectura(false);
      if (codigoError(e) === "CONTEO_CERRADO") {
        setCamara(false);
        alCerrarse();
        actualizar(l.clave, { estado: "fallo", fallo: "El conteo ya se cerró: la lectura no se registró." });
        return;
      }
      actualizar(l.clave, { estado: "fallo", fallo: textoErrorBodega(e, FALLO_LECTURA) });
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || deshabilitado) return;
    const l: Lectura = { clave: crypto.randomUUID(), codigo: limpio, hora: new Date().toISOString(), estado: "enviando" };
    setSesion((s) => [l, ...s]);
    void enviar(l);
  }

  // La cámara llama siempre con el último `leer`.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = leer;
  });

  const textoLeidos = `${leidos} ${leidos === 1 ? "bulto leído" : "bultos leídos"}`;

  return (
    <div className="flex flex-col gap-4">
      <p aria-live="polite" className="flex items-baseline gap-3 text-ink">
        <span data-testid="leidos" className="font-display text-5xl font-bold tabular-nums text-navy-900">
          {leidos}
        </span>
        <span className="text-xl">{leidos === 1 ? "bulto leído" : "bultos leídos"}</span>
      </p>

      {!enLinea ? <Aviso tipo="alerta">{SIN_RED}</Aviso> : null}

      <form
        className="flex flex-col gap-3 md:flex-row md:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          leer(texto);
          setTexto("");
          setTimeout(() => campo.current?.focus(), 0);
        }}
      >
        <div className="flex-1">
          <Campo
            ref={campo}
            etiqueta="Código del bulto o guía"
            ayuda="Escanea cada bulto con el lector o escribe el código y pulsa Enter."
            autoFocus
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={deshabilitado}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <div className="flex gap-3 md:pb-7">
          <Boton type="submit" variante="secundario" disabled={deshabilitado || texto.trim() === ""}>
            Leer
          </Boton>
          <Boton variante="secundario" disabled={deshabilitado} onClick={() => setCamara((c) => !c)}>
            {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
            {camara ? "Cerrar cámara" : "Usar cámara"}
          </Boton>
        </div>
      </form>

      {camara && !deshabilitado ? <Camara textoProgreso={textoLeidos} alLeer={(codigo) => leerDesdeCamara.current(codigo)} /> : null}

      <UltimasLecturas sesion={sesion} anteriores={anteriores} alReintentar={(l) => void enviar(l)} puedeReintentar={!deshabilitado} />
    </div>
  );
}

function UltimasLecturas({
  sesion,
  anteriores,
  alReintentar,
  puedeReintentar,
}: {
  sesion: Lectura[];
  anteriores: LecturaRegistrada[];
  alReintentar: (l: Lectura) => void;
  puedeReintentar: boolean;
}) {
  const filas: ReactNode[] = [
    ...sesion.map((l) => <FilaSesion key={l.clave} lectura={l} alReintentar={alReintentar} puedeReintentar={puedeReintentar} />),
    ...anteriores.map((l) => (
      <Fila key={l.id} titulo={l.guia_lucg ?? l.codigo_leido} detalle={fechaHora(l.leido_en)} resultado={TEXTO_LECTURA_REGISTRADA[l.resultado] ?? l.resultado} />
    )),
  ].slice(0, MAX_ULTIMAS);

  return (
    <section className="flex flex-col gap-2">
      <h2 className="font-display text-xl font-bold text-navy-900">Últimas lecturas</h2>
      {filas.length === 0 ? (
        <p className="text-base text-muted">Aún no hay lecturas. Escanea el primer bulto.</p>
      ) : (
        <ul aria-label="Últimas lecturas" className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
          {filas}
        </ul>
      )}
    </section>
  );
}

function FilaSesion({
  lectura: l,
  alReintentar,
  puedeReintentar,
}: {
  lectura: Lectura;
  alReintentar: (l: Lectura) => void;
  puedeReintentar: boolean;
}) {
  const titulo = l.guia ?? l.codigo;
  const detalle = l.codigoMostrado && l.codigoMostrado !== titulo ? l.codigoMostrado : fechaHora(l.hora);
  if (l.estado === "enviando") return <Fila titulo={titulo} detalle={detalle} resultado="Registrando…" />;
  if (l.estado === "fallo") {
    return (
      <Fila
        titulo={titulo}
        detalle={l.fallo ?? FALLO_LECTURA}
        resultado="Sin registrar"
        accion={
          puedeReintentar ? (
            <Boton variante="secundario" onClick={() => alReintentar(l)} aria-label={`Reintentar ${l.codigo}`}>
              Reintentar
            </Boton>
          ) : undefined
        }
      />
    );
  }
  const resultado = l.resultado!;
  return (
    <Fila
      titulo={titulo}
      detalle={AYUDA_RESULTADO_CONTEO[resultado] ?? detalle}
      resultado={TEXTO_RESULTADO_CONTEO[resultado] ?? resultado}
    />
  );
}

function Fila({ titulo, detalle, resultado, accion }: { titulo: string; detalle: string; resultado: string; accion?: ReactNode }) {
  return (
    <li className="flex flex-col gap-2 px-3 py-2 md:flex-row md:items-center md:justify-between">
      <div className="flex flex-col">
        <span className="text-base font-bold text-ink">{titulo}</span>
        <span className="text-sm text-muted">{detalle}</span>
      </div>
      <div className="flex items-center gap-3">
        <span className="text-base font-bold text-ink">{resultado}</span>
        {accion}
      </div>
    </li>
  );
}

// --- reporte congelado ---

function Dato({ termino, children }: { termino: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-sm text-muted">{termino}</dt>
      <dd className="text-base font-bold text-ink">{children}</dd>
    </div>
  );
}

function ReporteConteo({ conteo }: { conteo: Ficha }) {
  const enLinea = useEnLinea();
  const pdf = useUrlPdfConteo(conteo.id);
  const [pestana, setPestana] = useState<Grupo>("PRESENTE");
  const contenido = conteo.contenido as Contenido | null;
  if (!contenido) return <Aviso tipo="error">No pudimos leer el reporte del conteo. Recarga la página.</Aviso>;
  const datos = contenido.conteo;
  const huella = conteo.huella;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3">
        <Boton
          variante="secundario"
          ocupado={pdf.isPending}
          disabled={!enLinea || pdf.isPending}
          onClick={() => pdf.mutate(undefined, { onSuccess: (d) => abrirUrl(d.url) })}
        >
          Descargar PDF
        </Boton>
      </div>
      {pdf.isError ? <Aviso tipo="error">{textoErrorBodega(pdf.error, "No pudimos abrir el PDF. Inténtalo de nuevo.")}</Aviso> : null}
      <LineaSinConexion />

      <section className="flex flex-col gap-3 rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta">
        <dl className="grid gap-4 sm:grid-cols-3">
          <Dato termino="Abierto">
            {fechaHora(conteo.abierto_en)}
            {datos.abierto_por_nombre ? ` · ${datos.abierto_por_nombre}` : ""}
          </Dato>
          <Dato termino="Cerrado">
            {conteo.cerrado_en ? fechaHora(conteo.cerrado_en) : "—"}
            {datos.cerrado_por_nombre ? ` · ${datos.cerrado_por_nombre}` : ""}
          </Dato>
          <Dato termino="Huella">
            {huella ? (
              <code title={huella} aria-label={`Huella ${huella}`}>
                {huella.slice(0, 12)}
              </code>
            ) : (
              "—"
            )}
          </Dato>
        </dl>
        <p className="text-sm text-ink">El reporte quedó congelado al cerrar el conteo y la API verificó su huella.</p>
      </section>

      <Pestanas
        valor={pestana}
        alCambiar={(v) => setPestana(v as Grupo)}
        pestanas={GRUPOS.map((g) => ({
          valor: g.grupo,
          titulo: `${g.titulo} (${contenido.totales[g.grupo] ?? 0})`,
          contenido: (
            <TablaGrupo
              grupo={g.grupo}
              titulo={g.titulo}
              vacio={g.vacio}
              conteoId={conteo.id}
              actuales={conteo.no_encontrados_actuales ?? []}
              renglones={contenido.renglones.filter((r) => r.grupo === g.grupo)}
            />
          ),
        }))}
      />
    </div>
  );
}

type Retener = { envioId: string; bultoId: string; codigo: string };
type Actual = NonNullable<Ficha["no_encontrados_actuales"]>[number];

function TablaGrupo({
  grupo,
  titulo,
  vacio,
  conteoId,
  actuales,
  renglones,
}: {
  grupo: Grupo;
  titulo: string;
  vacio: string;
  conteoId: string;
  /** Situación de hoy de los no encontrados (ME-02): la API decide cuáles se pueden retener todavía. */
  actuales: Actual[];
  renglones: Renglon[];
}) {
  const enLinea = useEnLinea();
  const { conCuenta } = useParamsUrl();
  const puedeRetener = useYo().data?.permisos.includes("envios.bloquear") ?? false;
  const [retener, setRetener] = useState<Retener | null>(null);
  const [hecho, setHecho] = useState<string | null>(null);
  const actual = new Map(actuales.map((a) => [a.bulto_id, a]));

  /** Qué ofrecer por cada no encontrado: retener si la API lo dice retenible; si no, por qué no. */
  function accionNoEncontrado(r: Renglon): ReactNode {
    const a = r.bulto_id ? actual.get(r.bulto_id) : undefined;
    if (!a || !r.envio_id) return "—";
    if (a.retenible) {
      const codigo = r.codigo_mostrado ?? r.guia_lucg ?? "";
      return (
        <Boton
          variante="secundario"
          disabled={!enLinea}
          aria-label={`${RETENER_NO_UBICADO} ${codigo}`.trim()}
          onClick={() => setRetener({ envioId: r.envio_id!, bultoId: a.bulto_id, codigo })}
        >
          {RETENER_NO_UBICADO}
        </Boton>
      );
    }
    if (a.movimiento_posterior) return "Tuvo movimientos después del conteo";
    if (a.estado === "BLOQUEADO_BODEGA") return "Retenido";
    return textoEstadoOperativo(a.estado);
  }

  if (renglones.length === 0) return <p className="text-base text-ink">{vacio}</p>;

  const guia: ColumnaTabla<Renglon> = {
    clave: "guia",
    titulo: "Guía",
    celda: (r) =>
      r.envio_id ? (
        <Link to={`/consola/envios/${r.envio_id}${conCuenta}`} className={ENLACE}>
          {r.guia_lucg ?? "Ver envío"}
        </Link>
      ) : (
        (r.guia_lucg ?? "—")
      ),
  };
  const bulto: ColumnaTabla<Renglon> = { clave: "bulto", titulo: "Bulto", celda: (r) => r.codigo_mostrado ?? "—" };
  const cuenta: ColumnaTabla<Renglon> = { clave: "cuenta", titulo: "Cuenta", celda: (r) => r.cuenta ?? "—" };
  const zona: ColumnaTabla<Renglon> = { clave: "zona", titulo: "Zona", celda: (r) => r.zona ?? "—" };
  const estado: ColumnaTabla<Renglon> = {
    clave: "estado",
    titulo: "Estado actual",
    celda: (r) => (r.estado ? textoEstadoOperativo(r.estado) : "—"),
  };
  const custodia: ColumnaTabla<Renglon> = {
    clave: "custodia",
    titulo: "Custodia actual",
    celda: (r) => (r.custodia_tipo ? textoCustodia(r.custodia_tipo) : "—"),
  };

  let columnas: ColumnaTabla<Renglon>[];
  if (grupo === "NO_IDENTIFICADO") {
    columnas = [
      { clave: "codigo", titulo: "Código leído", celda: (r) => r.codigo_leido ?? "—" },
      { clave: "veces", titulo: "Veces", numerica: true, celda: (r) => String(r.veces ?? 1) },
    ];
  } else if (grupo === "FUERA_DE_INVENTARIO") {
    columnas = [guia, bulto, cuenta, estado, custodia];
  } else if (grupo === "NO_ENCONTRADO" && puedeRetener) {
    columnas = [
      guia,
      bulto,
      cuenta,
      zona,
      { clave: "accion", titulo: "Acción", celda: accionNoEncontrado },
    ];
  } else {
    columnas = [guia, bulto, cuenta, zona];
  }

  return (
    <div className="flex flex-col gap-3">
      {hecho ? <Aviso tipo="ok">{hecho}</Aviso> : null}
      <Tabla
        etiqueta={titulo}
        columnas={columnas}
        filas={renglones}
        claveFila={(r) => r.bulto_id ?? `codigo-${r.codigo_leido ?? ""}`}
      />
      <DialogoRetener
        envioId={retener?.envioId ?? ""}
        bultoNoUbicado={retener ? { bultoId: retener.bultoId, conteoId } : undefined}
        abierto={retener !== null}
        alCerrar={() => setRetener(null)}
        alRetenido={() => {
          // La acción de la tabla la vuelve a decir la API: retener invalida la ficha del conteo.
          if (retener) setHecho(`Bulto ${retener.codigo} retenido como no ubicado en conteo.`);
          setRetener(null);
        }}
      />
    </div>
  );
}
