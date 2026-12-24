import { Aviso, Boton, Campo, DialogoConfirmacion, Tabla, type ColumnaTabla } from "@lucg/ui";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useId, useRef, useState, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from "react";
import { Link } from "react-router-dom";
import { Camara } from "../lib/Camara";
import { useIntencion } from "../lib/clave";
import { Cifra, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import {
  useAnularLote,
  useBultosLote,
  useCerrarLote,
  useFaltantesLote,
  useLeerLote,
  useQuitarBulto,
  type AccionLote,
  type useLoteDevolucion,
} from "../lib/consultas";
import { fechaHora } from "../lib/formato";
import { senalLectura } from "../lib/senal";
import { ENLACE } from "../lib/textos";
import {
  BORDE_RESULTADO_LOTE,
  MAX_MOTIVO,
  TEXTOS_LOTE,
  TEXTOS_CERRADO,
  textoErrorDevolucion,
  textoRazonCierre,
  textoResultadoLote,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";

// Lote abierto (D-07, D-08; UI-SPEC, superficie 3): armar por escaneo, revisar y cerrar. Qué entra, qué falta, qué
// bloquea el cierre y todas las cifras vienen de la API (regla 5).

export type FichaLote = NonNullable<ReturnType<typeof useLoteDevolucion>["data"]>;
type Respuesta = Awaited<ReturnType<ReturnType<typeof useLeerLote>["mutateAsync"]>>;
type Bulto = FichaLote["cambiaron"][number];
type Faltante = NonNullable<ReturnType<typeof useFaltantesLote>["data"]>["items"][number];

const T = TEXTOS_LOTE;

type Props = {
  lote: FichaLote;
  /** Las de la API ya cruzadas con los permisos. */
  acciones: AccionLote[];
  campo: RefObject<HTMLInputElement | null>;
  /** Hay un diálogo abierto fuera de esta vista: la cámara no lee. */
  pausado: boolean;
  alCerrarsePorOtro: () => void;
  alCerrar: (numero: number) => void;
};

export function LoteAbierto({ lote, acciones, campo, pausado, alCerrarsePorOtro, alCerrar }: Props) {
  const enLinea = useEnLinea();
  const quitar = useQuitarBulto(lote.id);
  const cerrar = useCerrarLote(lote.id);
  const anular = useAnularLote(lote.id);
  const intencionAnular = useIntencion();
  // El cierre no lleva cuerpo: una sola clave, también al reintentar (regla 4).
  const [claveCierre] = useState(() => crypto.randomUUID());
  // La clave de cada retiro dura hasta que pasa. Es de esa entrada al lote (`leido_en`): si el bulto vuelve a entrar, aunque
  // sea desde otro equipo, se quita con otra.
  const clavesRetiro = useRef(new Map<string, string>());
  const [quitado, setQuitado] = useState<string | null>(null);
  /** El rechazo del cierre, hasta que cambia lo que hay en el lote. */
  const [falloCierre, setFalloCierre] = useState<unknown>(null);
  /** Las lecturas de esta sesión, la última primero: es la que se muestra, responda cuando responda la API. */
  const [sesion, setSesion] = useState<Leida[]>([]);
  const [dialogo, setDialogo] = useState<"cerrar" | "anular" | null>(null);
  const escanea = acciones.includes("ESCANEAR");
  const enfocar = () => setTimeout(() => campo.current?.focus(), 0);

  function abrirDialogo(cual: "cerrar" | "anular") {
    // El diálogo devuelve el foco a lo que lo tenía al abrirse.
    campo.current?.focus();
    setDialogo(cual);
  }

  function retirar(b: Bulto) {
    const entrada = `${b.bulto_id}:${b.leido_en}`;
    const clave = clavesRetiro.current.get(entrada) ?? crypto.randomUUID();
    clavesRetiro.current.set(entrada, clave);
    setQuitado(null);
    setFalloCierre(null);
    quitar.mutate(
      { bulto_id: b.bulto_id, clave },
      {
        onSuccess: () => {
          clavesRetiro.current.delete(entrada);
          // Una lectura suya sin respuesta pudo haber entrado: reintentarla repetiría ese éxito, y ya no está en el lote.
          const codigos = [b.codigo_mostrado, b.guia, b.referencia];
          setSesion((s) => s.filter((l) => l.estado !== "fallo" || !codigos.includes(l.codigo)));
          setQuitado(b.codigo_mostrado);
          enfocar();
        },
      },
    );
  }

  function confirmarCierre() {
    setQuitado(null);
    setFalloCierre(null);
    // Con `mutateAsync`: al refrescarse la ficha esta vista se desmonta antes de que `mutate` llame a sus avisos.
    cerrar.mutateAsync({ clave: claveCierre }).then(
      (r) => alCerrar(r.numero),
      (e: unknown) => {
        setFalloCierre(e);
        enfocar();
      },
    );
  }

  const columnaQuitar: ColumnaTabla<Bulto>[] = escanea
    ? [
        {
          clave: "acciones",
          titulo: T.columnas.acciones,
          celda: (b) => (
            <Boton
              variante="secundario"
              disabled={!enLinea || quitar.isPending || cerrar.isPending}
              aria-label={T.nombreQuitar(b.codigo_mostrado)}
              onClick={() => retirar(b)}
            >
              {T.quitar}
            </Boton>
          ),
        },
      ]
    : [];

  return (
    <div className="flex flex-col gap-4">
      <dl className="grid gap-3 sm:grid-cols-3">
        <Cifra clave="en-lote" etiqueta={T.cifras.enLote} valor={lote.avance.en_lote} />
        <Cifra clave="por-escanear" etiqueta={T.cifras.porEscanear} valor={lote.avance.por_escanear} />
        <Cifra clave="incompletos" etiqueta={T.cifras.incompletos} valor={lote.avance.envios_incompletos} />
      </dl>
      {escanea ? (
        <Lectura
          lote={lote}
          sesion={sesion}
          setSesion={setSesion}
          campo={campo}
          pausado={pausado || dialogo !== null}
          cerrando={cerrar.isPending}
          alCerrarsePorOtro={alCerrarsePorOtro}
          alAgregar={() => {
            clavesRetiro.current.clear();
            setQuitado(null);
            setFalloCierre(null);
          }}
        />
      ) : null}

      {quitado ? <Aviso tipo="ok">{T.quitado(quitado)}</Aviso> : null}
      {quitar.isError ? <Aviso tipo="error">{textoErrorDevolucion(quitar.error, T.falloQuitar)}</Aviso> : null}

      {lote.cambiaron.length > 0 ? (
        <Seccion titulo={T.cambiaron(lote.cambiaron.length)}>
          <Tabla
            etiqueta={T.cambiaronTitulo}
            columnas={[
              columnaGuia<Bulto>(),
              { clave: "bulto", titulo: T.columnas.bulto, celda: (b) => b.codigo_mostrado },
              { clave: "razon", titulo: TEXTOS_CERRADO.columnas.situacion, celda: (b) => T.razonCambio(b.estado_nombre) },
              ...columnaQuitar,
            ]}
            filas={lote.cambiaron}
            claveFila={(b) => b.bulto_id}
          />
        </Seccion>
      ) : null}

      <Faltantes loteId={lote.id} />
      <EnElLote loteId={lote.id} total={lote.avance.en_lote} columnaQuitar={columnaQuitar} />

      {acciones.includes("CERRAR") || acciones.includes("ANULAR") ? (
        <Cierre
          lote={lote}
          acciones={acciones}
          cerrando={cerrar.isPending}
          anulando={anular.isPending}
          alCerrarLote={() => abrirDialogo("cerrar")}
          alAnular={() => abrirDialogo("anular")}
        >
          {falloCierre ? <Aviso tipo="error">{textoErrorDevolucion(falloCierre, T.falloCierre)}</Aviso> : null}
          {anular.isError ? <Aviso tipo="error">{textoErrorDevolucion(anular.error, T.falloAnular)}</Aviso> : null}
        </Cierre>
      ) : null}

      <DialogoConfirmacion
        abierto={dialogo === "cerrar"}
        alCambiarAbierto={(a) => setDialogo(a ? "cerrar" : null)}
        titulo={T.cerrar}
        cuerpo={T.confirmacionCierre(lote.avance.en_lote, lote.envios, lote.envios_para_otro_lote)}
        textoVolver={T.seguirEscaneando}
        textoConfirmar={T.cerrarLote}
        variante="principal"
        alConfirmar={confirmarCierre}
      />
      <DialogoConfirmacion
        abierto={dialogo === "anular"}
        alCambiarAbierto={(a) => setDialogo(a ? "anular" : null)}
        titulo={T.anular}
        cuerpo={T.anularCuerpo}
        textoVolver={T.volverDialogo}
        textoConfirmar={T.anular}
        variante="peligro"
        pideMotivo
        maxMotivo={MAX_MOTIVO}
        alConfirmar={(motivo) => motivo && anular.mutate({ motivo, clave: intencionAnular({ motivo }).clave })}
      />
    </div>
  );
}

// --- faltantes, bultos y cierre ---

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-3">
      <h2 id={id} className="font-display text-xl font-bold text-navy-900">
        {titulo}
      </h2>
      {children}
    </section>
  );
}

