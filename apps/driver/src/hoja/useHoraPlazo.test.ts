// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useHoraPlazo } from "./useHoraPlazo";

const TELEFONO = "2026-12-16T12:00:00.000Z";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date(TELEFONO));
});
afterEach(() => vi.useRealTimers());

const montar = (servidor: string | null) => renderHook(() => useHoraPlazo(servidor));

describe("useHoraPlazo (D-14, T-4.3-57)", () => {
  it("sin hora del servidor da la del teléfono", () => {
    expect(montar(null).result.current.toISOString()).toBe(TELEFONO);
  });

  it("da la mayor entre el teléfono y el servidor", () => {
    expect(montar("2026-12-16T11:00:00Z").result.current.toISOString()).toBe(TELEFONO);
    expect(montar("2026-12-16T13:00:00Z").result.current.toISOString()).toBe("2026-12-16T13:00:00.000Z");
  });

  it("con el reloj atrasado tres días da la del servidor", () => {
    vi.setSystemTime(new Date("2026-12-13T12:00:00Z"));
    expect(montar(TELEFONO).result.current.toISOString()).toBe(TELEFONO);
  });

  it("cambia cada 60 s", () => {
    const { result } = montar(null);
    act(() => void vi.advanceTimersByTime(59_000));
    expect(result.current.toISOString()).toBe(TELEFONO);
    act(() => void vi.advanceTimersByTime(1_000));
    expect(result.current.toISOString()).toBe("2026-12-16T12:01:00.000Z");
  });

  it("cambia al volver a la app sin esperar el minuto", () => {
    const { result } = montar(null);
    vi.setSystemTime(new Date("2026-12-16T15:00:00Z"));
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(result.current.toISOString()).toBe("2026-12-16T15:00:00.000Z");
  });

  it("al desmontar limpia el temporizador", () => {
    const { unmount } = montar(null);
    expect(vi.getTimerCount()).toBe(1);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });
});
