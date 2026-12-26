import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  useCorregirPqr,
  useNotaPqr,
  usePqr,
  usePqrs,
  usePqrUrlAdjunto,
  useReabrirPqr,
  useRegistrarPqr,
  useResponderPqr,
  useResponsablePqr,
  useResponsablesPqr,
  useSiniestroPqr,
  useSubirAdjuntoPqr,
} from "./consultas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const BASE = "/api/v1/pqr";
const UNA = `${BASE}/{pqr_id}`;

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidar = vi.spyOn(cliente, "invalidateQueries");
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { cliente, envoltura, invalidar };
}

const invalidadas = (invalidar: ReturnType<typeof preparar>["invalidar"]) => invalidar.mock.calls.map(([f]) => f?.queryKey);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockResolvedValue(ok({}));
  POST.mockResolvedValue(ok({}));
});

describe("consultas de PQR", () => {
  it("la lista manda los filtros y el límite; la ficha y los responsables, su ruta", async () => {
    const { envoltura } = preparar();
    renderHook(() => usePqrs({ estado: "sin_cerrar", envio_id: "e1", posicion: 0 }), { wrapper: envoltura });
    renderHook(() => usePqr("p1"), { wrapper: envoltura });
    renderHook(() => useResponsablesPqr(), { wrapper: envoltura });
    await waitFor(() => expect(GET).toHaveBeenCalledTimes(3));
    expect(GET).toHaveBeenCalledWith(BASE, {
      params: { query: { estado: "sin_cerrar", envio_id: "e1", posicion: 0, limite: 50 } },
    });
    expect(GET).toHaveBeenCalledWith(UNA, { params: { path: { pqr_id: "p1" } } });
    expect(GET).toHaveBeenCalledWith(`${BASE}/responsables`);
  });

  it("no piden nada con `activo: false` ni sin id", async () => {
    const { envoltura } = preparar();
    const lista = renderHook(() => usePqrs({}, { activo: false }), { wrapper: envoltura });
    const ficha = renderHook(() => usePqr(undefined), { wrapper: envoltura });
    const responsables = renderHook(() => useResponsablesPqr({ activo: false }), { wrapper: envoltura });
    await new Promise((r) => setTimeout(r, 20));
    for (const { result } of [lista, ficha, responsables]) expect(result.current.fetchStatus).toBe("idle");
    expect(GET).not.toHaveBeenCalled();
  });

  it("la URL del adjunto es una mutación que no queda en caché", async () => {
    GET.mockResolvedValue(ok({ url: "https://firmada", segundos: 300 }));
    const { cliente, envoltura } = preparar();
    const { result, unmount } = renderHook(() => usePqrUrlAdjunto("p1"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync("m1"));
    expect(GET).toHaveBeenCalledWith(`${UNA}/movimientos/{movimiento_id}/adjunto`, {
      params: { path: { pqr_id: "p1", movimiento_id: "m1" } },
    });
    expect(cliente.getMutationCache().getAll()[0]!.options.gcTime).toBe(0);
    expect(cliente.getQueryCache().getAll()).toEqual([]);
    unmount();
    await waitFor(() => expect(cliente.getMutationCache().getAll()).toEqual([]));
  });
});

describe("escrituras de PQR: Idempotency-Key e invalidación", () => {
  const casos: [string, () => { mutateAsync: unknown }, string, object, Record<string, unknown>][] = [
    ["registrar", () => useRegistrarPqr(), BASE, {}, { clase: "PETICION" }],
    ["nota", () => useNotaPqr("p1"), `${UNA}/notas`, { pqr_id: "p1" }, { texto: "Se llamó" }],
    ["responder", () => useResponderPqr("p1"), `${UNA}/respuesta`, { pqr_id: "p1" }, { version: 1, texto: "Listo" }],
    ["reabrir", () => useReabrirPqr("p1"), `${UNA}/reapertura`, { pqr_id: "p1" }, { version: 2 }],
    ["responsable", () => useResponsablePqr("p1"), `${UNA}/responsable`, { pqr_id: "p1" }, { responsable_id: "u1" }],
    ["corregir", () => useCorregirPqr("p1"), `${UNA}/correccion`, { pqr_id: "p1" }, { version: 1, motivo: "La fecha estaba mal" }],
    ["siniestro", () => useSiniestroPqr("p1"), `${UNA}/siniestro`, { pqr_id: "p1" }, { version: 1, bultos: [] }],
  ];

  it.each(casos)("%s", async (nombre, hook, ruta, enRuta, valores) => {
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)({ ...valores, clave: "k-1" }));

    const [rutaLlamada, opciones] = POST.mock.calls[0]!;
    expect(rutaLlamada).toBe(ruta);
    expect(opciones.params.header).toEqual({ "Idempotency-Key": "k-1" });
    expect(opciones.params.path ?? {}).toEqual(enRuta);
    expect(opciones.body).toEqual(valores);
    const lista = invalidadas(invalidar);
    expect(lista).toEqual(expect.arrayContaining([claves.pqr.todo, claves.operacion.todo, ["envio"]]));
    // Un siniestro cambia además lo mismo que uno declarado desde el lote.
    const delLote = [claves.devoluciones, claves.novedades, claves.retenidos, ["resumen"], ["vencimientos"]];
    for (const clave of delLote) {
      if (nombre === "siniestro") expect(lista).toContainEqual(clave);
      else expect(lista).not.toContainEqual(clave);
    }
  });

  it("repetir la misma escritura usa la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("sin red"));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useNotaPqr("p1"), { wrapper: envoltura });
    const valores = { texto: "Se llamó", clave: "k-9" };
    await act(() => result.current.mutateAsync(valores).catch(() => undefined));
    await act(() => result.current.mutateAsync(valores));
    expect(POST.mock.calls.map(([, o]) => o.params.header)).toEqual([
      { "Idempotency-Key": "k-9" },
      { "Idempotency-Key": "k-9" },
    ]);
  });

  it("el adjunto viaja como FormData en el campo `archivo`", async () => {
    const { envoltura } = preparar();
    const { result } = renderHook(() => useSubirAdjuntoPqr("p1"), { wrapper: envoltura });
    const archivo = new File(["x"], "respuesta-pqr.jpg", { type: "image/jpeg" });
    await act(() => result.current.mutateAsync(archivo));
    const [ruta, opciones] = POST.mock.calls[0]!;
    expect(ruta).toBe(`${UNA}/adjuntos`);
    expect(opciones.params).toEqual({ path: { pqr_id: "p1" } });
    const formulario = opciones.bodySerializer() as FormData;
    expect(formulario).toBeInstanceOf(FormData);
    expect((formulario.get("archivo") as File).name).toBe("respuesta-pqr.jpg");
  });
});
