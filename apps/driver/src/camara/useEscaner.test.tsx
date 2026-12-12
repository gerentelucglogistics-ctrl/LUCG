import { renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { useEscaner } from "./useEscaner";

const simulado = vi.hoisted(() => ({ iniciarEscaneo: vi.fn() }));

vi.mock("../cola/escaner", () => ({
  precargarEscaner: async () => {},
  iniciarEscaneo: simulado.iniciarEscaneo,
}));

describe("useEscaner", () => {
  it("al cerrar y volver a abrir la cámara olvida el error de la apertura anterior (WR-05)", async () => {
    simulado.iniciarEscaneo.mockRejectedValueOnce(new DOMException("no", "NotAllowedError"));
    simulado.iniciarEscaneo.mockResolvedValue(() => undefined);
    const video = { current: document.createElement("video") };
    const { result, rerender } = renderHook(({ activo }) => useEscaner(video, activo, vi.fn()), {
      initialProps: { activo: true },
    });
    await waitFor(() => expect(result.current.camara).toBe("sin-permiso"));
    rerender({ activo: false });
    rerender({ activo: true });
    expect(result.current.camara).toBe("ok");
    await waitFor(() => expect(simulado.iniciarEscaneo).toHaveBeenCalledTimes(2));
    expect(result.current.camara).toBe("ok");
  });
});
