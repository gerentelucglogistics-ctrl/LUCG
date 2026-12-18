// Fotos de la entrega y de la novedad (D-11, D-12, R45; 3.4 D-02): solo con la cámara, tras la guía, comprimidas en el teléfono con marca de agua
// (guía + hora del dispositivo) y máximo 3. La frescura por `lastModified` es un control de mejor esfuerzo contra fotos
// viejas de la galería (T-3.3-59); la prueba con teléfonos reales queda para 3.5.
import { Aviso, Boton } from "@lucg/ui";
import { Camera, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { comprimir, textoMarca } from "../cola/fotos";
import { GuiaFotos, TEXTO_GUIA_FOTOS } from "./GuiaFotos";
import { MAX_FOTOS } from "./validacion";

/** Un archivo modificado más de 2 minutos antes del toque no salió de la cámara en ese momento (supuesto A4). */
export const FRESCURA_MS = 2 * 60 * 1000;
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
  guia: string;
  fotos: ArrayBuffer[];
  onCambio: (fotos: ArrayBuffer[]) => void;
  /** Se llama antes de abrir la cámara: Android puede recargar la página al volver (Pitfall 6). */
  guardarBorrador: () => Promise<void>;
  error?: string;
  /** Texto de la guía previa; por defecto el de la entrega. */
  textoGuia?: string;
}

type Fallo = "procesar" | "vieja" | null;

export function SeccionFotos({ guia, fotos, onCambio, guardarBorrador, error, textoGuia = TEXTO_GUIA_FOTOS }: Props) {
  const entrada = useRef<HTMLInputElement>(null);
  const toque = useRef<Date>(new Date());
  // La foto llega después de una espera: se agrega sobre la lista más reciente, no sobre la del render del toque.
  const actuales = useRef(fotos);
  useEffect(() => {
    actuales.current = fotos;
  }, [fotos]);
  const [guiaVista, setGuiaVista] = useState(false);
  const [mostrarGuia, setMostrarGuia] = useState(false);
  const [procesando, setProcesando] = useState(false);
  const [fallo, setFallo] = useState<Fallo>(null);
  const [quitada, setQuitada] = useState<{ indice: number; datos: ArrayBuffer } | null>(null);
  const temporizador = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(temporizador.current), []);

  // Con fotos ya tomadas (también las de un borrador recuperado) la guía ya se vio.
  const yaVista = guiaVista || fotos.length > 0;
  const lleno = fotos.length >= MAX_FOTOS;

  function abrirCamara() {
    setMostrarGuia(false);
    setGuiaVista(true);
    toque.current = new Date();
    // El borrador se inicia antes de abrir la cámara; click() debe quedar dentro del gesto del toque.
    void guardarBorrador().catch(() => {});
    entrada.current?.click();
  }

  function alTocar() {
    if (yaVista) abrirCamara();
    else setMostrarGuia(true);
  }

  async function alElegir(archivo: File | undefined) {
    if (entrada.current) entrada.current.value = "";
    if (!archivo) return;
    setFallo(null);
    const momento = toque.current;
    if (archivo.lastModified < momento.getTime() - FRESCURA_MS) {
      setFallo("vieja");
      return;
    }
    setProcesando(true);
    try {
      const datos = await comprimir(archivo, textoMarca(guia, momento));
      onCambio([...actuales.current, datos].slice(0, MAX_FOTOS));
    } catch {
      setFallo("procesar");
    } finally {
      setProcesando(false);
    }
  }

  function quitar(indice: number) {
    clearTimeout(temporizador.current);
    setQuitada({ indice, datos: fotos[indice] });
    onCambio(fotos.filter((_, i) => i !== indice));
    temporizador.current = setTimeout(() => setQuitada(null), DESHACER_MS);
  }

  function deshacer() {
    if (!quitada || lleno) return;
    clearTimeout(temporizador.current);
    const { indice, datos } = quitada;
    onCambio([...fotos.slice(0, indice), datos, ...fotos.slice(indice)]);
    setQuitada(null);
  }

  return (
    <section className="flex flex-col gap-3" aria-labelledby="fotos-titulo">
      <h2 id="fotos-titulo" className="font-display text-xl font-bold text-navy-900">
        Fotos
      </h2>
      <input
        ref={entrada}
        type="file"
        accept="image/*"
        capture="environment"
        className="sr-only"
        tabIndex={-1}
        aria-hidden="true"
        data-testid="entrada-foto"
        onChange={(e) => void alElegir(e.target.files?.[0])}
      />
      {mostrarGuia && !lleno ? (
        <GuiaFotos alConfirmar={abrirCamara} texto={textoGuia} />
      ) : (
        <Boton type="button" variante="secundario" tamano="pwa" onClick={alTocar} disabled={procesando || lleno}>
          <Camera className="size-5" aria-hidden="true" />
          {lleno ? `Máximo ${MAX_FOTOS} fotos` : procesando ? "Procesando foto…" : "Tomar foto"}
        </Boton>
      )}
      {error ? (
        <p role="alert" className="text-base text-estado-error">
          {error}
        </p>
      ) : null}
      {fallo === "vieja" ? <Aviso tipo="error">Toma la foto con la cámara. Esa foto no es de este momento.</Aviso> : null}
      {fallo === "procesar" ? <Aviso tipo="error">No pudimos procesar la foto. Intenta de nuevo.</Aviso> : null}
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
