// «Mi hoja» del repartidor (D-01..D-04), en línea. Cada lectura (cámara o «Escribir código») es una sola llamada: la
// API decide si el bulto queda recibido, si ya lo tiene, si es de otro repartidor o si no está en su hoja (regla 5).
// Sin botón para no llevar un bulto (D-04): lo que no se escanea queda en «Por recibir». 3.2 extiende esta pantalla.
import { Aviso, AvisoSinConexion, Boton, Campo, Esqueleto, Tarjeta, VisorEscaneo, cn } from "@lucg/ui";
import { Camera, CircleAlert, CircleCheck, Info, Keyboard, LogOut, TriangleAlert } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useEnLinea } from "../cola/contadores";
import { useEscaner } from "../camara/useEscaner";
import { supabase } from "../lib";
import { esSinAcceso, useMiHoja, useRecibir, useTransferir, type BultoHoja, type ConClave } from "./consultas";
import { TEXTOS, textoFallo, textoLoTiene, textoRecibido, textoRecibidos, textoResultado, type TipoResultado } from "./textos";

/** Lo leído con su clave y hora, fijadas al leer: el reintento de la misma lectura las reusa (regla 4). */
type Lectura = { codigo: string } & ConClave;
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

// Mapa estático para Tailwind: el color va solo en el ícono y el borde izquierdo (lucg-ui).
const ESTILO: Record<TipoResultado, { borde: string; icono: string; Icono: typeof Info }> = {
  ok: { borde: "border-l-estado-ok", icono: "text-estado-ok", Icono: CircleCheck },
  info: { borde: "border-l-estado-info", icono: "text-estado-info", Icono: Info },
  alerta: { borde: "border-l-estado-alerta", icono: "text-estado-alerta", Icono: TriangleAlert },
  error: { borde: "border-l-estado-error", icono: "text-estado-error", Icono: CircleAlert },
};

const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";

function formatoFecha(fecha: string): string {
  // `fecha` es una fecha de Bogotá (AAAA-MM-DD) que da la API; se formatea sin moverla de día.
  const texto = new Intl.DateTimeFormat("es-CO", { weekday: "long", day: "numeric", month: "long", timeZone: "UTC" }).format(
    new Date(`${fecha}T00:00:00Z`),
  );
  return texto.charAt(0).toUpperCase() + texto.slice(1);
}

function CajaResultado({ tipo, children }: { tipo: TipoResultado; children: ReactNode }) {
  const { borde, icono, Icono } = ESTILO[tipo] ?? ESTILO.info;
  return (
    <div className={cn("flex items-start gap-3 rounded-control border border-l-4 border-line bg-white p-3 text-lg font-medium text-ink", borde)}>
      <Icono className={cn("mt-0.5 size-6 shrink-0", icono)} aria-hidden="true" />
      <div className="flex-1">{children}</div>
    </div>
  );
}

