import { Aviso, Boton, Campo, Casilla, EstadoLista, Esqueleto, VisorEscaneo, useEstadoDemo, type TipoAviso } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { iniciarEscaneo, precargarEscaner } from "../cola/escaner";
import { registrarLectura, registrarRecepcion, type LeidoPor } from "../cola/eventos";
import { db, type BultoLocal } from "../db";
import { Marco } from "./Marco";

const TEXTO_ERROR_CAMARA = "No pudimos abrir la cámara. Toca «Reintentar» o usa «Escribir guía».";
const TEXTO_SIN_PERMISO = "Permite el uso de la cámara para escanear.";
// La cámara lee varias veces por segundo el mismo código: se ignora la repetición inmediata.
const REPETICION_MS = 2000;

type Resultado = { tipo: TipoAviso; texto: string };

export default function Recepcion() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const video = useRef<HTMLVideoElement>(null);
  const detenerCamara = useRef<(() => void) | null>(null);
  const bultosRef = useRef<BultoLocal[]>([]);
  const recibidosRef = useRef(new Set<string>());
  const ultima = useRef({ texto: "", en: 0 });
  const [bultos, setBultos] = useState<BultoLocal[] | null>(null);
  const [camara, setCamara] = useState<"ok" | "error" | "sin-permiso">("ok");
  const [intento, setIntento] = useState(0);
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [guia, setGuia] = useState("");

  useEffect(() => {
    void precargarEscaner().catch(() => {});
    const sub = liveQuery(() => db.bultos.toArray()).subscribe({
      next: (filas) => {
        bultosRef.current = filas;
        for (const b of filas) if (b.estado_local === "recibido") recibidosRef.current.add(b.bulto_ref);
        setBultos(filas);
      },
      error: () => setBultos([]),
    });
    return () => sub.unsubscribe();
  }, []);

  const cargando = demo === "cargando" || bultos === null;
  const vacio = !cargando && (demo === "vacio" || bultos.length === 0);
  const mostrarVisor = !cargando && !vacio;

  // Una sola pantalla: la cámara se abre aquí y no se navega con ella abierta (Pitfall 5).
  useEffect(() => {
    if (!mostrarVisor || demo === "error" || !video.current) return;
    let cancelado = false;
    iniciarEscaneo(video.current, ({ texto, ms }) => void procesar(texto, "escaner", ms)).then(
      (detener) => {
        if (cancelado) detener();
        else detenerCamara.current = detener;
      },
      (e: unknown) => {
        if (!cancelado) setCamara(e instanceof DOMException && e.name === "NotAllowedError" ? "sin-permiso" : "error");
      },
    );
    return () => {
      cancelado = true;
      detener();
    };
  }, [mostrarVisor, demo, intento]);

  function detener() {
    detenerCamara.current?.();
    detenerCamara.current = null;
  }

  async function procesar(texto: string, leido_por: LeidoPor, ms: number | null) {
    const ahora = Date.now();
    if (leido_por === "escaner" && ultima.current.texto === texto && ahora - ultima.current.en < REPETICION_MS) return;
    ultima.current = { texto, en: ahora };
    const bulto = bultosRef.current.find((b) => b.bulto_ref === texto);
    // D-17: el texto de códigos que no son de la ruta no se guarda ni se muestra.
    if (leido_por === "escaner") await registrarLectura({ leyo: true, ms, enRuta: Boolean(bulto) }).catch(() => {});
    if (!bulto) {
      setResultado({ tipo: "error", texto: "Este bulto no está en tu ruta" });
      return;
    }
    if (recibidosRef.current.has(bulto.bulto_ref)) {
      setResultado({ tipo: "alerta", texto: "Ya escaneaste este bulto" });
      return;
    }
    recibidosRef.current.add(bulto.bulto_ref);
    try {
      await registrarRecepcion({ bulto_ref: bulto.bulto_ref, envio_ref: bulto.envio_ref, leido_por, ms });
      navigator.vibrate?.(80);
      setResultado({ tipo: "ok", texto: "Bulto recibido" });
    } catch {
      recibidosRef.current.delete(bulto.bulto_ref);
      setResultado({ tipo: "error", texto: "No pudimos guardar la recepción en el teléfono. Intenta de nuevo." });
    }
  }

  function escribirGuia(e: FormEvent) {
    e.preventDefault();
    const texto = guia.trim();
    if (!texto) return;
    setGuia("");
    void procesar(texto, "manual", null);
  }

  function reintentar() {
    setCamara("ok");
    setIntento((n) => n + 1);
  }

  function terminar() {
    detener();
    navegar("/prototipo/ruta");
  }

  const lista = bultos ?? [];
  const recibidos = lista.filter((b) => b.estado_local === "recibido").length;
  const errorCamara = demo === "error" || camara === "error";

  return (
    <Marco
      titulo="Recibir bultos"
      atras="/prototipo/ruta"
      accion={
        <Boton tamano="pwa-principal" onClick={terminar}>
          Terminar recepción
        </Boton>
      }
    >
      {cargando ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-48 w-full" />
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-12 w-full" />
        </div>
      ) : vacio ? (
        <EstadoLista estado="vacio" titulo="No tienes bultos por recibir" instruccion="Descarga tu ruta con señal en «Mi ruta de hoy»." />
      ) : (
        <>
          <VisorEscaneo
            refVideo={video}
            escaneados={recibidos}
            total={lista.length}
            textoProgreso={`${recibidos} de ${lista.length} bultos recibidos`}
            ayuda="Apunta la cámara al código de barras"
            resultado={resultado ? <Aviso tipo={resultado.tipo}>{resultado.texto}</Aviso> : undefined}
          />
          {camara === "sin-permiso" ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={reintentar}>
                  Reintentar
                </Boton>
              }
            >
              {TEXTO_SIN_PERMISO}
            </Aviso>
          ) : errorCamara ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={reintentar}>
                  Reintentar
                </Boton>
              }
            >
              {TEXTO_ERROR_CAMARA}
            </Aviso>
          ) : null}
          <form onSubmit={escribirGuia} className="flex flex-col gap-2">
            <Campo
              tamano="pwa"
              etiqueta="Escribir guía"
              value={guia}
              onChange={(e) => setGuia(e.target.value)}
              autoCapitalize="characters"
              autoComplete="off"
              enterKeyHint="done"
            />
            <Boton type="submit" variante="secundario" tamano="pwa" disabled={!guia.trim()}>
              Agregar guía
            </Boton>
          </form>
          <ul className="flex flex-col">
            {lista.map((b) => (
              <li key={b.bulto_ref}>
                <Casilla
                  tamano="pwa"
                  disabled
                  marcada={b.estado_local === "recibido"}
                  alCambiar={() => {}}
                  etiqueta={`${b.bulto_ref} · ${b.estado_local === "recibido" ? "recibido" : "pendiente"}`}
                />
              </li>
            ))}
          </ul>
        </>
      )}
    </Marco>
  );
}
