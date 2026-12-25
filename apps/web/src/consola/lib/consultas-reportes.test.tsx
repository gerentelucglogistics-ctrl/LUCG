import { focusManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  LIMITE_PAGINA,
  pedirFacturablesXlsx,
  useConfirmarFacturables,
  useCuentasFacturables,
  useCuentasFiltro,
  useFacturables,
  useMesesFacturables,
  usePorRevisar,
  useReenviarReporte,
  useReporteDiario,
  useReportesDiarios,
  useUrlReporteDiario,
} from "./consultas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const BASE = "/api/v1/reportes/diarios";
const FACTURABLES = "/api/v1/facturables";
const LISTA = `${FACTURABLES}/{cuenta_id}/{periodo}`;

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidar = vi.spyOn(cliente, "invalidateQueries");
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { cliente, envoltura, invalidar };
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockResolvedValue(ok({}));
});

describe("lecturas del reporte diario", () => {
  it("la lista manda los filtros y el tamaño de página", async () => {
    const { envoltura } = preparar();
    renderHook(() => useReportesDiarios({ cuenta_id: "c1", estado: "FALLIDO", reconteo: "COINCIDE", posicion: 50 }), {
      wrapper: envoltura,
    });
    await waitFor(() => expect(GET).toHaveBeenCalled());
    expect(GET).toHaveBeenCalledWith(BASE, {
      params: {
        query: { cuenta_id: "c1", estado: "FALLIDO", reconteo: "COINCIDE", posicion: 50, limite: LIMITE_PAGINA },
      },
    });
  });

  it("las cuentas del filtro salen de la ruta del reporte", async () => {
    const { envoltura } = preparar();
    renderHook(() => useCuentasFiltro("reportes"), { wrapper: envoltura });
    await waitFor(() => expect(GET).toHaveBeenCalled());
    expect(GET.mock.calls[0]![0]).toBe(`${BASE}/cuentas`);
  });

  it("sin id no pide el detalle", () => {
    const { envoltura } = preparar();
    renderHook(() => useReporteDiario(undefined), { wrapper: envoltura });
    expect(GET).not.toHaveBeenCalled();
  });

  it("la URL del Excel se pide al hacer clic y no queda en la caché", async () => {
    GET.mockResolvedValue(ok({ url: "https://firmada", expira_en_segundos: 300 }));
    const { envoltura, cliente } = preparar();
    const { result, unmount } = renderHook(() => useUrlReporteDiario("r1"), { wrapper: envoltura });
    expect(GET).not.toHaveBeenCalled();
    await act(() => result.current.mutateAsync());
    expect(GET).toHaveBeenCalledWith(`${BASE}/{reporte_id}/excel`, { params: { path: { reporte_id: "r1" } } });
    expect(cliente.getMutationCache().getAll()[0]!.options.gcTime).toBe(0);
    unmount();
    await waitFor(() => expect(cliente.getMutationCache().getAll()).toHaveLength(0));
  });
});

describe("sondeo del detalle mientras hay un correo pendiente", () => {
  const detalle = (...estados: string[]) => ok({ correos: estados.map((estado) => ({ estado })) });

  afterEach(() => vi.useRealTimers());

  async function montar() {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => useReporteDiario("r1"), { wrapper: envoltura });
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(GET).toHaveBeenCalledTimes(1);
  }
  const avanzar = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

  it("consulta cada 5 s con un reenvío pendiente y para cuando sale", async () => {
    GET.mockResolvedValue(detalle("PENDIENTE", "ENVIADA"));
    await montar();
    await avanzar(5000);
    expect(GET).toHaveBeenCalledTimes(2);
    GET.mockResolvedValue(detalle("ENVIADA", "ENVIADA"));
    await avanzar(5000);
    expect(GET).toHaveBeenCalledTimes(3);
    await avanzar(30_000);
    expect(GET).toHaveBeenCalledTimes(3);
  });

  it("deja de consultar a los dos minutos", async () => {
    GET.mockResolvedValue(detalle("PENDIENTE"));
    await montar();
    await avanzar(125_000);
    const hechas = GET.mock.calls.length;
    expect(hechas).toBeGreaterThan(20);
    await avanzar(30_000);
    expect(GET).toHaveBeenCalledTimes(hechas);
  });

  it("sin pendientes no consulta otra vez", async () => {
    GET.mockResolvedValue(detalle("FALLIDA"));
    await montar();
    await avanzar(30_000);
    expect(GET).toHaveBeenCalledTimes(1);
  });
});

