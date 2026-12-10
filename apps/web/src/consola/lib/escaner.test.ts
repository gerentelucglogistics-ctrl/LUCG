import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";

const overrides = vi.hoisted(() => ({ actual: null as null | { locateFile: (r: string, p: string) => string } }));
vi.mock("zxing-wasm/reader", () => ({
  setZXingModuleOverrides: (o: { locateFile: (r: string, p: string) => string }) => {
    overrides.actual = o;
  },
  getZXingModule: vi.fn(),
  readBarcodesFromImageData: vi.fn(),
}));

const leer = (ruta: string) => readFileSync(fileURLToPath(new URL(ruta, import.meta.url)), "utf8");
const copia = leer("./escaner.ts");
const original = leer("../../../../driver/src/cola/escaner.ts");

/** Extrae un fragmento por su inicio y lo normaliza (espacios) para comparar sin depender del formato. */
function fragmento(fuente: string, inicio: string, fin: string): string {
  const desde = fuente.indexOf(inicio);
  if (desde < 0) throw new Error(`no se encontró «${inicio}»`);
  const hasta = fuente.indexOf(fin, desde + inicio.length);
  if (hasta < 0) throw new Error(`no se encontró el fin de «${inicio}»`);
  return fuente.slice(desde, hasta + fin.length).replace(/\s+/g, " ").trim();
}

describe("paridad con el lector de la PWA (apps/driver/src/cola/escaner.ts)", () => {
  it.each([
    ["FORMATOS", "const FORMATOS", ";"],
    ["REPETICION_MS", "export const REPETICION_MS", ";"],
    ["filtrarRepeticiones", "export function filtrarRepeticiones", "\n}\n"],
  ])("%s es idéntico en la copia y en el original", (_, inicio, fin) => {
    expect(fragmento(copia, inicio, fin)).toBe(fragmento(original, inicio, fin));
  });
});

describe("lector de la consola", () => {
  it("locateFile devuelve el wasm local y nunca jsdelivr", async () => {
    await import("./escaner");
    expect(overrides.actual).not.toBeNull();
    const wasm = overrides.actual!.locateFile("zxing_reader.wasm", "https://fastly.jsdelivr.net/npm/zxing-wasm/");
    expect(wasm).toContain("zxing_reader");
    expect(wasm).not.toContain("jsdelivr");
  });

  it("filtrarRepeticiones: misma lectura antes de 2 s se ignora, después se acepta, otra distinta pasa siempre", async () => {
    const { filtrarRepeticiones, REPETICION_MS } = await import("./escaner");
    expect(REPETICION_MS).toBe(2000);
    let t = 1000;
    const leidas: string[] = [];
    const avisar = filtrarRepeticiones((r) => leidas.push(r.texto), () => t);
    avisar({ texto: "A", ms: 1 });
    t += REPETICION_MS - 1;
    avisar({ texto: "A", ms: 1 });
    avisar({ texto: "B", ms: 1 });
    t += REPETICION_MS;
    avisar({ texto: "B", ms: 1 });
    avisar({ texto: "A", ms: 1 });
    expect(leidas).toEqual(["A", "B", "B", "A"]);
  });

  it("si play() falla tras getUserMedia, apaga la cámara, limpia srcObject y propaga el error", async () => {
    const { iniciarEscaneo } = await import("./escaner");
    const pista = { stop: vi.fn() };
    const stream = { getTracks: () => [pista, pista] };
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn(async () => stream) } });
    const error = new DOMException("play() bloqueado", "NotAllowedError");
    const video = { srcObject: null as unknown, play: vi.fn(async () => { throw error; }) };
    try {
      await expect(iniciarEscaneo(video as unknown as HTMLVideoElement, () => {})).rejects.toBe(error);
      expect(pista.stop).toHaveBeenCalledTimes(2);
      expect(video.srcObject).toBeNull();
    } finally {
      vi.unstubAllGlobals();
    }
  });
  it("si otro escaneo ya tomó el video (efecto doble de StrictMode), el que falla no le vacía srcObject", async () => {
    const { iniciarEscaneo } = await import("./escaner");
    const pista = { stop: vi.fn() };
    const stream = { getTracks: () => [pista] };
    const otro = { getTracks: () => [] };
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia: vi.fn(async () => stream) } });
    const abortado = new DOMException("interrumpido por una carga nueva", "AbortError");
    const video = {
      srcObject: null as unknown,
      play: vi.fn(async () => {
        video.srcObject = otro; // el segundo escaneo asigna su stream y aborta este play()
        throw abortado;
      }),
    };
    try {
      await expect(iniciarEscaneo(video as unknown as HTMLVideoElement, () => {})).rejects.toBe(abortado);
      expect(pista.stop).toHaveBeenCalledOnce();
      expect(video.srcObject).toBe(otro);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
