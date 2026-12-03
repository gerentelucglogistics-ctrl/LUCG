// Escáner Code128/QR sin red (D-14, D-17). El wasm se sirve local y lo precachea el service worker (T-00.3-30).
// Nunca guarda el texto leído: lo decide la pantalla (guías ajenas solo registran leyó sí/no y ms).
import { getZXingModule, readBarcodesFromImageData, setZXingModuleOverrides } from "zxing-wasm/reader";
import wasmUrl from "zxing-wasm/reader/zxing_reader.wasm?url";

setZXingModuleOverrides({
  locateFile: (ruta: string, prefijo: string) => (ruta.endsWith(".wasm") ? wasmUrl : prefijo + ruta),
});

const FORMATOS: ("Code128" | "QRCode")[] = ["Code128", "QRCode"];
const ANCHO = 640;

export async function precargarEscaner(): Promise<void> {
  await getZXingModule();
}

export async function leerImagen(datos: ImageData): Promise<{ texto: string; formato: string } | null> {
  const r = await readBarcodesFromImageData(datos, { formats: FORMATOS, tryHarder: true, maxNumberOfSymbols: 1 });
  const primero = r.find((x) => x.isValid && x.text);
  return primero ? { texto: primero.text, formato: primero.format } : null;
}

type VideoConCuadros = HTMLVideoElement & {
  requestVideoFrameCallback?: (cb: () => void) => number;
  cancelVideoFrameCallback?: (id: number) => void;
};

/** No navegar (pushState) con la cámara abierta (Pitfall 5). Devuelve `detener`. */
export async function iniciarEscaneo(video: HTMLVideoElement, alLeer: (r: { texto: string; ms: number }) => void): Promise<() => void> {
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
  const v = video as VideoConCuadros;
  v.srcObject = stream;
  await v.play();
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  let activo = true;
  let ocupado = false;
  let id = 0;

  const siguiente = () => {
    if (!activo) return;
    id = v.requestVideoFrameCallback ? v.requestVideoFrameCallback(ciclo) : requestAnimationFrame(ciclo);
  };
  const ciclo = async () => {
    if (!activo) return;
    if (!ocupado && ctx && v.videoWidth > 0) {
      ocupado = true;
      const inicio = performance.now();
      try {
        canvas.width = ANCHO;
        canvas.height = Math.round((v.videoHeight / v.videoWidth) * ANCHO);
        ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
        const r = await leerImagen(ctx.getImageData(0, 0, canvas.width, canvas.height));
        if (r && activo) alLeer({ texto: r.texto, ms: Math.round(performance.now() - inicio) });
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
    stream.getTracks().forEach((t) => t.stop());
    v.srcObject = null;
    canvas.width = 0;
    canvas.height = 0;
  };
}