function columnaGuia<F extends { envio_id: string; guia: string }>(): ColumnaTabla<F> {
  return { clave: "guia", titulo: T.columnas.guia, celda: (f) => <EnlaceEnvio id={f.envio_id} guia={f.guia} /> };
}

function EnlaceEnvio({ id, guia }: { id: string; guia: string }) {
  const { conCuenta } = useParamsUrl();
  return (
    <Link to={`/consola/envios/${id}${conCuenta}`} className={ENLACE}>
      {guia}
    </Link>
  );
}

function Faltantes({ loteId }: { loteId: string }) {
  const [posicion, setPosicion] = useState(0);
  const consulta = useFaltantesLote(loteId, posicion);
  useNoQuedarEnPaginaVacia(consulta.data, posicion, setPosicion);
  return (
    <Seccion titulo={consulta.data ? T.faltan(consulta.data.total) : T.faltanTitulo}>
      <ListaPaginada<Faltante>
        consulta={consulta}
        etiqueta={T.faltanTitulo}
        queCargar={T.queCargar.faltan}
        vacio={{ titulo: T.nadaPorEscanear, instruccion: "" }}
        columnas={[
          columnaGuia<Faltante>(),
          { clave: "referencia", titulo: T.columnas.referencia, celda: (f) => f.referencia ?? "—" },
          { clave: "avance", titulo: T.columnas.avance, celda: (f) => T.avance(f.en_lote, f.bultos) },
          { clave: "motivo", titulo: T.columnas.motivo, celda: (f) => f.motivo },
        ]}
        claveFila={(f) => f.envio_id}
        alPaginar={setPosicion}
      />
    </Seccion>
  );
}