function ListaBultos({ titulo, bultos }: { titulo: string; bultos: BultoHoja[] }) {
  return (
    <section aria-label={titulo} className="flex flex-col gap-2">
      <h2 className="font-display text-xl font-bold text-navy-900">
        {titulo} <span className="tabular-nums text-muted">({bultos.length})</span>
      </h2>
      {bultos.length === 0 ? (
        <p className="text-base text-muted">{TEXTOS.listaVacia}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line rounded-control border border-line">
          {bultos.map((b) => (
            <li key={b.bulto_id} className="flex min-h-tactil-pwa flex-col justify-center px-3 py-2">
              <span className="text-base font-bold text-ink">{b.guia}</span>
              <span className="text-base text-ink">
                {b.codigo_mostrado} · bulto {b.posicion}
              </span>
              {b.municipio ? <span className="text-base text-muted">{b.municipio}</span> : null}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function MiHoja() {
  const enLinea = useEnLinea();
  const cliente = useQueryClient();
  const consulta = useMiHoja();
  const recibir = useRecibir();
  const transferir = useTransferir();
  const video = useRef<HTMLVideoElement>(null);
  // Las lecturas van de una en una y en orden: la cámara puede leer otra caja antes de que llegue la respuesta, y esa
  // lectura espera su turno en vez de perderse (con señal lenta pasa a menudo).
  const cola = useRef<Lectura[]>([]);
  const enCurso = useRef<Lectura | null>(null);
  const [escaneando, setEscaneando] = useState(false);
  const [escribiendo, setEscribiendo] = useState(false);
  const [codigo, setCodigo] = useState("");
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [fallidas, setFallidas] = useState<Fallida[]>([]);
  const [transferible, setTransferible] = useState<Transferible | null>(null);
  // La tarjeta en pantalla, también para las respuestas que llegan después: solo actualizan la tarjeta que las pidió.
  const tarjeta = useRef<Transferible | null>(null);
  const [falloTransferir, setFalloTransferir] = useState<string | null>(null);

  const hoja = consulta.data?.hoja ?? null;

  function mostrarTarjeta(t: Transferible | null) {
    tarjeta.current = t;
    setTransferible(t);
  }

  async function procesar() {
    if (enCurso.current) return;
    for (let l = cola.current.shift(); l; l = cola.current.shift()) {
      enCurso.current = l;
      try {
        await enviar(l);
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

  async function enviar(l: Lectura) {
    setResultado(null);
    mostrarTarjeta(null);
    setFalloTransferir(null);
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
      if (r.resultado === "RECIBIDO") navigator.vibrate?.(80);
    } catch (e) {
      const fallida = { ...l, texto: textoFallo(e, TEXTOS.falloLectura) };
      setFallidas((f) => [...f.filter((x) => x.clave !== l.clave), fallida]);
    }
  }

  function leer(texto: string) {
    const limpio = texto.trim();
    if (!limpio || !enLinea) return;
    // Con la tarjeta de «Recibir» abierta, la cámara sigue viendo la misma caja: esa lectura no la reemplaza.
    if (tarjeta.current?.codigo === limpio) return;
    // Leer de nuevo una caja que había fallado es una lectura nueva: reemplaza el fallo anterior.
    setFallidas((f) => f.filter((x) => x.codigo !== limpio));
    encolar({ codigo: limpio, ...nuevaClave() });
  }

  const { camara, reintentar } = useEscaner(video, escaneando && enLinea && hoja !== null, ({ texto }) => leer(texto));

  /** «Reintentar» repite la misma lectura con su clave y su hora (regla 4). */
  function reintentarLectura(f: Fallida) {
    setFallidas((t) => t.filter((x) => x.clave !== f.clave));
    encolar({ codigo: f.codigo, clave: f.clave, hora: f.hora });
  }

  function escribirCodigo(e: FormEvent) {
    e.preventDefault();
    if (!codigo.trim() || !enLinea) return;
    leer(codigo);
    setCodigo("");
  }

  /**
   * Cierra la sesión en este teléfono (un teléfono compartido pasa a otro repartidor). `scope: "local"` la borra aunque
   * no haya señal; la guardia lleva al ingreso al enterarse del cierre.
   */
  async function salir() {
    await supabase.auth.signOut({ scope: "local" });
    cliente.clear();
  }

  const botonSalir = (
    <Boton variante="fantasma" tamano="pwa" onClick={() => void salir()}>
      <LogOut className="size-5" aria-hidden="true" />
      {TEXTOS.salir}
    </Boton>
  );

  async function recibirTransferencia() {
    const t = tarjeta.current;
    if (!t || !enLinea) return;
    setFalloTransferir(null);
    try {
      await transferir.mutateAsync(t);
      // Si otra lectura ya cambió la pantalla, esta respuesta no la pisa (la lista se refresca igual).
      if (tarjeta.current?.clave !== t.clave) return;
      setResultado({ tipo: "ok", texto: textoRecibido(t.guia, t.posicion) });
      mostrarTarjeta(null);
      navigator.vibrate?.(80);
    } catch (e) {
      if (tarjeta.current?.clave === t.clave) setFalloTransferir(textoFallo(e, TEXTOS.falloRecibir));
    }
  }

  const todos = hoja ? hoja.por_recibir.length + hoja.recibidos.length : 0;
  const recibidos = hoja?.recibidos.length ?? 0;

  let contenido: ReactNode;
  if (consulta.isPending) {
    contenido = (
      <div role="status" className="flex flex-col gap-3">
        <span className="sr-only">Cargando…</span>
        <Esqueleto className="h-16 w-full" />
        <Esqueleto className="h-tactil-pwa w-full" />
        <Esqueleto className="h-24 w-full" />
      </div>
    );
  } else if (consulta.isError && esSinAcceso(consulta.error)) {
    contenido = (
      <Aviso tipo="error" accion={botonSalir}>
        {TEXTOS.sinAcceso}
      </Aviso>
    );
  } else if (consulta.isError) {
    contenido = (
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" tamano="pwa" onClick={() => void consulta.refetch()}>
            {TEXTOS.reintentar}
          </Boton>
        }
      >
        {TEXTOS.falloHoja}
      </Aviso>
    );
  } else if (!hoja) {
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
          <Boton tamano="pwa-principal" disabled={!enLinea} onClick={() => setEscaneando(true)}>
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
            <Boton type="submit" variante="secundario" tamano="pwa" disabled={!enLinea || !codigo.trim()}>
              {TEXTOS.enviar}
            </Boton>
          </form>
        ) : (
          <Boton variante="secundario" tamano="pwa" onClick={() => setEscribiendo(true)}>
            <Keyboard className="size-5" aria-hidden="true" />
            {TEXTOS.escribir}
          </Boton>
        )}

        <ListaBultos titulo={TEXTOS.porRecibir} bultos={hoja.por_recibir} />
        <ListaBultos titulo={TEXTOS.recibidos} bultos={hoja.recibidos} />
      </>
    );
  }

  return (
    <div className="min-h-dvh bg-white text-ink">
      <header
        className={cn("box-content flex h-14 items-center justify-between border-b border-line bg-white pt-[env(safe-area-inset-top)]", LADOS)}
      >
        <span className="font-display text-2xl font-bold text-navy-900">LUCG</span>
        {botonSalir}
      </header>
      <main className={cn("flex flex-col gap-4 pt-4 pb-[max(2rem,env(safe-area-inset-bottom))]", LADOS)}>
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-bold text-navy-900">{TEXTOS.titulo}</h1>
          {consulta.data ? (
            <p className="text-base text-ink">
              {formatoFecha(consulta.data.fecha)}
              {hoja ? ` · Vehículo ${hoja.vehiculo_placa}` : ""}
            </p>
          ) : null}
        </div>
        {!enLinea ? <AvisoSinConexion>{TEXTOS.sinSenal}</AvisoSinConexion> : null}
        {contenido}
      </main>
    </div>
  );
}
