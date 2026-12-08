import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useCrearCuenta, useResumen } from "./consultas";
import { ErrorApi, datos, errorDe, esError4xx } from "./errores";
import {
  textoEstadoContrato,
  textoEstadoCuenta,
  textoEstadoDocumento,
  textoModalidad,
  textoRol,
  textoTipoCuenta,
  textoTipoDocumento,
  textoVinculacion,
} from "./etiquetas";
import { fechaHora, pesos, textoMulta } from "./formato";
import { useCuenta } from "./useCuenta";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

function envoltura(ruta = "/") {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={[ruta]}>{children}</MemoryRouter>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
});

describe("errores", () => {
  it("esError4xx distingue 4xx de 5xx y de errores de red", () => {
    expect(esError4xx(new ErrorApi(404, "NO_ENCONTRADO"))).toBe(true);
    expect(esError4xx(new ErrorApi(400, "X"))).toBe(true);
    expect(esError4xx(new ErrorApi(500, "X"))).toBe(false);
    expect(esError4xx(new TypeError("Failed to fetch"))).toBe(false);
  });
});

describe("errorDe: campos", () => {
  const respuesta = new Response(null, { status: 422 });

  it("un 422 de Pydantic deja el mensaje por campo sin el prefijo body", () => {
    const error = {
      detail: [
        { loc: ["body", "reglas", "intentos_max"], msg: "Debe ser mayor que 0", type: "x", input: "secreto" },
        { loc: ["body", "nombre"], msg: "Campo requerido", type: "y" },
      ],
    };
    const e = errorDe(respuesta, error);
    expect(e.campos).toEqual({ "reglas.intentos_max": "Debe ser mayor que 0", nombre: "Campo requerido" });
    expect(JSON.stringify(e)).not.toContain("secreto");
  });

  it("un error de dominio con extra.campo usa su detalle como mensaje del campo", () => {
    const e = errorDe(new Response(null, { status: 422 }), {
      title: "MODALIDAD_NO_VALIDA",
      detail: "Elige una modalidad.",
      extra: { campo: "modalidad_legal" },
    });
    expect(e.campos).toEqual({ modalidad_legal: "Elige una modalidad." });
  });

  it("sin cuerpo no hay campos", () => {
    expect(errorDe(respuesta, undefined).campos).toEqual({});
    expect(errorDe(respuesta, { title: "X" }).campos).toEqual({});
  });
});

describe("etiquetas de administración", () => {
  it("devuelven el nombre y, ante un código desconocido, el código", () => {
    expect(textoTipoCuenta("ALIADO")).toBe("Aliado");
    expect(textoEstadoCuenta("INACTIVA")).toBe("Inactiva");
    expect(textoRol("administrador")).toBe("Administrador de cuenta");
    expect(textoVinculacion("NOMINA")).toBe("Nómina");
    expect(textoEstadoContrato("PROGRAMADO")).toBe("Programado");
    expect(textoModalidad("SERVICIO_PROPIO")).toBe("Servicio propio");
    expect(textoTipoDocumento("CC")).toBe("Cédula de ciudadanía");
    expect(textoEstadoDocumento("POR_VENCER")).toBe("Por vencer");
    for (const f of [textoTipoCuenta, textoEstadoCuenta, textoRol, textoVinculacion, textoEstadoContrato, textoModalidad, textoTipoDocumento, textoEstadoDocumento]) {
      expect(f("CODIGO_NUEVO")).toBe("CODIGO_NUEVO");
    }
  });

  it("los siete roles tienen texto propio", () => {
    for (const rol of ["superadministrador", "coordinador", "bodega", "repartidor", "administrador", "operador", "consulta"]) {
      expect(textoRol(rol)).not.toBe(rol);
    }
  });
});

describe("useCrearCuenta", () => {
  it("envía la Idempotency-Key recibida y reintentar usa la misma clave", async () => {
    POST.mockResolvedValue({ data: { id: "c1" }, response: new Response() });
    const { result } = renderHook(() => useCrearCuenta("clave-1"), { wrapper: envoltura() });
    const cuerpo = { tipo: "DIRECTO", nombre: "Tienda Uno" } as const;
    await act(() => result.current.mutateAsync(cuerpo));
    await act(() => result.current.mutateAsync(cuerpo));
    expect(POST).toHaveBeenCalledTimes(2);
    for (const llamada of POST.mock.calls) {
      expect(llamada[0]).toBe("/api/v1/cuentas");
      expect(llamada[1].params.header["Idempotency-Key"]).toBe("clave-1");
    }
  });
});

describe("datos", () => {
  it("devuelve los datos y, sin ellos, lanza ErrorApi con el estado y el detail de la API", () => {
    expect(datos({ data: [1], response: new Response() })).toEqual([1]);
    const error = { title: "NO_ENCONTRADO", detail: "No existe", extra: { n: 1 } };
    expect(() => datos({ error, response: new Response(null, { status: 404 }) })).toThrowError(ErrorApi);
    try {
      datos({ error, response: new Response(null, { status: 404 }) });
    } catch (e) {
      expect(e).toMatchObject({ status: 404, message: "NO_ENCONTRADO", detalle: "No existe", extra: { n: 1 } });
    }
  });
});

describe("formato", () => {
  it("fechaHora muestra la hora de Bogotá", () => {
    expect(fechaHora("2026-11-30T05:00:00Z")).toBe("2026-11-30 00:00");
  });
  it("textoMulta muestra el monto solo si la API la calculó", () => {
    expect(textoMulta("CALCULADA", "15000")).toBe("$ 15.000");
    expect(textoMulta("POR_CONFIRMAR", null)).toBe("por confirmar: gerencia");
    expect(textoMulta("POR_CONFIRMAR", null, "Por confirmar con IMILE")).toBe("Por confirmar con IMILE");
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
