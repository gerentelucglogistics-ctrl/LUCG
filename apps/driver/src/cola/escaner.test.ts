import { describe, expect, it, vi } from "vitest";

const overrides = vi.hoisted(() => ({ actual: null as null | { locateFile: (r: string, p: string) => string } }));
vi.mock("zxing-wasm/reader", () => ({
  setZXingModuleOverrides: (o: { locateFile: (r: string, p: string) => string }) => {
    overrides.actual = o;
  },
  getZXingModule: vi.fn(),
  readBarcodesFromImageData: vi.fn(),
}));

describe("escáner sin red", () => {
  it("locateFile devuelve el wasm local y nunca jsdelivr", async () => {
    await import("./escaner");
    expect(overrides.actual).not.toBeNull();
    const wasm = overrides.actual!.locateFile("zxing_reader.wasm", "https://fastly.jsdelivr.net/npm/zxing-wasm/");
    expect(wasm).toContain("zxing_reader");
    expect(wasm).not.toContain("jsdelivr");
  });

  it("filtrarRepeticiones ignora el mismo código dentro de REPETICION_MS y deja pasar otro", async () => {
    const { filtrarRepeticiones, REPETICION_MS } = await import("./escaner");
    let t = 1000;
    const leidas: string[] = [];
    const avisar = filtrarRepeticiones((r) => leidas.push(r.texto), () => t);
    avisar({ texto: "A", ms: 1 });
    t += 100;
    avisar({ texto: "A", ms: 1 });
    avisar({ texto: "B", ms: 1 });
    t += REPETICION_MS;
    avisar({ texto: "B", ms: 1 });
    expect(leidas).toEqual(["A", "B", "B"]);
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

  it("dos escaneos seguidos sobre el mismo video: apagar el primero no vacía el del segundo; apagar el segundo sí", async () => {
    const { iniciarEscaneo } = await import("./escaner");
    const pistaA = { stop: vi.fn() };
    const pistaB = { stop: vi.fn() };
    const streamA = { getTracks: () => [pistaA] };
    const streamB = { getTracks: () => [pistaB] };
    const getUserMedia = vi.fn().mockResolvedValueOnce(streamA).mockResolvedValueOnce(streamB);
    vi.stubGlobal("navigator", { mediaDevices: { getUserMedia } });
    vi.stubGlobal("document", { createElement: () => ({ width: 0, height: 0, getContext: () => null }) });
    vi.stubGlobal("requestAnimationFrame", vi.fn(() => 1));
    vi.stubGlobal("cancelAnimationFrame", vi.fn());
    const video = { srcObject: null as unknown, videoWidth: 0, play: vi.fn(async () => {}) };
    try {
      const detenerA = await iniciarEscaneo(video as unknown as HTMLVideoElement, () => {});
      const detenerB = await iniciarEscaneo(video as unknown as HTMLVideoElement, () => {});
      expect(video.srcObject).toBe(streamB);
      detenerA();
      expect(pistaA.stop).toHaveBeenCalledOnce();
      expect(video.srcObject).toBe(streamB);
      detenerB();
      expect(pistaB.stop).toHaveBeenCalledOnce();
      expect(video.srcObject).toBeNull();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
