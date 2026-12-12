import { Aviso, Boton, Campo, Casilla, EstadoLista, Esqueleto, VisorEscaneo, useEstadoDemo, type TipoAviso } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { registrarLectura, registrarRecepcion, type LeidoPor } from "../cola/eventos";
import { db, type BultoLocal } from "../db";
import { Marco } from "./Marco";
import { MAX_GUIA } from "./limites";
import { useEscaner } from "../camara/useEscaner";

const TEXTO_ERROR_CAMARA = "No pudimos abrir la cámara. Toca «Reintentar» o usa «Escribir guía».";
const TEXTO_SIN_PERMISO = "Permite el uso de la cámara para escanear.";

type Resultado = { tipo: TipoAviso; texto: string };

export default function Recepcion() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const video = useRef<HTMLVideoElement>(null);
  const bultosRef = useRef<BultoLocal[]>([]);
  const recibidosRef = useRef(new Set<string>());
  const [bultos, setBultos] = useState<BultoLocal[] | null>(null);
  const [resultado, setResultado] = useState<Resultado | null>(null);
  const [guia, setGuia] = useState("");

  useEffect(() => {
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

  async function procesar(texto: string, leido_por: LeidoPor, ms: number | null) {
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

  const { camara, reintentar, detener } = useEscaner(video, mostrarVisor && demo !== "error", ({ texto, ms }) =>
    void procesar(texto, "escaner", ms),
  );

  function escribirGuia(e: FormEvent) {
    e.preventDefault();
    const texto = guia.trim();
    if (!texto) return;
    setGuia("");
    void procesar(texto, "manual", null);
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
              maxLength={MAX_GUIA}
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
