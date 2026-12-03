import { Aviso, Boton, Dialogo, EstadoLista, Esqueleto, Tarjeta, VisorEscaneo, useEstadoDemo, type TipoAviso } from "@lucg/ui";
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { leerResumenCierre, registrarCierreRuta, type ResumenCierre } from "../cola/cierre";
import { iniciarEscaneo, precargarEscaner } from "../cola/escaner";
import { registrarLectura } from "../cola/eventos";
import { Marco } from "./Marco";

const TEXTO_ERROR = "No pudimos cargar el resumen de la ruta. Toca «Reintentar».";
const REPETICION_MS = 2000;

type Resultado = { tipo: TipoAviso; texto: string };

function Dato({ etiqueta, valor }: { etiqueta: string; valor: number }) {
  return (
    <div className="flex items-baseline justify-between gap-3">
      <dt className="text-base text-ink">{etiqueta}</dt>
      <dd className="text-2xl font-bold tabular-nums text-navy-900">{valor}</dd>
    </div>
  );
}

export default function CierreRuta() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const video = useRef<HTMLVideoElement>(null);
  const detenerCamara = useRef<(() => void) | null>(null);
  const ultima = useRef({ texto: "", en: 0 });
  const porDevolverRef = useRef<string[]>([]);
  const escaneadosRef = useRef(new Set<string>());
  const [resumen, setResumen] = useState<ResumenCierre | null>(null);
  const [fallo, setFallo] = useState(false);
  const [escaneados, setEscaneados] = useState<string[]>([]);
  const [faltantes, setFaltantes] = useState<string[]>([]);
  const [camara, setCamara] = useState<"ok" | "error">("ok");
  const [intento, setIntento] = useState(0);
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [confirmar, setConfirmar] = useState<"faltantes" | "cerrar" | null>(null);
  const [cerrada, setCerrada] = useState(false);
  const [falloCierre, setFalloCierre] = useState(false);

  const cargar = useCallback(() => {
    setFallo(false);
    leerResumenCierre().then(
      (r) => {
        porDevolverRef.current = r.porDevolver;
        setResumen(r);
      },
      () => setFallo(true),
    );
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- los setState de `cargar` ocurren después de await (lectura de IndexedDB)
    cargar();
    void precargarEscaner().catch(() => {});
  }, [cargar]);

  const error = demo === "error" || fallo;
  const cargando = !error && (demo === "cargando" || resumen === null);
  const porDevolver = demo === "vacio" ? [] : (resumen?.porDevolver ?? []);
  const vacio = !cargando && !error && porDevolver.length === 0;
  const mostrarVisor = !cargando && !error && !vacio && !cerrada;
  const sinEscanear = porDevolver.filter((b) => !escaneados.includes(b) && !faltantes.includes(b));

  // Una sola pantalla: la cámara se abre aquí y no se navega con ella abierta (Pitfall 5).
  useEffect(() => {
    if (!mostrarVisor || !video.current) return;
    let cancelado = false;
    iniciarEscaneo(video.current, ({ texto, ms }) => void procesar(texto, ms)).then(
      (detener) => {
        if (cancelado) detener();
        else detenerCamara.current = detener;
      },
      () => {
        if (!cancelado) setCamara("error");
      },
    );
    return () => {
      cancelado = true;
      detener();
    };
  }, [mostrarVisor, intento]);

  function detener() {
    detenerCamara.current?.();
    detenerCamara.current = null;
  }

  async function procesar(texto: string, ms: number) {
    const ahora = Date.now();
    if (ultima.current.texto === texto && ahora - ultima.current.en < REPETICION_MS) return;
    ultima.current = { texto, en: ahora };
    const enLista = porDevolverRef.current.includes(texto);
    // D-17: el texto de códigos que no son de la ruta no se guarda ni se muestra.
    await registrarLectura({ leyo: true, ms, enRuta: enLista }).catch(() => {});
    if (!enLista) {
      setResultado({ tipo: "error", texto: "Este bulto no está en tu lista de devolución" });
      return;
    }
    if (escaneadosRef.current.has(texto)) {
      setResultado({ tipo: "alerta", texto: "Ya escaneaste este bulto" });
      return;
    }
    escaneadosRef.current.add(texto);
    navigator.vibrate?.(80);
    setEscaneados([...escaneadosRef.current]);
    setResultado({ tipo: "ok", texto: "Bulto devuelto" });
  }

  function reintentarCamara() {
    setCamara("ok");
    setIntento((n) => n + 1);
  }

  async function cerrar(marcados: string[]) {
    setFalloCierre(false);
    try {
      detener();
      // envio_ref: "RUTA" va dentro de registrarCierreRuta (convención del plan 06).
      await registrarCierreRuta({ devueltos: [...escaneadosRef.current], faltantes: marcados });
      setCerrada(true);
    } catch {
      setFalloCierre(true);
    }
  }

  function alCerrarRuta() {
    if (sinEscanear.length > 0) setConfirmar("cerrar");
    else void cerrar(faltantes);
  }

  function confirmarFaltantes() {
    const marcados = [...faltantes, ...sinEscanear];
    setFaltantes(marcados);
    const eraCierre = confirmar === "cerrar";
    setConfirmar(null);
    if (eraCierre) void cerrar(marcados);
  }

  const lista = porDevolver;
  return (
    <Marco
      titulo="Cerrar ruta"
      atras="/prototipo/ruta"
      accion={
        cerrada ? (
          <Boton tamano="pwa-principal" onClick={() => navegar("/prototipo/ruta")}>
            Volver a mi ruta
          </Boton>
        ) : (
          <Boton tamano="pwa-principal" onClick={alCerrarRuta} disabled={cargando || error}>
            Cerrar ruta
          </Boton>
        )
      }
    >
      {error ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={cargar}>
              Reintentar
            </Boton>
          }
        >
          {TEXTO_ERROR}
        </Aviso>
      ) : cargando ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-24 w-full" />
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-12 w-full" />
        </div>
      ) : (
        <>
          {cerrada ? <Aviso tipo="ok">Ruta cerrada.</Aviso> : null}
          {falloCierre ? <Aviso tipo="error">No pudimos guardar el cierre en el teléfono. Intenta de nuevo.</Aviso> : null}
          <Tarjeta>
            <dl className="flex flex-col gap-2">
              <Dato etiqueta="Entregadas" valor={resumen?.entregadas ?? 0} />
              <Dato etiqueta="Entregas parciales" valor={resumen?.parciales ?? 0} />
              <Dato etiqueta="Con novedad" valor={resumen?.conNovedad ?? 0} />
              <Dato etiqueta="Por devolver a bodega" valor={porDevolver.length} />
            </dl>
          </Tarjeta>
          {mostrarVisor ? (
            <>
              <VisorEscaneo
                refVideo={video}
                escaneados={escaneados.length}
                total={porDevolver.length}
                textoProgreso={`${escaneados.length} de ${porDevolver.length} escaneados`}
                ayuda="Escanea los bultos que devuelves a bodega"
                resultado={resultado ? <Aviso tipo={resultado.tipo}>{resultado.texto}</Aviso> : undefined}
              />
              {camara === "error" ? (
                <Aviso
                  tipo="error"
                  accion={
                    <Boton variante="secundario" tamano="pwa" onClick={reintentarCamara}>
                      Reintentar
                    </Boton>
                  }
                >
                  No pudimos abrir la cámara. Toca «Reintentar».
                </Aviso>
              ) : null}
            </>
          ) : null}
          <section className="flex flex-col gap-2" aria-labelledby="por-devolver">
            <h2 id="por-devolver" className="text-xl font-bold text-navy-900">
              Por devolver a bodega
            </h2>
            {vacio ? (
              <EstadoLista
                estado="vacio"
                titulo="No tienes bultos por devolver"
                instruccion="Todos los bultos de tu ruta quedaron entregados. Toca «Cerrar ruta» para terminar."
              />
            ) : (
              <ul className="flex flex-col divide-y divide-line">
                {lista.map((b) => (
                  <li key={b} className="flex min-h-tactil-pwa items-center justify-between gap-3 text-base text-ink">
                    <span>{b}</span>
                    <span className="font-bold">
                      {escaneados.includes(b) ? "Devuelto" : faltantes.includes(b) ? "Faltante" : "Pendiente"}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {!cerrada && sinEscanear.length > 0 ? (
              <Boton variante="secundario" tamano="pwa" onClick={() => setConfirmar("faltantes")}>
                Marcar como faltante
              </Boton>
            ) : null}
          </section>
        </>
      )}

      <Dialogo
        abierto={confirmar !== null}
        alCambiarAbierto={(abierto) => !abierto && setConfirmar(null)}
        titulo={`¿Marcar ${sinEscanear.length} bultos como faltantes?`}
        descripcion="Quedarán como faltantes bajo tu responsabilidad. Si aparecen, se devuelven a bodega."
        apilado
        pie={
          <>
            <Boton variante="secundario" tamano="pwa" onClick={() => setConfirmar(null)}>
              Volver a escanear
            </Boton>
            <Boton variante="peligro" tamano="pwa" onClick={confirmarFaltantes}>
              Marcar como faltante
            </Boton>
          </>
        }
      />
    </Marco>
  );
}
