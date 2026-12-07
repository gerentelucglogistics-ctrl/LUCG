import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useResumen } from "./consultas";
import { ErrorApi, esError4xx } from "./errores";
import { fecha, fechaHora, pesos } from "./formato";
import { useCuenta } from "./useCuenta";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) }, supabase: {} }));

function envoltura(ruta = "/") {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={[ruta]}>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}

beforeEach(() => GET.mockReset());

describe("errores", () => {
  it("esError4xx distingue 4xx de 5xx y de errores de red", () => {
    expect(esError4xx(new ErrorApi(404, "NO_ENCONTRADO"))).toBe(true);
    expect(esError4xx(new ErrorApi(400, "X"))).toBe(true);
    expect(esError4xx(new ErrorApi(500, "X"))).toBe(false);
    expect(esError4xx(new TypeError("Failed to fetch"))).toBe(false);
  });
});

describe("formato", () => {
  it("fechaHora muestra la hora de Bogotá", () => {
    expect(fechaHora("2026-11-30T05:00:00Z")).toBe("2026-11-30 00:00");
    expect(fecha("2026-12-01T03:00:00Z")).toBe("2026-11-30");
  });
  it("pesos usa separador de miles es-CO", () => {
    expect(pesos(1234567)).toBe("$ 1.234.567");
    expect(pesos("5000")).toBe("$ 5.000");
  });
});

describe("useCuenta", () => {
  it("devuelve la cuenta de la URL", () => {
    GET.mockResolvedValue({ data: [{ id: "a", nombre: "A", tipo: "ALIADO", contrato_vigente: true }] });
    const { result } = renderHook(() => useCuenta(), { wrapper: envoltura("/?cuenta=zzz") });
    expect(result.current.cuentaId).toBe("zzz");
  });

  it("sin ?cuenta= toma la primera con contrato vigente y la escribe en la URL", async () => {
    GET.mockResolvedValue({
      data: [
        { id: "sin", nombre: "S", tipo: "ALIADO", contrato_vigente: false },
        { id: "con", nombre: "C", tipo: "ALIADO", contrato_vigente: true },
      ],
    });
    const { result } = renderHook(() => ({ c: useCuenta(), loc: useLocation() }), { wrapper: envoltura("/") });
    await waitFor(() => expect(result.current.c.cuentaId).toBe("con"));
    await waitFor(() => expect(result.current.loc.search).toBe("?cuenta=con"));
  });
});

describe("useResumen", () => {
  it("una respuesta sin data deja la consulta en error", async () => {
    GET.mockResolvedValue({ data: undefined, error: { title: "NO_AUTORIZADO" }, response: { status: 403 } });
    const { result } = renderHook(() => useResumen("c1"), { wrapper: envoltura() });
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(result.current.error).toBeInstanceOf(ErrorApi);
    expect((result.current.error as ErrorApi).status).toBe(403);
  });
});
