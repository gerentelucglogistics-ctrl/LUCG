// Escáner Code128/QR sin red (D-14, D-17). El wasm se sirve local y lo precachea el service worker (T-00.3-30).
// Nunca guarda el texto leído: lo decide la pantalla (guías ajenas solo registran leyó sí/no y ms).
import { getZXingModule, readBarcodesFromImageData, setZXingModuleOverrides } from "zxing-wasm/reader";
import wasmUrl from "zxing-wasm/reader/zxing_reader.wasm?url";

setZXingModuleOverrides({
  locateFile: (ruta: string, prefijo: string) => (ruta.endsWith(".wasm") ? wasmUrl : prefijo + ruta),
});

const FORMATOS: ("Code128" | "QRCode")[] = ["Code128", "QRCode"];
const ANCHO = 640;
// ~10 lecturas por segundo bastan y no saturan la CPU del teléfono.
const INTERVALO_MS = 100;

export async function precargarEscaner(): Promise<void> {
  await getZXingModule();
}

/** `tryHarder` solo para imágenes sueltas: en video llega otro cuadro enseguida. */
export async function leerImagen(datos: ImageData, tryHarder = true): Promise<{ texto: string; formato: string } | null> {
  const r = await readBarcodesFromImageData(datos, { formats: FORMATOS, tryHarder, maxNumberOfSymbols: 1 });
  const primero = r.find((x) => x.isValid && x.text);
  return primero ? { texto: primero.text, formato: primero.format } : null;
}

type Lectura = { texto: string; ms: number };

/** La cámara lee varias veces por segundo el mismo código: se ignora la repetición inmediata. */
export const REPETICION_MS = 2000;
export function filtrarRepeticiones(alLeer: (r: Lectura) => void, ahora: () => number = Date.now): (r: Lectura) => void {
  let ultima = { texto: "", en: -Infinity };
  return (r) => {
    const en = ahora();
    if (r.texto === ultima.texto && en - ultima.en < REPETICION_MS) return;
    ultima = { texto: r.texto, en };
    alLeer(r);
  };
}

type VideoConCuadros = HTMLVideoElement & {
  requestVideoFrameCallback?: (cb: () => void) => number;
  cancelVideoFrameCallback?: (id: number) => void;
};

/** No navegar (pushState) con la cámara abierta (Pitfall 5). Devuelve `detener`. Ya filtra las repeticiones. */
export async function iniciarEscaneo(video: HTMLVideoElement, alLeer: (r: Lectura) => void): Promise<() => void> {
  const avisar = filtrarRepeticiones(alLeer);
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
  const v = video as VideoConCuadros;
  const apagar = () => {
    stream.getTracks().forEach((t) => t.stop());
    // Solo suelta su propio stream: si otro escaneo ya tomó el video (efecto doble de StrictMode o abrir y cerrar
    // rápido), vaciar srcObject abortaría su play() y la cámara quedaría en error.
    if (v.srcObject === stream) v.srcObject = null;
  };
  v.srcObject = stream;
  try {
    await v.play();
  } catch (e) {
    apagar(); // si no, la cámara quedaría encendida: aún no existe `detener` que la apague
    throw e;
  }
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let activo = true;
  let ocupado = false;
  let ultimoCuadro = 0;
  let id = 0;

  const siguiente = () => {
    if (!activo) return;
    id = v.requestVideoFrameCallback ? v.requestVideoFrameCallback(ciclo) : requestAnimationFrame(ciclo);
  };
  const ciclo = async () => {
    if (!activo) return;
    const inicio = performance.now();
    if (!ocupado && ctx && v.videoWidth > 0 && inicio - ultimoCuadro >= INTERVALO_MS) {
      ocupado = true;
      ultimoCuadro = inicio;
      try {
        // Redimensionar el canvas lo borra y reasigna memoria: solo cuando cambia el video.
        const alto = Math.round((v.videoHeight / v.videoWidth) * ANCHO);
        if (canvas.width !== ANCHO || canvas.height !== alto) {
          canvas.width = ANCHO;
          canvas.height = alto;
        }
        ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
        const r = await leerImagen(ctx.getImageData(0, 0, canvas.width, canvas.height), false);
        if (r && activo) avisar({ texto: r.texto, ms: Math.round(performance.now() - inicio) });
      } catch {
        // un cuadro fallido no detiene el escaneo
      } finally {
        ocupado = false;
      }
    }
    siguiente();
  };
  siguiente();

  return () => {
    activo = false;
    if (v.cancelVideoFrameCallback) v.cancelVideoFrameCallback(id);
    else cancelAnimationFrame(id);
    apagar();
    canvas.width = 0;
    canvas.height = 0;
  };
}
