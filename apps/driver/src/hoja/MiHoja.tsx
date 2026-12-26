// «Mi hoja» del repartidor (D-01..D-04 de 3.1, extendida en 3.2 sin rehacerla, ADR-029 §7). Se dibuja siempre desde la
// ruta guardada en el teléfono (D-07): con o sin señal muestra la fecha de la ruta, cuándo se actualizó, lo que falta
// por subir y las paradas. Cada lectura se busca primero en la ruta guardada (D-12): un bulto por recibir entra a la
// cola sin esperar la red; lo que la ruta no conoce se pregunta a la API con señal o se avisa sin encolar (D-16). La
// app no decide qué se acepta: lo decide el servidor (regla 5). Sin botón para no llevar un bulto (D-04). En 3.3 suma
// «Iniciar ruta» (D-01, D-02) y el contador de fotos por subir; cada parada abre su pantalla con «Entregar».
import { Aviso, AvisoSinConexion, Boton, Campo, Esqueleto, Tarjeta, VisorEscaneo, cn } from "@lucg/ui";
import { Camera, CircleAlert, CircleCheck, CloudCheck, CloudUpload, Info, Keyboard, RefreshCw, TriangleAlert, Truck } from "lucide-react";
import { useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useContadoresCola, useEnLinea } from "../cola/contadores";
import { iniciarRuta } from "../cola/entrega";
import { registrarRecepcion, type LeidoPor } from "../cola/eventos";
import { buscarLectura, normalizarLectura } from "../cola/lecturas";
import { cerrarAvisoCambios, leerRutaActual, type CambiosRuta } from "../cola/ruta";
import { cicloCompleto } from "../cola/sync";
import { tomarPosicion } from "../cola/gps";
import { leerTelefono } from "../cola/telefono";
import { useEscaner } from "../camara/useEscaner";
import type { BultoRuta, RutaGuardada } from "../db";
import { textoDesactivado } from "../dispositivo/Revocado";
import { Salir } from "../sesion/Salir";
import { esFalloDeRed, useRecibir, useTransferir, type ConClave } from "./consultas";
import { fechaCorta, horaCorta, hoyBogota } from "./formato";
import { NoSePudoSubir } from "./NoSePudoSubir";
import { Paradas } from "./Paradas";
import {
  TEXTOS,
  textoFallo,
  textoFotosPorSubir,
  textoIniciarNuevos,
  textoLectura,
  textoLoTiene,
  textoNoSubidos,
  textoNuevos,
  textoPorSubir,
  textoQuitados,
  textoRecibido,
  textoRecibidoPorSubir,
  textoRecibidos,
  textoResultado,
  textoRuta,
  textoRutaVieja,
  type TipoResultado,
} from "./textos";
import { useRutaLocal } from "./useRutaLocal";

/** Lo leído con su clave y hora, fijadas al leer: el reintento de la misma lectura las reusa (regla 4). */
type Lectura = { codigo: string; leido_por: LeidoPor } & ConClave;
/** Lectura que no llegó a la API: queda en pantalla con su «Reintentar» aunque se lean otras cajas. */
type Fallida = Lectura & { texto: string };
/** Tarjeta de un bulto que tiene otro repartidor; su clave se fija al mostrarla y se reusa al reintentar «Recibir». */
type Transferible = {
  /** Código leído que mostró la tarjeta: releer esa misma caja no la reemplaza. */
  codigo: string;
  bulto_id: string;
  nombre: string | null;
  guia: string | null;
  posicion: string | null;
} & ConClave;
type Resultado = { tipo: TipoResultado; texto: string };

const nuevaClave = (): ConClave => ({ clave: crypto.randomUUID(), hora: new Date().toISOString() });
// Una caja que la cámara sigue viendo no es otra lectura hasta pasado este tiempo.
const REPETICION_CAMARA_MS = 3000;