function EnElLote({
  loteId,
  total,
  columnaQuitar,
}: {
  loteId: string;
  total: number;
  columnaQuitar: ColumnaTabla<Bulto>[];
}) {
  const [posicion, setPosicion] = useState(0);
  const consulta = useBultosLote(loteId, posicion);
  useNoQuedarEnPaginaVacia(consulta.data, posicion, setPosicion);
  return (
    <Seccion titulo={T.enElLote(total)}>
      <ListaPaginada<Bulto>
        consulta={consulta}
        etiqueta={T.enElLoteTitulo}
        queCargar={T.queCargar.bultos}
        vacio={{ titulo: T.vacioTitulo, instruccion: T.vacioInstruccion }}
        columnas={[
          columnaGuia<Bulto>(),
          { clave: "bulto", titulo: T.columnas.bulto, celda: (b) => b.codigo_mostrado },
          { clave: "motivo", titulo: T.columnas.motivo, celda: (b) => b.motivo },
          {
            clave: "agregado",
            titulo: T.columnas.agregado,
            celda: (b) => `${fechaHora(b.leido_en)}${b.leido_por_nombre ? ` · ${b.leido_por_nombre}` : ""}`,
          },
          ...columnaQuitar,
        ]}
        claveFila={(b) => b.bulto_id}
        alPaginar={setPosicion}
      />
    </Seccion>
  );
}

