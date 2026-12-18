import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  useCierre,
  useConfirmarFaltante,
  useDecidirNovedad,
  useHojasSinCerrar,
  useLegalizar,
  useNovedades,
  usePruebaNovedad,
  useRegistrarRegreso,
  useRetornar,
} from "./consultas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
  },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const HORA = "2026-12-18T15:00:00.000Z";
const HOJA = "h1";

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidar = vi.spyOn(cliente, "invalidateQueries");
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { cliente, envoltura, invalidar };
}

const invalidadas = (invalidar: ReturnType<typeof preparar>["invalidar"]) =>
  invalidar.mock.calls.map(([f]) => f?.queryKey);

/** Siembra en la caché las consultas que la escritura debe dejar vencidas. */
function sembrar(cliente: QueryClient) {
  cliente.setQueryData(claves.cierreRuta(HOJA), {});
  cliente.setQueryData(claves.hojasSinCerrar, []);
  cliente.setQueryData(claves.novedadesLista({}), []);
  cliente.setQueryData(claves.pruebaNovedad("e1"), []);
}

const vencida = (cliente: QueryClient, clave: readonly unknown[]) => cliente.getQueryState(clave)?.isInvalidated;

async function escribir(hook: () => { mutateAsync: unknown }, valores: unknown) {
  const preparado = preparar();
  sembrar(preparado.cliente);
  const { result } = renderHook(() => hook(), { wrapper: preparado.envoltura });
  await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)(valores));
  return preparado;
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
});

describe("escrituras del cierre de ruta: Idempotency-Key e invalidación", () => {
  const casos = [
    [
      "retornar",
      () => useRetornar(HOJA),
      "/api/v1/hojas-ruta/{hoja_id}/retornos",
      { codigo: "LUCG-1", hora_dispositivo: HORA, clave: "k-retorno" },
    ],
    [
      "confirmar faltante",
      () => useConfirmarFaltante(HOJA),
      "/api/v1/hojas-ruta/{hoja_id}/faltantes",
      { bulto_id: "b1", observacion: "No volvió", clave: "k-faltante" },
    ],
    [
      "legalizar",
      () => useLegalizar(HOJA),
      "/api/v1/hojas-ruta/{hoja_id}/legalizaciones",
      { envios: ["e1"], clave: "k-legalizar" },
    ],
  ] as const;

  it.each(casos)("%s manda la clave e invalida la hoja, el cierre, las listas y el envío", async (_n, hook, ruta, valores) => {
    POST.mockResolvedValue(ok({}));
    const { cliente, invalidar } = await escribir(hook, valores);

    const [rutaLlamada, opciones] = POST.mock.calls[0];
    expect(rutaLlamada).toBe(ruta);
    expect(opciones.params.path).toEqual({ hoja_id: HOJA });
    expect(opciones.params.header["Idempotency-Key"]).toBe(valores.clave);
    expect(opciones.body).not.toHaveProperty("clave");
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hoja(HOJA));
    expect(lista).toContainEqual(claves.hojasListas);
    expect(lista).toContainEqual(["envio"]);
    expect(vencida(cliente, claves.cierreRuta(HOJA))).toBe(true);
    expect(vencida(cliente, claves.hojasSinCerrar)).toBe(true);
  });

  it("retornar refresca también la lista de novedades (los agotados quedan esperando al coordinador)", async () => {
    POST.mockResolvedValue(ok({}));
    const { cliente } = await escribir(() => useRetornar(HOJA), { codigo: "LUCG-1", hora_dispositivo: HORA, clave: "k" });
    expect(vencida(cliente, claves.novedadesLista({}))).toBe(true);
  });

  it("registrar el regreso manda la clave e invalida la hoja, el cierre y las listas, incluida la de sin cerrar", async () => {
    POST.mockResolvedValue(ok({ id: HOJA, estado: "CERRADA" }));
    const { cliente, invalidar } = await escribir(() => useRegistrarRegreso(HOJA), {
      km: 12_345,
      hora_dispositivo: HORA,
      clave: "k-regreso",
    });
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta/{hoja_id}/regreso");
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-regreso");
    expect(opciones.body).toEqual({ km: 12_345, hora_dispositivo: HORA });
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hoja(HOJA));
    expect(lista).toContainEqual(claves.hojasListas);
    expect(vencida(cliente, claves.cierreRuta(HOJA))).toBe(true);
    expect(vencida(cliente, claves.hojasSinCerrar)).toBe(true);
  });
});

describe("novedades", () => {
  it("decidir manda la clave e invalida las novedades y el envío", async () => {
    POST.mockResolvedValue(ok({ envio_id: "e1" }));
    const { cliente, invalidar } = await escribir(() => useDecidirNovedad(), {
      envio_id: "e1",
      decision: "INTENTO_EXTRA",
      motivo: "Cliente pidió otra visita",
      clave: "k-decision",
    });
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/novedades/decisiones");
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-decision");
    expect(opciones.body).toEqual({ envio_id: "e1", decision: "INTENTO_EXTRA", motivo: "Cliente pidió otra visita" });
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.novedades);
    expect(lista).toContainEqual(["envio"]);
    expect(vencida(cliente, claves.novedadesLista({}))).toBe(true);
    expect(vencida(cliente, claves.pruebaNovedad("e1"))).toBe(true);
  });

  it("la lista manda los filtros como parámetros de consulta (el filtro lo aplica la API)", async () => {
    GET.mockResolvedValue(ok([]));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useNovedades({ agotados: true, estado: "DEVUELTO_BODEGA" }), {
      wrapper: envoltura,
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const [ruta, opciones] = GET.mock.calls[0];
    expect(ruta).toBe("/api/v1/novedades");
    expect(opciones.params.query).toEqual({ agotados: true, estado: "DEVUELTO_BODEGA" });
  });

  it("la prueba de la novedad solo se pide habilitada", async () => {
    GET.mockResolvedValue(ok([]));
    const { envoltura } = preparar();
    const { rerender, result } = renderHook(({ habilitado }) => usePruebaNovedad("e1", habilitado), {
      wrapper: envoltura,
      initialProps: { habilitado: false },
    });
    expect(GET).not.toHaveBeenCalled();
    rerender({ habilitado: true });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const [ruta, opciones] = GET.mock.calls[0];
    expect(ruta).toBe("/api/v1/envios/{envio_id}/novedades");
    expect(opciones.params.path).toEqual({ envio_id: "e1" });
  });
});

describe("lecturas del cierre", () => {
  it("el resumen del cierre pide la hoja y no corre sin id", async () => {
    GET.mockResolvedValue(ok({ hoja_id: HOJA }));
    const { envoltura } = preparar();
    const { rerender, result } = renderHook(({ id }: { id: string | undefined }) => useCierre(id), {
      wrapper: envoltura,
      initialProps: { id: undefined as string | undefined },
    });
    expect(GET).not.toHaveBeenCalled();
    rerender({ id: HOJA });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const [ruta, opciones] = GET.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta/{hoja_id}/cierre");
    expect(opciones.params.path).toEqual({ hoja_id: HOJA });
  });

  it("las hojas sin cerrar se piden con sin_cerrar", async () => {
    GET.mockResolvedValue(ok([]));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useHojasSinCerrar(), { wrapper: envoltura });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    const [ruta, opciones] = GET.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta");
    expect(opciones.params.query).toEqual({ sin_cerrar: true });
  });
});