describe("escrituras: Idempotency-Key e invalidación", () => {
  it("reenviar manda la clave, la conserva al reintentar y refresca lista y detalle", async () => {
    POST.mockResolvedValueOnce({ error: { title: "X" }, response: new Response(null, { status: 503 }) });
    POST.mockResolvedValue(ok({ id: "n1", reporte_id: "r1" }));
    const { envoltura, cliente, invalidar } = preparar();
    cliente.setQueryData(["reportes-diarios", "lista", {}], {});
    cliente.setQueryData(["reportes-diarios", "ficha", "r1"], {});
    const { result } = renderHook(() => useReenviarReporte("r1"), { wrapper: envoltura });

    await act(() => expect(result.current.mutateAsync({ clave: "k-1" })).rejects.toThrow());
    await act(() => result.current.mutateAsync({ clave: "k-1" }));

    for (const [ruta, opciones] of POST.mock.calls) {
      expect(ruta).toBe(`${BASE}/{reporte_id}/notificacion`);
      expect(opciones).toEqual({ params: { path: { reporte_id: "r1" }, header: { "Idempotency-Key": "k-1" } } });
    }
    expect(invalidar).toHaveBeenCalledWith({ queryKey: claves.reportesDiarios });
    expect(cliente.getQueryState(["reportes-diarios", "lista", {}])!.isInvalidated).toBe(true);
    expect(cliente.getQueryState(["reportes-diarios", "ficha", "r1"])!.isInvalidated).toBe(true);
  });

  it("confirmar manda clave y huella y refresca solo lo de esa cuenta", async () => {
    POST.mockResolvedValue(ok({}));
    const { envoltura, cliente } = preparar();
    const deLaCuenta = [
      claves.mesesFacturables("c1"),
      claves.listaFacturables("c1", "2026-11"),
      claves.listaFacturables("c1", "2026-12"),
      claves.porRevisar("c1", "2026-12", 0),
    ];
    const ajenas = [claves.mesesFacturables("c2"), claves.listaFacturables("c2", "2026-11"), claves.cuentasFacturables];
    for (const clave of [...deLaCuenta, ...ajenas]) cliente.setQueryData(clave, {});
    const { result } = renderHook(() => useConfirmarFacturables("c1", "2026-11"), { wrapper: envoltura });

    await act(() => result.current.mutateAsync({ huella: "h".repeat(64), clave: "k-2" }));

    expect(POST).toHaveBeenCalledWith(`${LISTA}/confirmacion`, {
      params: { path: { cuenta_id: "c1", periodo: "2026-11" }, header: { "Idempotency-Key": "k-2" } },
      body: { huella: "h".repeat(64) },
    });
    for (const clave of deLaCuenta) expect(cliente.getQueryState(clave)!.isInvalidated).toBe(true);
    for (const clave of ajenas) expect(cliente.getQueryState(clave)!.isInvalidated).toBe(false);
  });
});

describe("lecturas de facturables", () => {
  it("sin cuenta elegida no hay petición", () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useMesesFacturables(undefined);
        useFacturables(undefined, "2026-11");
        usePorRevisar(undefined, "2026-11", 0);
      },
      { wrapper: envoltura },
    );
    expect(GET).not.toHaveBeenCalled();
  });

  it("sin mes solo se piden los meses", async () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useMesesFacturables("c1");
        useFacturables("c1", undefined);
        usePorRevisar("c1", undefined, 0);
      },
      { wrapper: envoltura },
    );
    await waitFor(() => expect(GET).toHaveBeenCalled());
    expect(GET.mock.calls.map(([ruta]) => ruta)).toEqual([`${FACTURABLES}/{cuenta_id}/meses`]);
  });

  it("cada una va a su ruta", async () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useCuentasFacturables();
        useFacturables("c1", "2026-11");
        usePorRevisar("c1", "2026-11", 50);
      },
      { wrapper: envoltura },
    );
    await waitFor(() => expect(GET).toHaveBeenCalledTimes(3));
    const path = { cuenta_id: "c1", periodo: "2026-11" };
    expect(GET).toHaveBeenCalledWith(`${FACTURABLES}/cuentas`);
    expect(GET).toHaveBeenCalledWith(LISTA, { params: { path } });
    expect(GET).toHaveBeenCalledWith(`${LISTA}/por-revisar`, {
      params: { path, query: { posicion: 50, limite: LIMITE_PAGINA } },
    });
  });

  it("no se recargan solos al volver a la ventana", async () => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(
      () => {
        useMesesFacturables("c1");
        useFacturables("c1", "2026-11");
        usePorRevisar("c1", "2026-11", 0);
      },
      { wrapper: envoltura },
    );
    await act(() => vi.advanceTimersByTimeAsync(10));
    expect(GET).toHaveBeenCalledTimes(3);
    // Pasado el tiempo de frescura, una consulta normal sí se repetiría al volver.
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    await act(async () => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(GET).toHaveBeenCalledTimes(3);
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  });

  it("las cuentas no se vuelven a pedir al volver a la ventana (WR-04)", async () => {
    vi.useFakeTimers();
    const { envoltura } = preparar();
    renderHook(() => useCuentasFacturables(), { wrapper: envoltura });
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    await act(async () => {
      focusManager.setFocused(false);
      focusManager.setFocused(true);
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(GET).toHaveBeenCalledTimes(1);
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  });

  it("el Excel se pide como binario", async () => {
    await pedirFacturablesXlsx("c1", "2026-11");
    expect(GET).toHaveBeenCalledWith(`${LISTA}/excel`, {
      params: { path: { cuenta_id: "c1", periodo: "2026-11" } },
      parseAs: "blob",
    });
  });
});
