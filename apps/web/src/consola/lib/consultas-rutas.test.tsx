import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  descargarRelacionVehiculos,
  useAsignar,
  useCambiarVehiculo,
  useCrearHoja,
  useCrearRepartidor,
  useCrearVehiculo,
  useDesasignar,
  useEditarRepartidor,
  useEditarVehiculo,
  useHojas,
  useLeerParaAsignar,
  useMover,
  useRegistrarSalida,
} from "./consultas";
import { ErrorApi } from "./errores";
import { textoErrorRutas, textoRuta } from "./textosRutas";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
  },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const HORA = "2026-12-11T15:00:00.000Z";
const HOJA = "h1";

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidar = vi.spyOn(cliente, "invalidateQueries");
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { envoltura, invalidar };
}

const invalidadas = (invalidar: ReturnType<typeof preparar>["invalidar"]) =>
  invalidar.mock.calls.map(([f]) => f?.queryKey);

async function escribir(hook: () => { mutateAsync: unknown }, valores: unknown) {
  const preparado = preparar();
  const { result } = renderHook(() => hook(), { wrapper: preparado.envoltura });
  await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)(valores));
  return preparado;
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
});

describe("escrituras de bultos en la hoja: Idempotency-Key e invalidación", () => {
  const casos = [
    [
      "asignar",
      () => useAsignar(HOJA),
      "/api/v1/hojas-ruta/{hoja_id}/asignaciones",
      { bulto_id: "b1", hora_dispositivo: HORA, clave: "k-asignar" },
      { resultado: "ASIGNADO", bulto_id: "b1", envio_id: "e1", hoja_ruta_id: HOJA },
    ],
    [
      "desasignar",
      () => useDesasignar(HOJA),
      "/api/v1/hojas-ruta/{hoja_id}/desasignaciones",
      { bulto_id: "b1", hora_dispositivo: HORA, clave: "k-desasignar" },
      { evento_id: "ev", bulto_id: "b1", envio_id: "e1" },
    ],
    [
      "mover",
      () => useMover(HOJA),
      "/api/v1/hojas-ruta/{hoja_id}/movimientos",
      { bulto_id: "b1", confirma: true, hora_dispositivo: HORA, clave: "k-mover" },
      { bulto_id: "b1", envio_id: "e1", hoja_origen_id: "h0", hoja_ruta_id: HOJA },
    ],
  ] as const;

  it.each(casos)("%s manda la clave en la cabecera e invalida la hoja, la lista, el envío y la búsqueda", async (_n, hook, ruta, valores, respuesta) => {
    POST.mockResolvedValue(ok(respuesta));
    const { invalidar } = await escribir(hook, valores);

    const [rutaLlamada, opciones] = POST.mock.calls[0];
    expect(rutaLlamada).toBe(ruta);
    expect(opciones.params.path).toEqual({ hoja_id: HOJA });
    expect(opciones.params.header["Idempotency-Key"]).toBe(valores.clave);
    expect(opciones.body).not.toHaveProperty("clave");
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hoja(HOJA));
    expect(lista).toContainEqual(claves.hojasListas);
    expect(lista).toContainEqual(["envio"]);
    expect(lista).toContainEqual(["resolver"]);
  });

  it("mover refresca también la hoja de origen", async () => {
    POST.mockResolvedValue(ok({ bulto_id: "b1", envio_id: "e1", hoja_origen_id: "h0", hoja_ruta_id: HOJA }));
    const { invalidar } = await escribir(() => useMover(HOJA), {
      bulto_id: "b1",
      confirma: true,
      hora_dispositivo: HORA,
      clave: "k",
    });
    expect(invalidadas(invalidar)).toContainEqual(claves.hoja("h0"));
  });

  it("una asignación rechazada igual refresca la hoja y el envío", async () => {
    POST.mockResolvedValue({
      error: { title: "HOJA_CERRADA", detail: "cerrada" },
      response: new Response(null, { status: 409 }),
    });
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useAsignar(HOJA), { wrapper: envoltura });
    await act(async () => {
      await expect(result.current.mutateAsync({ bulto_id: "b1", hora_dispositivo: HORA, clave: "k" })).rejects.toThrow(
        ErrorApi,
      );
    });
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hoja(HOJA));
    expect(lista).toContainEqual(["envio"]);
  });
});