/** Cerrar y anular; si se puede cerrar y por qué no lo dice la API (regla 5) y lo vuelve a exigir al cerrar. */
function Cierre({
  lote,
  acciones,
  cerrando,
  anulando,
  alCerrarLote,
  alAnular,
  children,
}: {
  lote: FichaLote;
  acciones: AccionLote[];
  cerrando: boolean;
  anulando: boolean;
  alCerrarLote: () => void;
  alAnular: () => void;
  children: ReactNode;
}) {
  const enLinea = useEnLinea();
  const idRazones = useId();
  const ocupado = cerrando || anulando;
  return (
    <div className="flex flex-col gap-3 border-t border-line pt-4">
      <div className="flex flex-wrap gap-3">
        {acciones.includes("CERRAR") ? (
          <Boton
            ocupado={cerrando}
            disabled={!lote.puede_cerrar || !enLinea || ocupado}
            aria-describedby={lote.razones.length > 0 ? idRazones : undefined}
            onClick={alCerrarLote}
          >
            {T.cerrar}
          </Boton>
        ) : null}
        {acciones.includes("ANULAR") ? (
          <Boton variante="secundario" ocupado={anulando} disabled={!enLinea || ocupado} onClick={alAnular}>
            {T.anular}
          </Boton>
        ) : null}
      </div>
      {acciones.includes("CERRAR") && lote.razones.length > 0 ? (
        <div id={idRazones} className="flex flex-col gap-1">
          {lote.razones.map((r) => (
            <p key={r.codigo} className="text-base text-ink">
              {textoRazonCierre(r)}
            </p>
          ))}
        </div>
      ) : null}
      <LineaSinConexion />
      {children}
    </div>
  );
}

// --- lectura ---

/** Una lectura de esta sesión: la clave y la hora se fijan al leer y se reusan al reintentar (regla 4, regla 7). */
type Leida = {
  clave: string;
  codigo: string;
  hora: string;
  estado: "enviando" | "hecha" | "fallo";
  respuesta?: Respuesta;
  fallo?: string;
};

/** La API respondió que el bulto no entró: la caja sigue en la pila y hay que apartarla. */
const noEntro = (l: Leida) =>
  l.estado === "hecha" && l.respuesta !== undefined && !["AGREGADO", "YA_EN_LOTE"].includes(l.respuesta.resultado);

