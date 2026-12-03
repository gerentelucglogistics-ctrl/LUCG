import { Aviso, Boton } from "@lucg/ui";
import { Camera, X } from "lucide-react";
import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";
import { comprimir, textoMarca } from "../cola/fotos";

const MAX_FOTOS = 8;
const DESHACER_MS = 5000;

function Miniatura({ datos, numero, alQuitar }: { datos: ArrayBuffer; numero: number; alQuitar: () => void }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    const u = URL.createObjectURL(new Blob([datos], { type: "image/jpeg" }));
    // eslint-disable-next-line react-hooks/set-state-in-effect -- la URL del objeto se crea y se revoca con el efecto
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [datos]);
  return (
    <li className="relative size-20 shrink-0">
      {url ? <img src={url} alt={`Foto ${numero}`} className="size-20 rounded-control border border-line object-cover" /> : null}
      <button
        type="button"
        aria-label="Quitar foto"
        onClick={alQuitar}
        className="absolute -top-2 -right-2 flex size-12 items-start justify-end focus-visible:outline-2 focus-visible:outline-foco"
      >
        <span className="flex size-6 items-center justify-center rounded-full bg-navy-900 text-white">
          <X className="size-4" aria-hidden="true" />
        </span>
      </button>
    </li>
  );
}

interface Props {
  envioRef: string;
  fotos: ArrayBuffer[];
  setFotos: Dispatch<SetStateAction<ArrayBuffer[]>>;
  /** Se llama antes de abrir la cámara: guarda el borrador porque Android puede recargar la página (Pitfall 4). */
  guardarBorrador: () => Promise<void>;
}

/** Fotos con guía de privacidad, compresión con marca de agua y «Quitar foto» con deshacer de 5 s. */
export function SeccionFotos({ envioRef, fotos, setFotos, guardarBorrador }: Props) {
  const entrada = useRef<HTMLInputElement>(null);
  const [procesando, setProcesando] = useState(false);
  const [fallo, setFallo] = useState(false);
  const [quitada, setQuitada] = useState<{ indice: number; datos: ArrayBuffer } | null>(null);
  const temporizador = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(temporizador.current), []);

  function abrirCamara() {
    // El borrador se inicia antes de abrir la cámara; click() debe quedar dentro del gesto del toque.
    void guardarBorrador().catch(() => {});
    entrada.current?.click();
  }

  async function alElegir(archivo: File | undefined) {
    if (entrada.current) entrada.current.value = "";
    if (!archivo) return;
    setFallo(false);
    setProcesando(true);
    try {
      const datos = await comprimir(archivo, textoMarca(envioRef, new Date()));
      setFotos((f) => [...f, datos]);
    } catch {
      setFallo(true);
    } finally {
      setProcesando(false);
    }
  }

  function quitar(indice: number) {
    clearTimeout(temporizador.current);
    setQuitada({ indice, datos: fotos[indice] });
    setFotos((f) => f.filter((_, i) => i !== indice));
    temporizador.current = setTimeout(() => setQuitada(null), DESHACER_MS);
  }

  function deshacer() {
    if (!quitada) return;
    clearTimeout(temporizador.current);
    const { indice, datos } = quitada;
    setFotos((f) => [...f.slice(0, indice), datos, ...f.slice(indice)]);
    setQuitada(null);
  }

  return (
    <section className="flex flex-col gap-3" aria-labelledby="fotos-titulo">
      <h2 id="fotos-titulo" className="text-xl font-bold text-navy-900">
        Fotos
      </h2>
      <p className="text-base text-ink">Fotografía el bulto entregado en la puerta. No fotografíes rostros ni documentos.</p>
      <input
        ref={entrada}
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        onChange={(e) => void alElegir(e.target.files?.[0])}
      />
      <Boton type="button" variante="secundario" tamano="pwa" onClick={abrirCamara} disabled={procesando || fotos.length >= MAX_FOTOS}>
        <Camera className="size-5" aria-hidden="true" />
        {procesando ? "Procesando foto…" : "Tomar foto"}
      </Boton>
      {fallo ? <Aviso tipo="error">No pudimos procesar la foto. Intenta de nuevo.</Aviso> : null}
      {fotos.length > 0 ? (
        <>
          <p className="text-base font-medium text-ink">{fotos.length === 1 ? "1 foto" : `${fotos.length} fotos`}</p>
          <ul className="flex flex-wrap gap-3 pt-2">
            {fotos.map((datos, i) => (
              <Miniatura key={`${i}-${datos.byteLength}`} datos={datos} numero={i + 1} alQuitar={() => quitar(i)} />
            ))}
          </ul>
        </>
      ) : null}
      {quitada ? (
        <Aviso
          tipo="info"
          accion={
            <Boton type="button" variante="secundario" tamano="pwa" onClick={deshacer}>
              Deshacer
            </Boton>
          }
        >
          Foto quitada
        </Aviso>
      ) : null}
    </section>
  );
}