describe("escrituras de la cabecera de la hoja", () => {
  it("cambiar el vehículo va por PATCH con clave e invalida la hoja y la lista, no los envíos", async () => {
    PATCH.mockResolvedValue(ok({ id: HOJA }));
    const { invalidar } = await escribir(() => useCambiarVehiculo(HOJA), { vehiculo_id: "v2", clave: "k-vehiculo" });
    const [ruta, opciones] = PATCH.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta/{hoja_id}/vehiculo");
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-vehiculo");
    expect(opciones.body).toEqual({ vehiculo_id: "v2" });
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hoja(HOJA));
    expect(lista).toContainEqual(claves.hojasListas);
    expect(lista).not.toContainEqual(["envio"]);
  });

  it("registrar la salida manda la clave e invalida la hoja y la lista", async () => {
    POST.mockResolvedValue(ok({ id: HOJA }));
    const { invalidar } = await escribir(() => useRegistrarSalida(HOJA), { clave: "k-salida" });
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta/{hoja_id}/salida");
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-salida");
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hoja(HOJA));
    expect(lista).toContainEqual(claves.hojasListas);
  });

  it("crear la hoja manda la clave e invalida las listas por fecha", async () => {
    POST.mockResolvedValue(ok({ id: HOJA }));
    const { invalidar } = await escribir(() => useCrearHoja(), {
      repartidor_id: "r1",
      fecha: "2026-12-12",
      clave: "k-hoja",
    });
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta");
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-hoja");
    expect(opciones.body).toEqual({ repartidor_id: "r1", fecha: "2026-12-12" });
    expect(invalidadas(invalidar)).toContainEqual(claves.hojasListas);
  });
});

describe("leer para asignar", () => {
  it("no lleva clave ni invalida nada", async () => {
    POST.mockResolvedValue(ok({ resultado: "ASIGNABLE", avisos: ["ZONA_FUERA"] }));
    const { invalidar } = await escribir(() => useLeerParaAsignar(HOJA), { codigo: "LUCG-1" });
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/hojas-ruta/{hoja_id}/lecturas");
    expect(opciones.params).toEqual({ path: { hoja_id: HOJA } });
    expect(opciones.body).toEqual({ codigo: "LUCG-1" });
    expect(invalidar).not.toHaveBeenCalled();
  });
});

describe("vehículos", () => {
  it("crear manda la clave e invalida la lista de vehículos", async () => {
    POST.mockResolvedValue(ok({ id: "v1" }));
    const { invalidar } = await escribir(() => useCrearVehiculo(), { placa: "ABC123", clave: "k-crear" });
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/vehiculos");
    expect(opciones.params.header["Idempotency-Key"]).toBe("k-crear");
    expect(opciones.body).toEqual({ placa: "ABC123" });
    expect(invalidadas(invalidar)).toContainEqual(claves.vehiculos);
    // Las hojas muestran placa, capacidad y avisos de documentos del vehículo (WR-09).
    expect(invalidadas(invalidar)).toContainEqual(claves.hojas);
  });

  it("editar va por PATCH con clave e invalida la lista de vehículos", async () => {
    PATCH.mockResolvedValue(ok({ id: "v1" }));
    const { invalidar } = await escribir(() => useEditarVehiculo("v1"), { activo: false, clave: "k-editar" });
    const [ruta, opciones] = PATCH.mock.calls[0];
    expect(ruta).toBe("/api/v1/vehiculos/{vehiculo_id}");
    expect(opciones.params).toEqual({ path: { vehiculo_id: "v1" }, header: { "Idempotency-Key": "k-editar" } });
    expect(opciones.body).toEqual({ activo: false });
    expect(invalidadas(invalidar)).toContainEqual(claves.vehiculos);
    expect(invalidadas(invalidar)).toContainEqual(claves.hojas);
  });

  it.each([
    ["crear", () => useCrearRepartidor(), POST, { nombre: "Ana" }],
    ["editar", () => useEditarRepartidor(), PATCH, { id: "r1", cambios: { municipios: ["05837"] } }],
  ] as const)("%s un repartidor refresca hojas y vehículos además de la liquidación (WR-09)", async (_n, hook, metodo, valores) => {
    metodo.mockResolvedValue(ok({ id: "r1" }));
    const { invalidar } = await escribir(hook, valores);
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.hojas);
    expect(lista).toContainEqual(claves.vehiculos);
    expect(lista).toContainEqual(claves.repartidores);
  });

  it("la relación se pide como blob con los filtros", async () => {
    GET.mockResolvedValue({ data: new Blob(["x"]), response: new Response() });
    const crearUrl = vi.fn(() => "blob:x");
    vi.stubGlobal("URL", { ...URL, createObjectURL: crearUrl, revokeObjectURL: vi.fn() });
    await descargarRelacionVehiculos({ documentos: "por_vencer" });
    vi.unstubAllGlobals();
    expect(GET).toHaveBeenCalledWith("/api/v1/vehiculos/relacion.xlsx", {
      params: { query: { documentos: "por_vencer" } },
      parseAs: "blob",
    });
    expect(crearUrl).toHaveBeenCalled();
  });
});