function Lectura({
  lote,
  sesion,
  setSesion,
  campo,
  pausado,
  cerrando,
  alCerrarsePorOtro,
  alAgregar,
}: {
  lote: FichaLote;
  sesion: Leida[];
  setSesion: Dispatch<SetStateAction<Leida[]>>;
  campo: RefObject<HTMLInputElement | null>;
  pausado: boolean;
  /** Con el cierre en curso no se lee: el lote ya no admite más. */
  cerrando: boolean;
  alCerrarsePorOtro: () => void;
  alAgregar: () => void;
}) {
  const enLinea = useEnLinea();
  const leerApi = useLeerLote(lote.id);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  const deshabilitado = !enLinea || cerrando;

  const actualizar = (clave: string, cambio: Partial<Leida>) =>
    setSesion((s) => s.map((l) => (l.clave === clave ? { ...l, ...cambio } : l)));

  async function enviar(l: Leida) {
    actualizar(l.clave, { estado: "enviando", fallo: undefined });
    try {
      const respuesta = await leerApi.mutateAsync({ codigo: l.codigo, hora_dispositivo: l.hora, clave: l.clave });
      actualizar(l.clave, { estado: "hecha", respuesta });
      senalLectura(respuesta.resultado === "AGREGADO");
      if (respuesta.resultado === "AGREGADO") alAgregar();
    } catch (e) {
      senalLectura(false);
      if (e instanceof Error && e.message === "LOTE_NO_ABIERTO") {
        alCerrarsePorOtro();
        return;
      }
      actualizar(l.clave, { estado: "fallo", fallo: textoErrorDevolucion(e, T.falloLectura) });
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || deshabilitado) return;
    const l: Leida = { clave: crypto.randomUUID(), codigo: limpio, hora: new Date().toISOString(), estado: "enviando" };
    setSesion((s) => [l, ...s]);
    void enviar(l);
  }

  // La cámara llama siempre con el último `leer`.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = (codigo) => (pausado ? undefined : leer(codigo));
  });

  const ultima = sesion[0];
  const fallidas = sesion.filter((l) => l.estado === "fallo");
  // La última ya se ve arriba; las demás que no entraron se quedan hasta que se vuelva a leer su código.
  const rechazadas = sesion.filter((l, i) => i > 0 && noEntro(l) && sesion.findIndex((x) => x.codigo === l.codigo) === i);

  return (
    <div className="flex flex-col gap-3">
      {!enLinea ? <Aviso tipo="alerta">{T.sinRed}</Aviso> : null}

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
            etiqueta={T.campo}
            ayuda={T.ayudaCampo}
            autoFocus
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={deshabilitado}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-3 md:pb-7">
          <Boton type="submit" variante="secundario" disabled={deshabilitado || texto.trim() === ""}>
            {T.leer}
          </Boton>
          <Boton variante="secundario" disabled={deshabilitado} onClick={() => setCamara((c) => !c)}>
            {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
            {camara ? T.cerrarCamara : T.camara}
          </Boton>
        </div>
      </form>

      {camara && !deshabilitado ? (
        <Camara
          textoProgreso={`${T.cifras.enLote}: ${lote.avance.en_lote}`}
          alLeer={(codigo) => leerDesdeCamara.current(codigo)}
        />
      ) : null}

      <div aria-live="polite" data-testid="resultado-lectura">
        {ultima?.respuesta ? <Resultado respuesta={ultima.respuesta} /> : null}
      </div>

      {fallidas.map((l) => (
        <Aviso
          key={l.clave}
          tipo="error"
          accion={
            <Boton
              variante="secundario"
              disabled={deshabilitado}
              aria-label={`${T.reintentar} ${l.codigo}`}
              onClick={() => void enviar(l)}
            >
              {T.reintentar}
            </Boton>
          }
        >
          <span className="block font-bold">{l.codigo}</span>
          <span className="block">{l.fallo}</span>
        </Aviso>
      ))}
      {rechazadas.map((l) => (
        <Aviso key={l.clave} tipo="error">
          <span className="block font-bold">{l.codigo}</span>
          <span className="block">{textoResultadoLote(l.respuesta!)}</span>
        </Aviso>
      ))}
    </div>
  );
}

function Resultado({ respuesta: r }: { respuesta: Respuesta }) {
  return (
    <div
      className={`rounded-tarjeta border border-l-4 border-line bg-white p-3 ${BORDE_RESULTADO_LOTE[r.resultado]}`}
    >
      <p className="text-base font-bold text-ink">{textoResultadoLote(r)}</p>
      {r.guia ? (
        <p className="text-sm text-muted">
          {r.codigo_mostrado && r.codigo_mostrado !== r.guia ? `${r.guia} · ${r.codigo_mostrado}` : r.guia}
        </p>
      ) : null}
    </div>
  );
}
