import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { claves, useRevocarTelefono, useTelefonosRepartidores } from "./consultas";
import { ErrorApi } from "./errores";
import { TEXTOS_TELEFONO, textoErrorRutas } from "./textosRutas";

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

const telefono = (id: string, repartidor_id: string) => ({
  id,
  repartidor_id,
  modelo: "Moto G",
  sistema: "Android 14",
  navegador: "Chrome",
  instalada: true,
  almacenamiento_persistente: true,
  registrado_en: "2026-12-12T12:00:00Z",
  ultima_sincronizacion_en: "2026-12-16T12:42:00Z",
});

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

describe("useTelefonosRepartidores", () => {
  it("indexa el teléfono activo por repartidor_id", async () => {
    GET.mockResolvedValue(ok([telefono("d1", "r1"), telefono("d2", "r2")]));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useTelefonosRepartidores(), { wrapper: envoltura });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));

    expect(GET).toHaveBeenCalledWith("/api/v1/dispositivos/telefonos");
    const mapa = result.current.data!;
    expect(mapa).toBeInstanceOf(Map);
    expect(mapa.get("r1")?.id).toBe("d1");
    expect(mapa.get("r2")?.id).toBe("d2");
    expect(mapa.has("r3")).toBe(false);
  });
});

describe("useRevocarTelefono", () => {
  it("manda la clave del diálogo y el motivo, e invalida la lista de teléfonos", async () => {
    POST.mockResolvedValue(ok({ id: "d1", repartidor_id: "r1" }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useRevocarTelefono("k-revocar"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ repartidorId: "r1", motivo: "Cambió de teléfono" }));

    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/repartidores/{repartidor_id}/telefono/revocar");
    expect(opciones.params.path).toEqual({ repartidor_id: "r1" });
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-revocar");
    expect(opciones.body).toEqual({ motivo: "Cambió de teléfono" });
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(claves.telefonos);
  });

  it("un doble envío del mismo diálogo reusa la misma clave", async () => {
    POST.mockResolvedValue(ok({ id: "d1", repartidor_id: "r1" }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useRevocarTelefono("k-fija"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ repartidorId: "r1", motivo: "Cambió de teléfono" }));
    await act(() => result.current.mutateAsync({ repartidorId: "r1", motivo: "Cambió de teléfono" }));

    expect(POST.mock.calls.map(([, o]) => o.params.header["Idempotency-Key"])).toEqual(["k-fija", "k-fija"]);
  });

  it("un rechazo SIN_TELEFONO_ACTIVO igual refresca la lista y tiene su texto", async () => {
    POST.mockResolvedValue({
      error: { title: "SIN_TELEFONO_ACTIVO", detail: "El repartidor no tiene un teléfono activo" },
      response: new Response(null, { status: 409 }),
    });
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useRevocarTelefono("k"), { wrapper: envoltura });
    let fallo: unknown;
    await act(async () => {
      fallo = await result.current.mutateAsync({ repartidorId: "r1", motivo: "Cambió de teléfono" }).catch((e) => e);
    });

    expect(fallo).toBeInstanceOf(ErrorApi);
    expect(textoErrorRutas(fallo, "otro")).toBe(TEXTOS_TELEFONO.sinTelefonoActivo);
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(claves.telefonos);
  });
});

describe("TEXTOS_TELEFONO", () => {
  it("arma las líneas de la columna y no usa lenguaje de sanción", () => {
    expect(TEXTOS_TELEFONO.desde("12 dic")).toBe("desde 12 dic");
    expect(TEXTOS_TELEFONO.ultimaSincronizacion("7:42")).toBe("Última sincronización 7:42");
    const todos = Object.values(TEXTOS_TELEFONO)
      .map((t) => (typeof t === "function" ? t("x") : t))
      .join(" ");
    expect(todos).not.toMatch(/sanci|falta|castigo/i);
  });
});