// Mapa estático para Tailwind: el color va solo en el ícono y el borde izquierdo (lucg-ui).
const ESTILO: Record<TipoResultado, { borde: string; icono: string; Icono: typeof Info }> = {
  ok: { borde: "border-l-estado-ok", icono: "text-estado-ok", Icono: CircleCheck },
  info: { borde: "border-l-estado-info", icono: "text-estado-info", Icono: Info },
  alerta: { borde: "border-l-estado-alerta", icono: "text-estado-alerta", Icono: TriangleAlert },
  error: { borde: "border-l-estado-error", icono: "text-estado-error", Icono: CircleAlert },
};

const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";

function CajaResultado({ tipo, children }: { tipo: TipoResultado; children: ReactNode }) {
  const { borde, icono, Icono } = ESTILO[tipo] ?? ESTILO.info;
  return (
    <div className={cn("flex items-start gap-3 rounded-control border border-l-4 border-line bg-white p-3 text-lg font-medium text-ink", borde)}>
      <Icono className={cn("mt-0.5 size-6 shrink-0", icono)} aria-hidden="true" />
      <div className="flex-1">{children}</div>
    </div>
  );
}

/**
 * Contador siempre visible (D-17): lo que falta por subir del usuario de la sesión. Con algo que el sistema no aceptó y
 * el repartidor no ha visto, es un botón que abre «No se pudo subir» (D-14).
 */
function Contador({ porSubir, fotos, noSubidos, alAbrir }: { porSubir: number; fotos: number; noSubidos: number; alAbrir: () => void }) {
  const pendientes = [porSubir > 0 ? textoPorSubir(porSubir) : null, fotos > 0 ? textoFotosPorSubir(fotos) : null].filter(Boolean);
  const Icono = pendientes.length === 0 && noSubidos === 0 ? CloudCheck : CloudUpload;
  const texto = (
    <>
      <Icono className="size-5 shrink-0" aria-hidden="true" />
      <span>{pendientes.length === 0 ? TEXTOS.todoSubido : pendientes.join(" · ")}</span>
      {noSubidos > 0 ? (
        <span className="inline-flex items-center gap-1">
          <span aria-hidden="true">·</span>
          <CircleAlert className="size-5 shrink-0 text-estado-error" aria-hidden="true" />
          <span>{textoNoSubidos(noSubidos)}</span>
        </span>
      ) : null}
    </>
  );
  if (noSubidos === 0) {
    return (
      <p role="status" className="inline-flex min-h-tactil-pwa items-center gap-2 text-base font-medium text-ink">
        {texto}
      </p>
    );
  }
  return (
    <Boton variante="fantasma" tamano="pwa" className="h-auto min-h-tactil-pwa px-0 font-medium text-ink" onClick={alAbrir}>
      {texto}
    </Boton>
  );
}

function AvisoCambios({ cambios, alCerrar }: { cambios: CambiosRuta; alCerrar: () => void }) {
  return (
    <Aviso
      tipo="info"
      accion={
        <Boton variante="secundario" tamano="pwa" onClick={alCerrar}>
          {TEXTOS.cerrar}
        </Boton>
      }
    >
      {cambios.quitados > 0 ? <p>{textoQuitados(cambios.quitados)}</p> : null}
      {cambios.nuevos > 0 ? <p>{textoNuevos(cambios.nuevos)}</p> : null}
    </Aviso>
  );
}

const POR_INICIAR = new Set<BultoRuta["estado_local"]>(["recibido", "recibido_pendiente"]);
const YA_INICIADO = new Set<BultoRuta["estado_local"]>(["en_ruta", "en_ruta_pendiente", "entregado", "entregado_pendiente"]);

/**
 * «Iniciar ruta» (D-01, D-02). Con la hoja guardada ABIERTA el botón sigue disponible y avisa que la salida no ha llegado
 * al teléfono (WR-03): la copia puede ser vieja y el repartidor ya salió sin señal. Quien decide es el servidor
 * (HOJA_SIN_SALIDA → «No se pudo subir»). Con bultos recibidos después de iniciar, vuelve a ofrecerse para esos bultos
 * nuevos (recarga).
 */
