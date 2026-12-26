import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  pedirIndicadoresXlsx,
  useContadorPlazos,
  useCuentasAdmin,
  useDecidirNovedad,
  useEnvio,
  useHoja,
  useIndicadores,
  useNovedades,
  usePendientesOperacion,
  useResolverConflicto,
  useResumenOperacion,
  useAnularLectura,
  useAsignar,
  useCapturar,
  useClasificar,
  useDesasignar,
  useDesbloquear,
  useDevolverEnvio,
  useRegistrarLectura,
  useRetener,
  useMover,
  useRegistrarSalida,
} from "./consultas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const BASE = "/api/v1/operacion";

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidar = vi.spyOn(cliente, "invalidateQueries");
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { envoltura, invalidar };
}

const invalidadas = (invalidar: ReturnType<typeof preparar>["invalidar"]) => invalidar.mock.calls.map(([f]) => f?.queryKey);
const avanzar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockResolvedValue(ok({}));
  POST.mockResolvedValue(ok({}));
});

afterEach(() => {
  vi.useRealTimers();
  focusManager.setFocused(undefined);
});

describe("tablero y pendientes", () => {
  it("el contador no se pide sin el permiso", async () => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => useContadorPlazos(false), { wrapper: envoltura });
    await avanzar(120_000);
    expect(GET).not.toHaveBeenCalled();
  });

  const conRefresco: [string, () => unknown, string][] = [
    ["contador", () => useContadorPlazos(true), `${BASE}/contador`],
    ["resumen", () => useResumenOperacion(), `${BASE}/resumen`],
    ["pendientes", () => usePendientesOperacion({ posicion: 0 }), `${BASE}/pendientes`],
    ["envío", () => useEnvio("e1"), "/api/v1/envios/{envio_id}"],
    ["hoja", () => useHoja("h1"), "/api/v1/hojas-ruta/{hoja_id}"],
    ["novedades", () => useNovedades(), "/api/v1/novedades"],
  ];

  it.each(conRefresco)("%s: se vuelve a pedir cada 60 s y para con la pestaña oculta", async (_n, hook, ruta) => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => hook(), { wrapper: envoltura });
    await avanzar(0);
    expect(GET).toHaveBeenCalledTimes(1);
    expect(GET.mock.calls[0]![0]).toBe(ruta);
    await avanzar(59_000);
    expect(GET).toHaveBeenCalledTimes(1);
    await avanzar(1_000);
    expect(GET).toHaveBeenCalledTimes(2);
    focusManager.setFocused(false);
    await avanzar(180_000);
    expect(GET).toHaveBeenCalledTimes(2);
  });

  it("el resumen y los pendientes mandan sus filtros", async () => {
    const { envoltura } = preparar();
    renderHook(() => useResumenOperacion("c1"), { wrapper: envoltura });
    renderHook(() => usePendientesOperacion({ plazo: "vencidos", asignacion: "sin_asignar", posicion: 50 }), {
      wrapper: envoltura,
    });
    await waitFor(() => expect(GET).toHaveBeenCalledTimes(2));
    expect(GET).toHaveBeenCalledWith(`${BASE}/resumen`, { params: { query: { cuenta_id: "c1" } } });
    expect(GET).toHaveBeenCalledWith(`${BASE}/pendientes`, {
      params: { query: { plazo: "vencidos", asignacion: "sin_asignar", posicion: 50, limite: 50 } },
    });
  });

  it("las novedades mandan cuenta y decisión", async () => {
    const { envoltura } = preparar();
    const filtros = { cuenta_id: "c1", decision: "pendiente" as const, agotados: false };
    renderHook(() => useNovedades(filtros), { wrapper: envoltura });
    await waitFor(() => expect(GET).toHaveBeenCalledWith("/api/v1/novedades", { params: { query: filtros } }));
  });

  it("las cuentas del filtro se piden sin tipo ni estado: entran las directas y las inactivas", async () => {
    const { envoltura } = preparar();
    renderHook(() => useCuentasAdmin(undefined, undefined), { wrapper: envoltura });
    await waitFor(() =>
      expect(GET).toHaveBeenCalledWith("/api/v1/cuentas", { params: { query: { tipo: undefined, estado: undefined } } }),
    );
  });

  it("sin id no se pide el envío", async () => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => useEnvio(undefined), { wrapper: envoltura });
    await avanzar(120_000);
    expect(GET).not.toHaveBeenCalled();
  });
});

describe("indicadores", () => {
  const rango = { desde: "2026-12-01", hasta: "2026-12-07" };

  it("se piden una vez, sin refresco, y no con `activo: false`", async () => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => useIndicadores(rango, { activo: false }), { wrapper: envoltura });
    await avanzar(1_000);
    expect(GET).not.toHaveBeenCalled();
    renderHook(() => useIndicadores(rango), { wrapper: envoltura });
    await avanzar(120_000);
    expect(GET).toHaveBeenCalledTimes(1);
    expect(GET).toHaveBeenCalledWith(`${BASE}/indicadores`, { params: { query: rango } });
  });

  it("con una fecha vacía no se consulta", async () => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => useIndicadores({ desde: "", hasta: "2026-12-07" }), { wrapper: envoltura });
    await avanzar(1_000);
    expect(GET).not.toHaveBeenCalled();
  });

  it("el Excel se pide como blob", () => {
    void pedirIndicadoresXlsx({ ...rango, cuenta_id: "c1" });
    expect(GET).toHaveBeenCalledWith(`${BASE}/indicadores/excel`, {
      params: { query: { ...rango, cuenta_id: "c1" } },
      parseAs: "blob",
    });
  });
});

describe("escrituras que cambian las cifras del tablero", () => {
  const casos: [string, () => { mutateAsync: unknown }][] = [
    ["decidir una novedad", () => useDecidirNovedad()],
    ["resolver un conflicto", () => useResolverConflicto()],
    ["asignar", () => useAsignar("h1")],
    ["quitar", () => useDesasignar("h1")],
    ["mover", () => useMover("h1")],
    ["registrar la salida", () => useRegistrarSalida("h1")],
    ["devolver un envío", () => useDevolverEnvio()],
    ["clasificar", () => useClasificar()],
    ["retener", () => useRetener()],
    ["desbloquear", () => useDesbloquear()],
    ["capturar un envío", () => useCapturar()],
    ["recibir un bulto", () => useRegistrarLectura("r1")],
    ["anular una lectura", () => useAnularLectura("r1")],
  ];

  it.each(casos)("%s invalida operación", async (_n, hook) => {
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)({ clave: "k-1" }));
    expect(invalidadas(invalidar)).toContainEqual(claves.operacion.todo);
  });
});
