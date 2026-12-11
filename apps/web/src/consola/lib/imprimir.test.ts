import { afterEach, beforeEach, describe, expect, it, type MockInstance, vi } from "vitest";
import { ErrorApi } from "./errores";
import { imprimirPdf, LIBERAR_PDF_MS } from "./imprimir";

const crear = vi.fn<(blob: Blob) => string>(() => "blob:pdf");
const revocar = vi.fn();
let abrir: MockInstance<typeof window.open>;

beforeEach(() => {
  URL.createObjectURL = crear;
  URL.revokeObjectURL = revocar;
  abrir = vi.spyOn(window, "open").mockImplementation(() => null);
});
afterEach(() => {
  crear.mockClear();
  revocar.mockClear();
  abrir.mockRestore();
});

const pdf = () => new Blob(["%PDF-1.4"], { type: "application/pdf" });

describe("imprimirPdf", () => {
  it("abre el PDF en una pestaña nueva sin acceso a la consola", async () => {
    await imprimirPdf(Promise.resolve({ data: pdf(), response: new Response(null) }));
    expect(crear).toHaveBeenCalledOnce();
    expect(crear.mock.calls[0]![0].type).toBe("application/pdf");
    expect(abrir).toHaveBeenCalledWith("blob:pdf", "_blank", "noopener");
  });

  it("libera la URL del blob un tiempo después, no al abrir", async () => {
    vi.useFakeTimers();
    try {
      await imprimirPdf(Promise.resolve({ data: pdf(), response: new Response(null) }));
      expect(revocar).not.toHaveBeenCalled();
      vi.advanceTimersByTime(LIBERAR_PDF_MS);
      expect(revocar).toHaveBeenCalledWith("blob:pdf");
    } finally {
      vi.useRealTimers();
    }
  });

  it("con un 409 lanza ErrorApi con el código de la API y no abre nada", async () => {
    const error = { title: "CUENTA_CON_CONECTOR", detail: "La cuenta usa un conector" };
    const pedido = imprimirPdf(Promise.resolve({ error, response: new Response(null, { status: 409 }) }));
    await expect(pedido).rejects.toBeInstanceOf(ErrorApi);
    await expect(pedido).rejects.toMatchObject({ status: 409, message: "CUENTA_CON_CONECTOR" });
    expect(crear).not.toHaveBeenCalled();
    expect(abrir).not.toHaveBeenCalled();
  });
});
