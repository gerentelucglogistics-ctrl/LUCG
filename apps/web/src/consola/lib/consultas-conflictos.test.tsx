import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { claves, useConflicto, useConflictos, useResolverConflicto, useResumenConflictos } from "./consultas";
import { ErrorApi } from "./errores";
import {
  TEXTOS_CONFLICTOS,
  textoAvisoBulto,
  textoErrorConflictos,
  textoMotivoConflicto,
  textoTipoConflicto,
} from "./textosConflictos";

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
});

describe("consultas de la bandeja de conflictos", () => {
  it("useConflictos pide la lista con los filtros como query", async () => {
    GET.mockResolvedValue(ok([]));
    const { envoltura } = preparar();
    const filtros = { estado: "ABIERTO" as const, hoja_ruta_id: "h1" };
    const { result } = renderHook(() => useConflictos(filtros), { wrapper: envoltura });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(GET).toHaveBeenCalledWith("/api/v1/conflictos", { params: { query: filtros } });
  });

  it("useResumenConflictos no pide nada sin permiso (Pitfall 11)", async () => {
    GET.mockResolvedValue(ok({ abiertos: 2 }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useResumenConflictos({}, false), { wrapper: envoltura });
    await new Promise((r) => setTimeout(r, 20));
    expect(result.current.fetchStatus).toBe("idle");
    expect(GET).not.toHaveBeenCalled();
  });

  it("useResumenConflictos con permiso pide el resumen y guarda 60 s", async () => {
    GET.mockResolvedValue(ok({ abiertos: 2 }));
    const { cliente, envoltura } = preparar();
    const { result } = renderHook(() => useResumenConflictos({ hoja_ruta_id: "h1" }, true), { wrapper: envoltura });
    await waitFor(() => expect(result.current.data).toEqual({ abiertos: 2 }));
    expect(GET).toHaveBeenCalledWith("/api/v1/conflictos/resumen", { params: { query: { hoja_ruta_id: "h1" } } });
    const consulta = cliente.getQueryCache().find({ queryKey: claves.conflictosResumen({ hoja_ruta_id: "h1" }) });
    expect((consulta?.options as { staleTime?: number }).staleTime).toBe(60_000);
  });

  it("useConflicto pide el detalle con staleTime 0 (URL firmadas)", async () => {
    GET.mockResolvedValue(ok({ id: "c1" }));
    const { cliente, envoltura } = preparar();
    const { result } = renderHook(() => useConflicto("c1"), { wrapper: envoltura });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(GET).toHaveBeenCalledWith("/api/v1/conflictos/{conflicto_id}", {
      params: { path: { conflicto_id: "c1" } },
    });
    const consulta = cliente.getQueryCache().find({ queryKey: claves.conflicto("c1") });
    expect((consulta?.options as { staleTime?: number }).staleTime).toBe(0);
  });

  it("useConflicto sin id no pide nada", async () => {
    const { envoltura } = preparar();
    renderHook(() => useConflicto(undefined), { wrapper: envoltura });
    await new Promise((r) => setTimeout(r, 20));
    expect(GET).not.toHaveBeenCalled();
  });

  it("useResolverConflicto manda la Idempotency-Key e invalida conflictos, envío y hojas", async () => {
    POST.mockResolvedValue(ok({ conflicto_id: "c1", estado: "APLICADO", accion: "APLICAR", bultos: [], avisos: [] }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useResolverConflicto(), { wrapper: envoltura });
    await act(() =>
      result.current.mutateAsync({ conflicto_id: "c1", accion: "APLICAR", motivo: "Entregó sin señal", clave: "k-1" }),
    );
    expect(POST).toHaveBeenCalledWith("/api/v1/conflictos/{conflicto_id}/resolucion", {
      params: { path: { conflicto_id: "c1" }, header: { "Idempotency-Key": "k-1" } },
      body: { accion: "APLICAR", motivo: "Entregó sin señal" },
    });
    const llaves = invalidar.mock.calls.map(([f]) => f?.queryKey);
    expect(llaves).toEqual(expect.arrayContaining([claves.conflictos, ["envio"], claves.hojas]));
  });

  it("useResolverConflicto también invalida si la API rechaza", async () => {
    POST.mockResolvedValue({
      error: { title: "CONFLICTO_RESUELTO" },
      response: new Response(null, { status: 409 }),
    });
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useResolverConflicto(), { wrapper: envoltura });
    await act(async () => {
      await expect(
        result.current.mutateAsync({ conflicto_id: "c1", accion: "DESCARTAR", motivo: "x", clave: "k-2" }),
      ).rejects.toBeInstanceOf(ErrorApi);
    });
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(claves.conflictos);
  });
});

describe("textos de la bandeja", () => {
  it("motivo conocido en palabras simples y desconocido con texto por defecto", () => {
    expect(textoMotivoConflicto("HOJA_CERRADA")).toMatch(/hoja/i);
    expect(textoMotivoConflicto("HOJA_CERRADA")).not.toContain("_");
    expect(textoMotivoConflicto("CODIGO_NUEVO")).toBe(TEXTOS_CONFLICTOS.motivoDesconocido);
  });

  it("cada código NEGOCIO de ADR-034 §1 tiene su texto propio", () => {
    const negocio = [
      "SIN_HOJA", "NO_EN_TU_HOJA", "LO_TIENE_OTRO", "TELEFONO_DESACTIVADO", "HOJA_INVALIDA",
      "HOJA_DE_OTRO_REPARTIDOR", "HOJA_CERRADA", "HOJA_SIN_SALIDA", "NO_LO_TIENES", "CUSTODIO_INVALIDO",
      "TRANSICION_INVALIDA", "YA_ENTREGADO", "YA_EN_BODEGA", "RECEPTOR_NO_PERMITIDO", "FIRMA_DELEGADA_NO_PERMITIDA",
      "EVIDENCIA_REQUERIDA", "RECAUDO_REQUERIDO", "RECAUDO_DISTINTO", "RECAUDO_YA_COBRADO", "RECAUDO_NO_PERMITIDO",
      "CAUSA_INVALIDA", "NOTA_REQUERIDA", "FECHA_ACORDADA_INVALIDA", "FECHA_FUERA_DE_VENTANA",
      "REGLAS_CONTRATO_INVALIDAS",
    ];
    for (const codigo of negocio) expect(textoMotivoConflicto(codigo)).not.toBe(TEXTOS_CONFLICTOS.motivoDesconocido);
  });

  it("un cambio de estado habla del envío, no de «paquete» (glosario)", () => {
    expect(textoMotivoConflicto("TRANSICION_INVALIDA")).toBe("El envío cambió de estado antes de subir esto.");
  });

  it("tipo conocido y desconocido", () => {
    expect(textoTipoConflicto("ENTREGA")).toBe("Entrega");
    expect(textoTipoConflicto("OTRO")).toBe("OTRO");
  });

  it("conflictosAbiertos en singular y plural", () => {
    expect(TEXTOS_CONFLICTOS.conflictosAbiertos(1)).toBe("1 conflicto");
    expect(TEXTOS_CONFLICTOS.conflictosAbiertos(3)).toBe("3 conflictos");
  });

  it("fotosFaltantes en singular y plural", () => {
    expect(TEXTOS_CONFLICTOS.fotosFaltantes(1)).toBe("Falta 1 foto por subir");
    expect(TEXTOS_CONFLICTOS.fotosFaltantes(2)).toBe("Faltan 2 fotos por subir");
  });

  it("aviso de bulto con su código", () => {
    expect(textoAvisoBulto("YA_ENTREGADO", "LUCG-1")).toContain("LUCG-1");
  });

  it("avisos informativos de WR-05: sin relación con el bulto y teléfono revocado", () => {
    expect(textoAvisoBulto("SIN_RELACION", "LUCG-1")).toBe("Este repartidor no tenía el bulto LUCG-1 asignado.");
    expect(textoAvisoBulto("TELEFONO_REVOCADO", "LUCG-1")).toBe("El teléfono estaba desactivado cuando se reportó.");
    expect(textoAvisoBulto("OTRO", "LUCG-1")).toBe("El bulto LUCG-1 cambió de estado.");
  });

  it("errores de la resolución por código y por defecto", () => {
    const resuelto = new ErrorApi(409, "CONFLICTO_RESUELTO");
    expect(textoErrorConflictos(resuelto)).toMatch(/ya/i);
    expect(textoErrorConflictos(new Error("x"))).toBe(TEXTOS_CONFLICTOS.falloGenerico);
  });
});