function IniciarRuta({
  hoja,
  bultos,
  ocupado,
  alIniciar,
}: {
  hoja: NonNullable<RutaGuardada["hoja"]>;
  bultos: BultoRuta[];
  ocupado: boolean;
  alIniciar: () => void;
}) {
  const ayuda = useId();
  if (hoja.estado === "CERRADA") return null;
  const porIniciar = bultos.filter((b) => POR_INICIAR.has(b.estado_local)).length;
  const iniciada = bultos.some((b) => YA_INICIADO.has(b.estado_local));
  if (hoja.estado === "EN_CURSO" && porIniciar === 0 && iniciada) {
    return (
      <p role="status" className="inline-flex min-h-tactil-pwa items-center gap-2 text-lg font-bold text-ink">
        <CircleCheck className="size-6 shrink-0 text-estado-ok" aria-hidden="true" />
        {TEXTOS.rutaIniciada}
      </p>
    );
  }
  const sinSalida = hoja.estado !== "EN_CURSO";
  const deshabilitado = porIniciar === 0;
  const texto = deshabilitado ? TEXTOS.recibeParaIniciar : sinSalida ? TEXTOS.salidaSinConfirmar : null;
  return (
    <div className="flex flex-col gap-2">
      <Boton
        tamano="pwa-principal"
        disabled={deshabilitado || ocupado}
        ocupado={ocupado}
        aria-describedby={texto ? ayuda : undefined}
        onClick={alIniciar}
      >
        <Truck className="size-6" aria-hidden="true" />
        {iniciada ? textoIniciarNuevos(porIniciar) : TEXTOS.iniciarRuta}
      </Boton>
      {texto ? (
        <p id={ayuda} className="text-base text-ink">
          {texto}
        </p>
      ) : null}
    </div>
  );
}

