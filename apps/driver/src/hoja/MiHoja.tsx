// «Mi hoja» del repartidor (D-01..D-04), en línea. Cada lectura (cámara o «Escribir código») es una sola llamada: la
// API decide si el bulto queda recibido, si ya lo tiene, si es de otro repartidor o si no está en su hoja (regla 5).
// Sin botón para no llevar un bulto (D-04): lo que no se escanea queda en «Por recibir». 3.2 extiende esta pantalla.
import { Aviso, AvisoSinConexion, Boton, Campo, Esqueleto, Tarjeta, VisorEscaneo, cn } from "@lucg/ui";
import { Camera, CircleAlert, CircleCheck, Info, Keyboard, TriangleAlert } from "lucide-react";
import { useRef, useState, type FormEvent, type ReactNode } from "react";
import { useEnLinea } from "../cola/contadores";
import { useEscaner } from "../camara/useEscaner";
import { useMiHoja, useRecibir, useTransferir, type BultoHoja, type ConClave } from "./consultas";
import { TEXTOS, textoFallo, textoLoTiene, textoRecibido, textoRecibidos, textoResultado, type TipoResultado } from "./textos";

/** Lo leído con su clave y hora, fijadas al leer: el reintento de la misma lectura las reusa (regla 4). */
type Lectura = { codigo: string } & ConClave;
/** Tarjeta de un bulto que tiene otro repartidor; su clave se fija al mostrarla y se reusa al reintentar «Recibir». */
type Transferible = { bulto_id: string; nombre: string | null; guia: string | null; posicion: string | null } & ConClave;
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
  const { borde, icono, Icono } = ESTILO[tipo];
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
  const consulta = useMiHoja();
  const recibir = useRecibir();
  const transferir = useTransferir();
  const video = useRef<HTMLVideoElement>(null);
  // Evita dos lecturas a la vez (la cámara puede leer otro código antes de que llegue la respuesta).
  const enviando = useRef(false);
  const [escaneando, setEscaneando] = useState(false);
  const [escribiendo, setEscribiendo] = useState(false);
  const [codigo, setCodigo] = useState("");
  const [lectura, setLectura] = useState<Lectura | null>(null);
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [falloLectura, setFalloLectura] = useState<string | null>(null);
  const [transferible, setTransferible] = useState<Transferible | null>(null);
  const [falloTransferir, setFalloTransferir] = useState<string | null>(null);

  const hoja = consulta.data?.hoja ?? null;
  const { camara, reintentar } = useEscaner(video, escaneando && enLinea && hoja !== null, ({ texto }) => leer(texto));

  async function enviar(l: Lectura) {
    enviando.current = true;
    setLectura(l);
    setResultado(null);
    setFalloLectura(null);
    setTransferible(null);
    setFalloTransferir(null);
    try {
      const r = await recibir.mutateAsync(l);
      if (r.resultado === "TRANSFERIBLE" && r.bulto_id) {
        setTransferible({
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
      setFalloLectura(textoFallo(e, TEXTOS.falloLectura));
    } finally {
      enviando.current = false;
    }
  }

  function leer(texto: string) {
    const limpio = texto.trim();
    if (!limpio || !enLinea || enviando.current) return;
    void enviar({ codigo: limpio, ...nuevaClave() });
  }

  function escribirCodigo(e: FormEvent) {
    e.preventDefault();
    if (!codigo.trim() || !enLinea || enviando.current) return;
    leer(codigo);
    setCodigo("");
  }

  async function recibirTransferencia() {
    if (!transferible || !enLinea) return;
    setFalloTransferir(null);
    try {
      await transferir.mutateAsync(transferible);
      setResultado({ tipo: "ok", texto: textoRecibido(transferible.guia, transferible.posicion) });
      setTransferible(null);
      navigator.vibrate?.(80);
    } catch (e) {
      setFalloTransferir(textoFallo(e, TEXTOS.falloRecibir));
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
          {falloLectura && lectura ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" disabled={!enLinea || recibir.isPending} onClick={() => void enviar(lectura)}>
                  {TEXTOS.reintentar}
                </Boton>
              }
            >
              {falloLectura}
            </Aviso>
          ) : null}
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
      <header className={cn("box-content flex h-14 items-center border-b border-line bg-white pt-[env(safe-area-inset-top)]", LADOS)}>
        <span className="font-display text-2xl font-bold text-navy-900">LUCG</span>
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
