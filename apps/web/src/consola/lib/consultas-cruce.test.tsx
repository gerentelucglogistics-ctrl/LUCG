import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useIntencion } from "./clave";
import {
  useAnotarCausa,
  useAvanceCruce,
  useCausasCruce,
  useCorregirCausa,
  useDiaCruce,
  useDiasCruce,
  useDiferenciasCruce,
  useMarcarErrorCorregido,
  useRegistrarInicio,
} from "./consultas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const BASE = "/api/v1/cruce";
const DIA = "2026-12-24";

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidar = vi.spyOn(cliente, "invalidateQueries");
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { envoltura, invalidar };
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockResolvedValue(ok({}));
  POST.mockResolvedValue(ok({ id: "x" }));
});
afterEach(() => vi.useRealTimers());

describe("lecturas del cruce", () => {
  it("cada una pide su ruta con la cuenta", async () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useAvanceCruce("c1");
        useDiasCruce("c1", 50, "POR_EXPLICAR");
        useDiaCruce("c1", DIA);
        useDiferenciasCruce("c1", DIA, { causa: "SIN_CAUSA", posicion: 0 });
        useCausasCruce();
      },
      { wrapper: envoltura },
    );
    await waitFor(() => expect(GET).toHaveBeenCalledTimes(5));
    const enDia = { path: { dia: DIA } };
    expect(GET).toHaveBeenCalledWith(`${BASE}/avance`, { params: { query: { cuenta_id: "c1" } } });
    expect(GET).toHaveBeenCalledWith(`${BASE}/dias`, {
      params: { query: { cuenta_id: "c1", posicion: 50, resultado: "POR_EXPLICAR", limite: 50 } },
    });
    expect(GET).toHaveBeenCalledWith(`${BASE}/dias/{dia}`, { params: { ...enDia, query: { cuenta_id: "c1" } } });
    expect(GET).toHaveBeenCalledWith(`${BASE}/dias/{dia}/diferencias`, {
      params: { ...enDia, query: { cuenta_id: "c1", causa: "SIN_CAUSA", posicion: 0, limite: 50 } },
    });
    expect(GET).toHaveBeenCalledWith(`${BASE}/causas`);
  });

  it("sin cuenta o sin día no pide nada", () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useAvanceCruce(undefined);
        useDiasCruce(undefined, 0);
        useDiaCruce("c1", undefined);
        useDiferenciasCruce(undefined, DIA);
      },
      { wrapper: envoltura },
    );
    expect(GET).not.toHaveBeenCalled();
  });
});

describe("día que se está midiendo", () => {
  const pedidosDelDia = () => GET.mock.calls.filter((c) => c[0] === `${BASE}/dias/{dia}`).length;

  it("sin medición en cola no vuelve a consultar", async () => {
    vi.useFakeTimers();
    GET.mockResolvedValue(ok({ midiendo: false }));
    const { envoltura } = preparar();
    renderHook(() => useDiaCruce("c1", DIA), { wrapper: envoltura });
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(pedidosDelDia()).toBe(1);
  });

  it("repite cada 5 s y para al terminar; entonces refresca la lista, el avance y las diferencias", async () => {
    vi.useFakeTimers();
    GET.mockResolvedValue(ok({ midiendo: true }));
    const { envoltura, invalidar } = preparar();
    renderHook(() => useDiaCruce("c1", DIA), { wrapper: envoltura });
    await act(() => vi.advanceTimersByTimeAsync(5_100));
    expect(pedidosDelDia()).toBe(2);
    expect(invalidar).not.toHaveBeenCalled();

    GET.mockResolvedValue(ok({ midiendo: false }));
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(pedidosDelDia()).toBe(3);
    expect(invalidar.mock.calls.map((c) => c[0]?.queryKey)).toEqual([
      ["cruce", "avance"],
      ["cruce", "dias"],
      ["cruce", "diferencias"],
    ]);
  });
});

describe("escrituras del cruce", () => {
  const causa = { medicion_id: "m1", causa: "OTRA", nota: "Una nota de prueba", filtro: {} };
  const cabecera = (clave: string) => ({ "Idempotency-Key": clave });

  it.each([
    [
      "anotar",
      () => useAnotarCausa("c1", DIA),
      causa,
      `${BASE}/dias/{dia}/causas`,
      { dia: DIA },
      causa,
    ],
    [
      "corregir",
      () => useCorregirCausa("c1"),
      { causaId: "k1", causa: "OTRA", nota: "n", motivo: "m" },
      `${BASE}/causas/{causa_id}/correccion`,
      { causa_id: "k1" },
      { causa: "OTRA", nota: "n", motivo: "m" },
    ],
    [
      "error corregido",
      () => useMarcarErrorCorregido("c1", DIA),
      { nota: "n" },
      `${BASE}/dias/{dia}/error-corregido`,
      { dia: DIA },
      { nota: "n" },
    ],
    ["inicio", () => useRegistrarInicio("c1"), { dia: DIA }, `${BASE}/inicio`, undefined, { dia: DIA }],
  ] as const)("%s manda la clave y la cuenta, e invalida todo el cruce", async (_, hook, valores, ruta, path, body) => {
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => (hook as () => ReturnType<typeof useRegistrarInicio>)(), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ ...valores, clave: "k-1" } as never));
    expect(POST).toHaveBeenCalledWith(ruta, {
      params: { ...(path && { path }), query: { cuenta_id: "c1" }, header: cabecera("k-1") },
      body,
    });
    expect(invalidar).toHaveBeenCalledWith({ queryKey: ["cruce"] });
  });

  it("reintentar un fallo usa la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("sin red"));
    const { envoltura } = preparar();
    const { result } = renderHook(() => ({ intencion: useIntencion(), anotar: useAnotarCausa("c1", DIA) }), {
      wrapper: envoltura,
    });
    const enviar = () =>
      result.current.anotar.mutateAsync({ ...causa, clave: result.current.intencion(causa).clave });
    await act(async () => {
      await expect(enviar()).rejects.toThrow("sin red");
    });
    await act(async () => {
      await enviar();
    });
    const claves = POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(claves).toHaveLength(2);
    expect(claves[0]).toBe(claves[1]);
  });
});
