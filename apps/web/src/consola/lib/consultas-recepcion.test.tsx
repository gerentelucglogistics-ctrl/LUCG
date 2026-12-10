import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  useCerrarRecepcion,
  useCerrarRelacion,
  useReenviarActa,
  useRegistrarLectura,
  useRegistrarSobrante,
  useAnularLectura,
  useRelacion,
  useSubirRelacion,
} from "./consultas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("./clave", () => ({ claveImportacion: vi.fn(async () => "clave-determinista") }));

const ok = (data: unknown) => ({ data, response: new Response() });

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
});

describe("useRegistrarLectura", () => {
  it("manda la clave recibida y el reintento tras una falla de red usa la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(ok({ resultado: "RECIBIDO" }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useRegistrarLectura("r1"), { wrapper: envoltura });
    const lectura = { codigo: "LUCG-1-1", clave: "uuid-lectura-1", hora: "2026-12-09T15:00:00.000Z" };

    await act(async () => {
      await expect(result.current.mutateAsync(lectura)).rejects.toThrow("Failed to fetch");
    });
    await act(() => result.current.mutateAsync(lectura));

    expect(POST).toHaveBeenCalledTimes(2);
    for (const [ruta, opciones] of POST.mock.calls) {
      expect(ruta).toBe("/api/v1/relaciones/{relacion_id}/lecturas");
      expect(opciones.params.path.relacion_id).toBe("r1");
      expect(opciones.params.header["Idempotency-Key"]).toBe("uuid-lectura-1");
      expect(opciones.body.codigo).toBe("LUCG-1-1");
      expect(opciones.body.danado).toBeNull();
      // Regla 7 y HI-01: la hora del dispositivo es la que fijó la pantalla al leer, igual en el reintento.
      expect(opciones.body.hora_dispositivo).toBe("2026-12-09T15:00:00.000Z");
    }
  });

  it("manda el daño tal cual y no calcula nada: devuelve la respuesta de la API", async () => {
    const respuesta = { resultado: "DANO_REGISTRADO", avance: { recibidos: 3 } };
    POST.mockResolvedValue(ok(respuesta));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useRegistrarLectura("r1"), { wrapper: envoltura });
    const danado = { causa: "GOLPE", origen: "TRANSPORTE", foto_id: "f".repeat(64) };
    let devuelto: unknown;
    await act(async () => {
      devuelto = await result.current.mutateAsync({ codigo: "X", danado, clave: "k", hora: "2026-12-09T15:00:00.000Z" });
    });
    expect(POST.mock.calls[0][1].body.danado).toEqual(danado);
    expect(devuelto).toEqual(respuesta);
  });
});

describe("invalidación tras escribir en la recepción", () => {
  const casos = [
    ["lectura", () => useRegistrarLectura("r1"), { codigo: "X", clave: "k", hora: "2026-12-09T15:00:00.000Z" }],
    ["sobrante", () => useRegistrarSobrante("r1"), { codigo: "X", clave: "k" }],
    ["anulación", () => useAnularLectura("r1"), { bulto_id: "b1", motivo: "Leído por error", clave: "k" }],
    ["cierre de recepción", () => useCerrarRecepcion("r1"), { clave: "k" }],
    ["cierre de la relación", () => useCerrarRelacion("r1"), { motivo: "Faltantes reportados", clave: "k" }],
  ] as const;

  it.each(casos)("%s invalida la relación (y con ella su recepción)", async (_nombre, hook, valores) => {
    POST.mockResolvedValue(ok({}));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)(valores));
    const invalidadas = invalidar.mock.calls.map(([f]) => f?.queryKey);
    expect(invalidadas).toContainEqual(claves.relacion("r1"));
    // La clave de la recepción cuelga de la relación: invalidar el prefijo la refresca.
    expect(claves.recepcion("r1").slice(0, 2)).toEqual([...claves.relacion("r1")]);
  });
});

describe("Idempotency-Key en params.header", () => {
  it("useCerrarRelacion manda la clave y el motivo", async () => {
    POST.mockResolvedValue(ok({ id: "r1" }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useCerrarRelacion("r1"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ motivo: "Cierre", clave: "uuid-cierre" }));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/relaciones/{relacion_id}/cierre");
    expect(opciones.params.header["Idempotency-Key"]).toBe("uuid-cierre");
    expect(opciones.body).toEqual({ motivo: "Cierre" });
  });

  it("useReenviarActa manda la clave e invalida las actas", async () => {
    POST.mockResolvedValue(ok({ id: "n1", acta_id: "a1" }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useReenviarActa("a1"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ clave: "uuid-reenvio" }));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/actas/{acta_id}/reenvio");
    expect(opciones.params.path.acta_id).toBe("a1");
    expect(opciones.params.header["Idempotency-Key"]).toBe("uuid-reenvio");
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(claves.actas);
  });
});

describe("useSubirRelacion", () => {
  it("usa la clave determinista de claveImportacion y manda la fecha anunciada en el FormData", async () => {
    POST.mockResolvedValue(ok({ id: "r1", estado: "IMPORTANDO" }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useSubirRelacion(), { wrapper: envoltura });
    const archivo = new File(["guia;destinatario"], "relacion.csv", { type: "text/csv" });
    await act(() => result.current.mutateAsync({ archivo, cuentaId: "c1", fechaAnunciada: "2026-12-09" }));
    const { claveImportacion } = await import("./clave");
    expect(claveImportacion).toHaveBeenCalledWith(archivo, "c1");
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/relaciones");
    expect(opciones.params.header["Idempotency-Key"]).toBe("clave-determinista");
    const formulario = opciones.bodySerializer() as FormData;
    expect(formulario.get("archivo")).toBe(archivo);
    expect(formulario.get("cuenta_id")).toBe("c1");
    expect(formulario.get("fecha_anunciada")).toBe("2026-12-09");
  });
});

describe("useRelacion", () => {
  it("sondea cada 2 s mientras está IMPORTANDO y se detiene en ABIERTA", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      GET.mockResolvedValueOnce(ok({ id: "r1", estado: "IMPORTANDO", filas: [] })).mockResolvedValue(
        ok({ id: "r1", estado: "ABIERTA", filas: [] }),
      );
      const { envoltura } = preparar();
      const { result } = renderHook(() => useRelacion("r1"), { wrapper: envoltura });
      await waitFor(() => expect(result.current.data?.estado).toBe("IMPORTANDO"));
      expect(GET).toHaveBeenCalledTimes(1);
      expect(GET.mock.calls[0][0]).toBe("/api/v1/relaciones/{relacion_id}");

      await act(() => vi.advanceTimersByTimeAsync(2000));
      await waitFor(() => expect(result.current.data?.estado).toBe("ABIERTA"));
      expect(GET).toHaveBeenCalledTimes(2);

      await act(() => vi.advanceTimersByTimeAsync(10_000));
      expect(GET).toHaveBeenCalledTimes(2);
    } finally {
      vi.useRealTimers();
    }
  });
});
