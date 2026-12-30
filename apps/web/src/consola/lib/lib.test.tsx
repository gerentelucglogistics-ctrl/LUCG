import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter, useLocation, useNavigationType } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { esCuentaSinConector, usaConectorImile } from "./conector";
import { claves, useCrearCuenta, useCuentas, useResumen } from "./consultas";
import { ErrorApi, datos, errorDe, esError4xx } from "./errores";
import {
  textoEstadoContrato,
  textoEstadoCuenta,
  textoEstadoDocumento,
  textoModalidad,
  textoRol,
  textoTipoCuenta,
  textoTipoDocumento,
} from "./etiquetas";
import { conMiles, fechaHora, kilos, leerPesos, pesos, textoMulta } from "./formato";
import { useCuenta } from "./useCuenta";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const clienteDePrueba = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });

function envoltura(ruta = "/", cliente = clienteDePrueba()) {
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
    expect(textoEstadoContrato("PROGRAMADO")).toBe("Programado");
    expect(textoModalidad("SERVICIO_PROPIO")).toBe("Servicio propio");
    expect(textoTipoDocumento("CC")).toBe("Cédula de ciudadanía");
    expect(textoEstadoDocumento("POR_VENCER")).toBe("Por vencer");
    for (const f of [textoTipoCuenta, textoEstadoCuenta, textoRol, textoEstadoContrato, textoModalidad, textoTipoDocumento, textoEstadoDocumento]) {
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
  it.each([
    [4.5, "4,5 kg"],
    [5, "5 kg"],
    ["7.200", "7,2 kg"],
    ["0.125", "0,125 kg"],
  ])("kilos(%s) → %s: coma decimal y sin ceros al final", (valor, texto) => {
    expect(kilos(valor)).toBe(texto);
  });
});

const cuentaDe = (id: string, contrato = true) => ({ id, nombre: id, tipo: "ALIADO", contrato_vigente: contrato });
const SIN_Y_CON = [cuentaDe("sin", false), cuentaDe("con")];

function montarCuenta(ruta: string, cliente = clienteDePrueba()) {
  return renderHook(() => ({ c: useCuenta(), loc: useLocation(), tipo: useNavigationType() }), {
    wrapper: envoltura(ruta, cliente),
  });
}

/** Caché con una lista previa: al montar se sirve y se refresca por detrás. */
function clienteConLista(lista: unknown[]) {
  const cliente = clienteDePrueba();
  cliente.setQueryData(claves.cuentas, lista);
  return cliente;
}

describe("pesos escritos a mano (D-17)", () => {
  it.each([
    ["30.000", 30000],
    ["30000", 30000],
    [" 3000 ", 3000],
    ["1.234.567", 1234567],
    ["0", 0],
  ])("leerPesos(%s) → %s", (texto, valor) => {
    expect(leerPesos(texto)).toBe(valor);
  });

  it.each(["3.00", "30.00", "30,5", "30.000,5", "1.0000", "-1", "+1", "1e3", "abc", "$ 3000", "30 000", "", "  "])(
    "leerPesos(%j) → null: decimales, letras, signos y vacío no entran",
    (texto) => {
      expect(leerPesos(texto)).toBeNull();
    },
  );

  it("conMiles deja el campo como se muestra, y leerPesos lo vuelve a leer", () => {
    expect(conMiles(30000)).toBe("30.000");
    expect(conMiles(500)).toBe("500");
    expect(leerPesos(conMiles(1234567))).toBe(1234567);
  });
});

describe("useCuentas", () => {
  it("pide las cuentas aliadas activas e invalidar el prefijo de cuentas las vuelve a pedir", async () => {
    GET.mockResolvedValue({ data: [cuentaDe("a")] });
    const cliente = clienteDePrueba();
    const { result } = renderHook(() => useCuentas(), { wrapper: envoltura("/", cliente) });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(GET).toHaveBeenCalledWith("/api/v1/cuentas", { params: { query: { tipo: "ALIADO", estado: "ACTIVA" } } });
    await act(() => cliente.invalidateQueries({ queryKey: claves.cuentasTodas }));
    expect(GET).toHaveBeenCalledTimes(2);
  });
});

