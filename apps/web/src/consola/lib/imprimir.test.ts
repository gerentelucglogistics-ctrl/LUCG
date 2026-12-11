import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorApi } from "./errores";
import { abrirVentanaPdf, imprimirPdf, LIBERAR_PDF_MS } from "./imprimir";

const crear = vi.fn<(blob: Blob) => string>(() => "blob:pdf");
const revocar = vi.fn();

beforeEach(() => {
  URL.createObjectURL = crear;
  URL.revokeObjectURL = revocar;
});
afterEach(() => {
  crear.mockClear();
  revocar.mockClear();
  vi.restoreAllMocks();
});

const pdf = () => new Blob(["%PDF-1.4"], { type: "application/pdf" });

/** Pestaña abierta en el clic: solo interesan su dirección, `opener` y `close`. */
function ventanaFalsa() {
  return { location: { href: "about:blank" }, opener: {} as unknown, close: vi.fn() };
}
const comoVentana = (v: ReturnType<typeof ventanaFalsa>) => v as unknown as Window;

describe("abrirVentanaPdf", () => {
  it("abre la pestaña en el clic, sin dirección y sin acceso a la consola", () => {
    const v = ventanaFalsa();
    const abrir = vi.spyOn(window, "open").mockImplementation(() => comoVentana(v));
    expect(abrirVentanaPdf()).toBe(v);
    expect(abrir).toHaveBeenCalledWith("", "_blank");
    expect(v.opener).toBeNull();
  });

  it("si el navegador la bloquea devuelve null", () => {
    vi.spyOn(window, "open").mockImplementation(() => null);
    expect(abrirVentanaPdf()).toBeNull();
  });
});

describe("imprimirPdf", () => {
  it("lleva el PDF a la pestaña abierta en el clic y no devuelve enlace", async () => {
    const v = ventanaFalsa();
    const enlace = await imprimirPdf(Promise.resolve({ data: pdf(), response: new Response(null) }), comoVentana(v));
    expect(crear).toHaveBeenCalledOnce();
    expect(crear.mock.calls[0]![0].type).toBe("application/pdf");
    expect(v.location.href).toBe("blob:pdf");
    expect(enlace).toBeNull();
  });

  it("con la pestaña abierta libera la URL del blob un tiempo después, no al abrir", async () => {
    vi.useFakeTimers();
    try {
      await imprimirPdf(Promise.resolve({ data: pdf(), response: new Response(null) }), comoVentana(ventanaFalsa()));
      expect(revocar).not.toHaveBeenCalled();
      vi.advanceTimersByTime(LIBERAR_PDF_MS);
      expect(revocar).toHaveBeenCalledWith("blob:pdf");
    } finally {
      vi.useRealTimers();
    }
  });

  it("sin pestaña (bloqueada) devuelve la URL para el enlace «Abrir PDF» y no la libera sola", async () => {
    vi.useFakeTimers();
    try {
      const enlace = await imprimirPdf(Promise.resolve({ data: pdf(), response: new Response(null) }), null);
      expect(enlace).toBe("blob:pdf");
      vi.advanceTimersByTime(LIBERAR_PDF_MS);
      expect(revocar).not.toHaveBeenCalled();
    } finally {
      vi.useRealTimers();
    }
  });

  it("con un 409 lanza ErrorApi con el código de la API, cierra la pestaña y no crea el blob", async () => {
    const v = ventanaFalsa();
    const error = { title: "CUENTA_CON_CONECTOR", detail: "La cuenta usa un conector" };
    const pedido = imprimirPdf(
      Promise.resolve({ error, response: new Response(null, { status: 409 }) }),
      comoVentana(v),
    );
    await expect(pedido).rejects.toBeInstanceOf(ErrorApi);
    await expect(pedido).rejects.toMatchObject({ status: 409, message: "CUENTA_CON_CONECTOR" });
    expect(crear).not.toHaveBeenCalled();
    expect(v.close).toHaveBeenCalledOnce();
  });
});