export function MiHoja() {
  const enLinea = useEnLinea();
  const [intentoRuta, setIntentoRuta] = useState(0);
  const local = useRutaLocal(intentoRuta);
  const contadores = useContadoresCola();
  const recibir = useRecibir();
  const transferir = useTransferir();
  const video = useRef<HTMLVideoElement>(null);
  // Las lecturas van de una en una y en orden: la cámara puede leer otra caja antes de que llegue la respuesta, y esa
  // lectura espera su turno en vez de perderse (con señal lenta pasa a menudo).
  const cola = useRef<Lectura[]>([]);
  const enCurso = useRef<Lectura | null>(null);
  const ultimaCamara = useRef<{ codigo: string; en: number } | null>(null);
  const [escaneando, setEscaneando] = useState(false);
  const [escribiendo, setEscribiendo] = useState(false);
  const [codigo, setCodigo] = useState("");
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [fallidas, setFallidas] = useState<Fallida[]>([]);
  const [transferible, setTransferible] = useState<Transferible | null>(null);
  // La tarjeta en pantalla, también para las respuestas que llegan después: solo actualizan la tarjeta que las pidió.
  const tarjeta = useRef<Transferible | null>(null);
  const [falloTransferir, setFalloTransferir] = useState<string | null>(null);
  const [actualizando, setActualizando] = useState(false);
  const [verNoSubidos, setVerNoSubidos] = useState(false);
  const [iniciando, setIniciando] = useState(false);
  const [falloIniciar, setFalloIniciar] = useState<string | null>(null);

  const ruta = local.estado === "con-ruta" ? local.ruta : null;
  const bultos = local.estado === "con-ruta" ? local.bultos : [];
  const hoja = ruta?.hoja ?? null;
  const horaServidor = local.estado === "con-ruta" ? local.horaServidor : null;

  /**
   * «Actualizar»: sube lo pendiente y baja la ruta (D-07). Si la ruta cambió, la descarga guarda el aviso (D-08) igual
   * que en los disparadores automáticos, y la pantalla lo lee de Dexie.
   */
  async function actualizar() {
    setActualizando(true);
    try {
      await cicloCompleto();
    } catch {
      // El ciclo no lanza: cada paso se recupera solo. La ruta guardada sigue en pantalla.
    } finally {
      setActualizando(false);
    }
  }

  function mostrarTarjeta(t: Transferible | null) {
    tarjeta.current = t;
    setTransferible(t);
  }

  async function procesar() {
    if (enCurso.current) return;
    for (let l = cola.current.shift(); l; l = cola.current.shift()) {
      enCurso.current = l;
      try {
        await atender(l);
      } finally {
        enCurso.current = null;
      }
    }
  }

  /** Pone la lectura en la cola; si ese código ya espera o va en camino, no lo repite. */
  function encolar(l: Lectura) {
    if ([enCurso.current, ...cola.current].some((x) => x?.codigo === l.codigo)) return;
    cola.current.push(l);
    void procesar();
  }

  /** Busca la lectura en la ruta guardada (D-12); lo que la ruta no conoce va a la API o al aviso de D-16. */
  async function atender(l: Lectura) {
    setResultado(null);
    mostrarTarjeta(null);
    setFalloTransferir(null);
    let encontrada;
    try {
      const fecha = (await leerRutaActual())?.fecha;
      if (!fecha) return;
      encontrada = await buscarLectura(fecha, l.codigo);
    } catch {
      setResultado({ tipo: "error", texto: TEXTOS.falloGuardar });
      return;
    }
    if (encontrada.resultado === "BULTO") return recibirEnTelefono(l, encontrada.bulto);
    if (encontrada.resultado !== "NO_ESTA") return setResultado(textoLectura(encontrada.resultado));
    return preguntarApi(l);
  }

  /** Bulto de la ruta: si está por recibir entra a la cola sin esperar la red; si no, ya lo tiene. */
  async function recibirEnTelefono(l: Lectura, bulto: BultoRuta) {
    if (bulto.estado_local !== "por_recibir") return setResultado(textoLectura("YA_RECIBIDO"));
    try {
      await registrarRecepcion({ bulto_id: bulto.bulto_id, codigo_leido: l.codigo, leido_por: l.leido_por });
      setResultado({ tipo: "ok", texto: textoRecibidoPorSubir(bulto.codigo_mostrado, bulto.posicion) });
      navigator.vibrate?.(80);
    } catch (e) {
      if (e instanceof Error && e.message === "TELEFONO_DESACTIVADO") {
        const motivo = (await leerTelefono().catch(() => null))?.motivo_revocacion ?? null;
        setResultado({ tipo: "error", texto: textoDesactivado(motivo) });
      } else {
        setResultado({ tipo: "error", texto: TEXTOS.falloGuardar });
      }
    }
  }

  /**
   * Código que la ruta guardada no conoce (D-16): con señal se pregunta a la API como en 3.1 (asignado después de la
   * descarga, de otro repartidor o no está en la hoja); sin señal, o si el pedido no llega, se avisa. Nunca se encola.
   */
  async function preguntarApi(l: Lectura) {
    if (!navigator.onLine) return setResultado({ tipo: "alerta", texto: TEXTOS.fueraDeRuta });
    try {
      const r = await recibir.mutateAsync(l);
      if (r.resultado === "TRANSFERIBLE" && r.bulto_id) {
        mostrarTarjeta({
          codigo: l.codigo,
          bulto_id: r.bulto_id,
          nombre: r.entrega_repartidor_nombre ?? null,
          guia: r.guia_lucg ?? null,
          posicion: r.posicion ?? null,
          ...nuevaClave(),
        });
      } else {
        setResultado(textoResultado(r));
      }
      if (r.resultado === "RECIBIDO") {
        navigator.vibrate?.(80);
        // La ruta guardada aún no tiene este bulto: se baja de nuevo para que aparezca en las paradas.
        void cicloCompleto().catch(() => undefined);
      }
    } catch (e) {
      if (esFalloDeRed(e)) return setResultado({ tipo: "alerta", texto: TEXTOS.fueraDeRuta });
      const fallida = { ...l, texto: textoFallo(e, TEXTOS.falloLectura) };
      setFallidas((f) => [...f.filter((x) => x.clave !== l.clave), fallida]);
    }
  }

  function leer(texto: string, leido_por: LeidoPor) {
    const limpio = normalizarLectura(texto);
    if (!limpio) return;
    if (leido_por === "camara") {
      // La cámara ve la misma caja muchas veces seguidas: sin esto, «Ya lo tienes» taparía el «Recibido» de un instante antes.
      const ahora = performance.now();
      const previa = ultimaCamara.current;
      ultimaCamara.current = { codigo: limpio, en: ahora };
      if (previa?.codigo === limpio && ahora - previa.en < REPETICION_CAMARA_MS) return;
    }
    // Con la tarjeta de «Recibir» abierta, la cámara sigue viendo la misma caja: esa lectura no la reemplaza.
    if (tarjeta.current?.codigo === limpio) return;
    // Leer de nuevo una caja que había fallado es una lectura nueva: reemplaza el fallo anterior.
    setFallidas((f) => f.filter((x) => x.codigo !== limpio));
    encolar({ codigo: limpio, leido_por, ...nuevaClave() });
  }

  // «Escanear bulto» y «Enviar» no exigen red (T-3.2-68): la ruta guardada responde primero.
  const { camara, reintentar } = useEscaner(video, escaneando && hoja !== null, ({ texto }) => leer(texto, "camara"));

  /** «Reintentar» repite la misma lectura con su clave y su hora (regla 4). */
  function reintentarLectura(f: Fallida) {
    setFallidas((t) => t.filter((x) => x.clave !== f.clave));
    encolar({ codigo: f.codigo, leido_por: f.leido_por, clave: f.clave, hora: f.hora });
  }

  function escribirCodigo(e: FormEvent) {
    e.preventDefault();
    if (!codigo.trim()) return;
    leer(codigo, "teclado");
    setCodigo("");
  }

  async function recibirTransferencia() {
    const t = tarjeta.current;
    if (!t || !enLinea) return;
    setFalloTransferir(null);
    try {
      await transferir.mutateAsync(t);
      // La ruta guardada aún no tiene este bulto: se baja de nuevo para que aparezca en las paradas.
      void cicloCompleto().catch(() => undefined);
      // Si otra lectura ya cambió la pantalla, esta respuesta no la pisa.
      if (tarjeta.current?.clave !== t.clave) return;
      setResultado({ tipo: "ok", texto: textoRecibido(t.guia, t.posicion) });
      mostrarTarjeta(null);
      navigator.vibrate?.(80);
    } catch (e) {
      if (tarjeta.current?.clave === t.clave) setFalloTransferir(textoFallo(e, TEXTOS.falloRecibir));
    }
  }

  /**
   * Encola el inicio de ruta de los bultos recibidos (sin red). La posición se pide aquí solo para que el permiso salga
   * dentro del toque (DP-13): se descarta; cada entrega toma su propio punto.
   */
  async function iniciar() {
    if (!ruta) return;
    setFalloIniciar(null);
    void tomarPosicion();
    setIniciando(true);
    try {
      if (await iniciarRuta(ruta.fecha)) navigator.vibrate?.(80);
    } catch (e) {
      const motivo = e instanceof Error ? e.message : "";
      if (motivo === "HOJA_SIN_SALIDA") {
        setFalloIniciar(TEXTOS.faltaSalida);
      } else if (motivo === "TELEFONO_DESACTIVADO") {
        setFalloIniciar(textoDesactivado((await leerTelefono().catch(() => null))?.motivo_revocacion ?? null));
      } else {
        setFalloIniciar(TEXTOS.falloIniciar);
      }
    } finally {
      setIniciando(false);
    }
  }

  const todos = bultos.length;
  const recibidos = bultos.filter((b) => b.estado_local !== "por_recibir").length;

  const botonActualizar = (
    <Boton variante="secundario" tamano="pwa" ocupado={actualizando} disabled={actualizando} onClick={() => void actualizar()}>
      <RefreshCw className="size-5" aria-hidden="true" />
      {TEXTOS.actualizar}
    </Boton>
  );

  let contenido: ReactNode;
  if (local.estado === "cargando") {
    contenido = (
      <div role="status" className="flex flex-col gap-3">
        <span className="sr-only">Cargando…</span>
        <Esqueleto className="h-16 w-full" />
        <Esqueleto className="h-tactil-pwa w-full" />
        <Esqueleto className="h-24 w-full" />
      </div>
    );
  } else if (local.estado === "error") {
    contenido = (
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" tamano="pwa" onClick={() => setIntentoRuta((n) => n + 1)}>
            {TEXTOS.reintentar}
          </Boton>
        }
      >
        {TEXTOS.falloRutaLocal}
      </Aviso>
    );
  } else if (local.estado === "sin-ruta") {
    contenido = enLinea ? (
      <Aviso tipo="info" accion={botonActualizar}>
        {TEXTOS.rutaSinBajar}
      </Aviso>
    ) : (
      <AvisoSinConexion>{TEXTOS.conectateRuta}</AvisoSinConexion>
    );
  } else if (!hoja || !ruta) {
    contenido = (
      <div role="status" className="px-2 py-10 text-center">
        <p className="font-display text-xl font-bold text-navy-900">{TEXTOS.sinHoja}</p>
      </div>
    );
  } else {
    contenido = (
      <>
        <p className="font-display text-3xl font-bold tabular-nums text-navy-900">{textoRecibidos(recibidos, todos)}</p>

        {escaneando ? (
          <>
            <VisorEscaneo
              refVideo={video}
              escaneados={recibidos}
              total={todos}
              textoProgreso={textoRecibidos(recibidos, todos)}
              ayuda={TEXTOS.ayudaCamara}
            />
            {camara !== "ok" ? (
              <Aviso
                tipo="error"
                accion={
                  <Boton variante="secundario" tamano="pwa" onClick={reintentar}>
                    {TEXTOS.reintentar}
                  </Boton>
                }
              >
                {camara === "sin-permiso" ? TEXTOS.camaraSinPermiso : TEXTOS.camaraError}
              </Aviso>
            ) : null}
            <Boton variante="secundario" tamano="pwa" onClick={() => setEscaneando(false)}>
              {TEXTOS.cerrarCamara}
            </Boton>
          </>
        ) : (
          <Boton tamano="pwa-principal" onClick={() => setEscaneando(true)}>
            <Camera className="size-6" aria-hidden="true" />
            {TEXTOS.escanear}
          </Boton>
        )}

        <div aria-live="polite" className="flex flex-col gap-3">
          {resultado ? <CajaResultado tipo={resultado.tipo}>{resultado.texto}</CajaResultado> : null}
          {fallidas.map((f) => (
            <Aviso
              key={f.clave}
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" disabled={!enLinea} onClick={() => reintentarLectura(f)}>
                  {TEXTOS.reintentar}
                  <span className="sr-only"> {f.codigo}</span>
                </Boton>
              }
            >
              <span className="font-bold">{f.codigo}</span>: {f.texto}
            </Aviso>
          ))}
          {transferible ? (
            <Tarjeta className="flex flex-col gap-3 border-l-4 border-l-estado-info">
              <div className="flex items-start gap-3">
                <Info className="mt-0.5 size-6 shrink-0 text-estado-info" aria-hidden="true" />
                <div className="flex flex-col">
                  <p className="text-lg font-bold text-ink">{textoLoTiene(transferible.nombre)}</p>
                  {transferible.guia ? (
                    <p className="text-base text-ink">
                      {transferible.guia}
                      {transferible.posicion ? ` · bulto ${transferible.posicion}` : ""}
                    </p>
                  ) : null}
                </div>
              </div>
              {falloTransferir ? <Aviso tipo="error">{falloTransferir}</Aviso> : null}
              <Boton tamano="pwa" disabled={!enLinea} ocupado={transferir.isPending} onClick={() => void recibirTransferencia()}>
                {TEXTOS.recibir}
              </Boton>
            </Tarjeta>
          ) : null}
        </div>

        {escribiendo ? (
          <form onSubmit={escribirCodigo} className="flex flex-col gap-2">
            <Campo
              tamano="pwa"
              etiqueta={TEXTOS.campoCodigo}
              inputMode="text"
              value={codigo}
              onChange={(e) => setCodigo(e.target.value)}
              autoCapitalize="characters"
              autoComplete="off"
              enterKeyHint="send"
            />
            <Boton type="submit" variante="secundario" tamano="pwa" disabled={!codigo.trim()}>
              {TEXTOS.enviar}
            </Boton>
          </form>
        ) : (
          <Boton variante="secundario" tamano="pwa" onClick={() => setEscribiendo(true)}>
            <Keyboard className="size-5" aria-hidden="true" />
            {TEXTOS.escribir}
          </Boton>
        )}

        <IniciarRuta hoja={hoja} bultos={bultos} ocupado={iniciando} alIniciar={() => void iniciar()} />
        {falloIniciar ? <Aviso tipo="error">{falloIniciar}</Aviso> : null}

        <Paradas ruta={ruta} bultos={bultos} horaServidor={horaServidor} />
      </>
    );
  }

  // Ruta de otro día (pregunta abierta 2): se avisa sin bloquear; aceptar o no lo que se encole lo decide el servidor.
  const rutaVieja = ruta !== null && ruta.fecha < hoyBogota();
  const noSubidos = contadores.rechazadosNoVistos + contadores.fotosRechazadas;

  return (
    <div className="min-h-dvh bg-white text-ink">
      <header
        className={cn("box-content flex h-14 items-center justify-between border-b border-line bg-white pt-[env(safe-area-inset-top)]", LADOS)}
      >
        <span className="font-display text-2xl font-bold text-navy-900">LUCG</span>
        <Salir />
      </header>
      <main className={cn("flex flex-col gap-4 pt-4 pb-[max(2rem,env(safe-area-inset-bottom))]", LADOS)}>
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-bold text-navy-900">{TEXTOS.titulo}</h1>
          {local.estado === "con-ruta" ? (
            <p className="text-base text-ink">
              {textoRuta(fechaCorta(local.ruta.fecha), horaCorta(local.actualizada))}
              {hoja ? ` · Vehículo ${hoja.vehiculo_placa}` : ""}
            </p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Contador porSubir={contadores.porSincronizar} fotos={contadores.fotos} noSubidos={noSubidos} alAbrir={() => setVerNoSubidos((v) => !v)} />
          {local.estado === "con-ruta" ? botonActualizar : null}
        </div>
        {verNoSubidos && noSubidos > 0 ? <NoSePudoSubir /> : null}
        {!enLinea && local.estado !== "sin-ruta" ? <AvisoSinConexion>{TEXTOS.sinSenal}</AvisoSinConexion> : null}
        {rutaVieja && ruta ? (
          <Aviso tipo="alerta" className="text-lg font-bold">
            {textoRutaVieja(fechaCorta(ruta.fecha))}
          </Aviso>
        ) : null}
        {contadores.alertaDosHoras ? <Aviso tipo="alerta">{TEXTOS.alertaDosHoras}</Aviso> : null}
        {local.estado === "con-ruta" && local.cambios ? (
          <AvisoCambios cambios={local.cambios} alCerrar={() => void cerrarAvisoCambios().catch(() => undefined)} />
        ) : null}
        {contenido}
      </main>
    </div>
  );
}