describe("useCuenta", () => {
  it("con la lista cargando no da cuenta ni toca la URL", () => {
    GET.mockReturnValue(new Promise(() => {}));
    const { result } = montarCuenta("/?cuenta=zzz&posicion=50");
    expect(result.current.c.cuentaId).toBeUndefined();
    expect(result.current.loc.search).toBe("?cuenta=zzz&posicion=50");
  });

  it("un id de la URL presente en la lista queda elegido sin tocar la URL", async () => {
    GET.mockResolvedValue({ data: SIN_Y_CON });
    const { result } = montarCuenta("/?cuenta=sin&posicion=50");
    await waitFor(() => expect(result.current.c.cuenta?.id).toBe("sin"));
    expect(result.current.c.cuentaId).toBe("sin");
    expect(result.current.loc.search).toBe("?cuenta=sin&posicion=50");
  });

  it("sin ?cuenta= toma la primera con contrato vigente, la escribe con replace y conserva la página", async () => {
    GET.mockResolvedValue({ data: SIN_Y_CON });
    const { result } = montarCuenta("/?posicion=50");
    await waitFor(() => expect(result.current.loc.search).toBe("?posicion=50&cuenta=con"));
    expect(result.current.c.cuentaId).toBe("con");
    expect(result.current.tipo).toBe("REPLACE");
  });

  it("un id que no está en la lista vuelve a la cuenta por defecto y quita la página", async () => {
    GET.mockResolvedValue({ data: SIN_Y_CON });
    const { result } = montarCuenta("/?cuenta=zzz&posicion=50&rango=3-5");
    await waitFor(() => expect(result.current.loc.search).toBe("?cuenta=con&rango=3-5"));
    expect(result.current.c.cuentaId).toBe("con");
    expect(result.current.tipo).toBe("REPLACE");
  });

  it("un id ausente espera al refresco en curso y queda elegido si lo trae", async () => {
    let responder: (v: unknown) => void = () => {};
    GET.mockReturnValue(new Promise((ok) => (responder = ok)));
    const { result } = montarCuenta("/?cuenta=nueva", clienteConLista(SIN_Y_CON));
    expect(result.current.c.cuentas.isFetching).toBe(true);
    expect(result.current.c.cuentaId).toBeUndefined();
    expect(result.current.loc.search).toBe("?cuenta=nueva");
    await act(async () => responder({ data: [...SIN_Y_CON, cuentaDe("nueva")] }));
    await waitFor(() => expect(result.current.c.cuentaId).toBe("nueva"));
    expect(result.current.loc.search).toBe("?cuenta=nueva");
  });

  it("con error y sin datos (bodega, 403) deja el valor de la URL", async () => {
    GET.mockResolvedValue({ data: undefined, error: { title: "NO_AUTORIZADO" }, response: { status: 403 } });
    const { result } = montarCuenta("/?cuenta=zzz&posicion=50");
    await waitFor(() => expect(result.current.c.cuentas.isError).toBe(true));
    expect(result.current.c.cuentaId).toBe("zzz");
    expect(result.current.loc.search).toBe("?cuenta=zzz&posicion=50");
  });

  it("si falla un refresco sigue validando contra los datos previos", async () => {
    GET.mockResolvedValue({ data: undefined, error: { title: "ERROR_API" }, response: { status: 500 } });
    const { result } = montarCuenta("/?cuenta=zzz", clienteConLista(SIN_Y_CON));
    await waitFor(() => expect(result.current.c.cuentas.isError).toBe(true));
    await waitFor(() => expect(result.current.loc.search).toBe("?cuenta=con"));
    expect(result.current.c.cuentaId).toBe("con");
  });

  it("con la lista vacía no da cuenta ni toca la URL", async () => {
    GET.mockResolvedValue({ data: [] });
    const { result } = montarCuenta("/?cuenta=zzz");
    await waitFor(() => expect(result.current.c.cuentas.isSuccess).toBe(true));
    expect(result.current.c.cuentaId).toBeUndefined();
    expect(result.current.loc.search).toBe("?cuenta=zzz");
  });
});

describe("usaConectorImile", () => {
  it.each([
    ["sin cuenta", undefined, false],
    ["con usa_conector false", { usa_conector: false }, false],
    ["con usa_conector true", { usa_conector: true }, true],
    ["sin el campo", {} as { usa_conector: boolean }, false],
  ])("%s → %s", (_caso, cuenta, esperado) => {
    expect(usaConectorImile(cuenta)).toBe(esperado);
  });
});

describe("esCuentaSinConector", () => {
  it("solo reconoce el ErrorApi CUENTA_SIN_CONECTOR", () => {
    expect(esCuentaSinConector(new ErrorApi(409, "CUENTA_SIN_CONECTOR"))).toBe(true);
    expect(esCuentaSinConector(new ErrorApi(409, "CUENTA_CON_CONECTOR"))).toBe(false);
    expect(esCuentaSinConector(new Error("CUENTA_SIN_CONECTOR"))).toBe(false);
    expect(esCuentaSinConector(null)).toBe(false);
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