describe("hojas del día", () => {
  it("la fecha va en la clave de caché y en la consulta", async () => {
    GET.mockResolvedValue(ok([]));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useHojas("2026-12-12"), { wrapper: envoltura });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(GET).toHaveBeenCalledWith("/api/v1/hojas-ruta", { params: { query: { fecha: "2026-12-12" } } });
    expect(claves.hojasFecha("2026-12-12")).toEqual([...claves.hojasListas, "2026-12-12"]);
  });

  it("al cambiar de fecha conserva la lista anterior mientras llega la nueva", async () => {
    GET.mockResolvedValueOnce(ok([{ id: "h1" }]));
    const { envoltura } = preparar();
    const { result, rerender } = renderHook(({ fecha }) => useHojas(fecha), {
      wrapper: envoltura,
      initialProps: { fecha: "2026-12-12" },
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    GET.mockReturnValueOnce(new Promise(() => {}));
    rerender({ fecha: "2026-12-13" });
    expect(result.current.data).toEqual([{ id: "h1" }]);
    expect(result.current.isPlaceholderData).toBe(true);
  });
});

describe("textos de rutas y vehículos", () => {
  const CODIGOS = [
    "SOAT_VENCIDO",
    "SOAT_SIN_FECHA",
    "RTM_VENCIDO",
    "RTM_SIN_FECHA",
    "SOAT_POR_VENCER",
    "RTM_POR_VENCER",
    "LICENCIA_POR_VENCER",
    "VEHICULO_INACTIVO",
    "CONDUCTOR_NO_AUTORIZADO",
    "LICENCIA_AUSENTE",
    "LICENCIA_VENCIDA",
    "LICENCIA_CATEGORIA",
    "ZONA_FUERA",
    "SIN_ZONA",
    "VENCIDO",
    "VENCE_HOY",
    "CAPACIDAD_SUPERADA",
    "OTRA_HOJA",
    "ASIGNABLE",
    "EN_ESTA_HOJA",
    "EN_OTRA_HOJA",
    "RETENIDO",
    "NO_ASIGNABLE",
    "AMBIGUO",
    "LEER_CODIGO_BULTO",
    "NO_ENCONTRADO",
    "AGOTADO",
    "HOJA_YA_EXISTE",
    "FECHA_INVALIDA",
    "REPARTIDOR_SIN_USUARIO",
    "SIN_VEHICULO_POR_DEFECTO",
    "VEHICULO_NO_APTO",
    "HOJA_NO_ABIERTA",
    "SALIDA_YA_REGISTRADA",
    "SALIDA_SIN_BULTOS",
    "YA_ASIGNADO",
    "HOJA_INVALIDA",
    "HOJA_CERRADA",
    "ZONA_REQUERIDA",
    "TRANSICION_INVALIDA",
    "PLACA_DUPLICADA",
    "POR_DEFECTO_DUPLICADO",
  ];
  const GENERICO = textoRuta("CODIGO_QUE_NO_EXISTE");

  it.each(CODIGOS)("%s tiene un texto propio con términos del glosario", (codigo) => {
    const texto = textoRuta(codigo);
    expect(texto).not.toBe(GENERICO);
    expect(texto).not.toBe(codigo);
    expect(texto).not.toMatch(/paquete|idempotente|sincroniz/i);
  });

  it("los motivos legales dicen «Requisito legal» y los avisos por vencer no", () => {
    for (const codigo of ["SOAT_VENCIDO", "SOAT_SIN_FECHA", "RTM_VENCIDO", "RTM_SIN_FECHA", "LICENCIA_VENCIDA"]) {
      expect(textoRuta(codigo)).toContain("Requisito legal");
    }
    expect(textoRuta("SOAT_POR_VENCER")).not.toContain("Requisito legal");
  });

  it("un código desconocido da un texto genérico", () => {
    expect(GENERICO).toBeTruthy();
  });

  it("textoErrorRutas traduce el código y agrega los motivos de VEHICULO_NO_APTO", () => {
    expect(textoErrorRutas(new ErrorApi(409, "ZONA_REQUERIDA"), "x")).toBe(
      "El envío no tiene zona: corrija la zona antes de desasignarlo.",
    );
    const noApto = new ErrorApi(409, "VEHICULO_NO_APTO", "detalle", { motivos: ["SOAT_VENCIDO", "LICENCIA_CATEGORIA"] });
    const texto = textoErrorRutas(noApto, "x");
    expect(texto).toContain("SOAT vencido · Requisito legal");
    expect(texto).toContain("La categoría de la licencia no corresponde al vehículo");
    expect(textoErrorRutas(new Error("red"), "No se pudo guardar")).toBeTruthy();
  });

  it("EN_PODER_REPARTIDOR (409 al asignar o mover, CR-02) pide el retorno, no el `detail` de la API", () => {
    expect(textoErrorRutas(new ErrorApi(409, "EN_PODER_REPARTIDOR", "detail en inglés"), "x")).toBe(
      "El bulto sigue en poder del repartidor: primero escanea su retorno a bodega.",
    );
  });
});
