import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  useAbrirConteo,
  useAnularConteo,
  useCerrarConteo,
  useClasificar,
  useCorregirZona,
  useDesbloquear,
  useLeerEnConteo,
  useLeerParaClasificar,
  useMotivosBloqueo,
  useRetener,
  useSubirFotoBloqueo,
  useUrlPdfConteo,
} from "./consultas";
import { ErrorApi } from "./errores";
import { textoErrorBodega } from "./textosBodega";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const HORA = "2026-12-11T15:00:00.000Z";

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

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
});

describe("escrituras de bodega: Idempotency-Key e invalidación", () => {
  const casos = [
    [
      "clasificar",
      () => useClasificar(),
      "/api/v1/bodega/clasificaciones",
      { bulto_id: "b1", zona_id: "z1", hora_dispositivo: HORA, clave: "k-clasificar" },
      { envio_id: "e1" },
    ],
    [
      "retener",
      () => useRetener(),
      "/api/v1/bodega/bloqueos",
      { envio_id: "e1", motivo: "M1", hora_dispositivo: HORA, clave: "k-retener" },
      { envio_id: "e1", eventos: [], retenidos: 2, total_bultos: 3 },
    ],
    [
      "desbloquear",
      () => useDesbloquear(),
      "/api/v1/bodega/desbloqueos",
      { envio_id: "e1", observacion: "Revisado", hora_dispositivo: HORA, clave: "k-desbloquear" },
      { envio_id: "e1", eventos: [], liberados: 1, zona: null },
    ],
    [
      "corregir zona",
      () => useCorregirZona(),
      "/api/v1/bodega/correcciones-zona",
      { envio_id: "e1", zona_id: "z2", motivo: "Municipio mal escrito", clave: "k-corregir" },
      { evento_id: "ev1", zona: { id: "z2" } },
    ],
  ] as const;

  it.each(casos)("%s manda la clave en la cabecera, no en el cuerpo, e invalida el envío, los retenidos y la búsqueda", async (_n, hook, ruta, valores, respuesta) => {
    POST.mockResolvedValue(ok(respuesta));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)(valores));

    const [rutaLlamada, opciones] = POST.mock.calls[0];
    expect(rutaLlamada).toBe(ruta);
    expect(opciones.params.header["Idempotency-Key"]).toBe(valores.clave);
    expect(opciones.body).not.toHaveProperty("clave");
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.envio("e1"));
    expect(lista).toContainEqual(claves.retenidos);
    expect(lista).toContainEqual(["resolver"]);
  });

  it("corregir la zona refresca además los precios por resolver y los facturables (5.1)", async () => {
    POST.mockResolvedValue(ok({ evento_id: "ev1", zona: { id: "z2" } }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useCorregirZona(), { wrapper: envoltura });
    const correccion = { envio_id: "e1", zona_id: "z2", motivo: "Municipio mal escrito", hora_dispositivo: HORA };
    await act(() => result.current.mutateAsync({ ...correccion, clave: "k" }));
    const lista = invalidadas(invalidar);
    expect(lista).toContainEqual(claves.tarifasCuenta.porResolverTodo);
    expect(lista).toContainEqual(["facturables"]);
  });

  it("retener un bulto no ubicado invalida el envío que devuelve la API", async () => {
    POST.mockResolvedValue(ok({ envio_id: "e9", eventos: ["ev"], retenidos: 1, total_bultos: 2 }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useRetener(), { wrapper: envoltura });
    let alcance: unknown;
    await act(async () => {
      alcance = await result.current.mutateAsync({
        bulto_id: "b1",
        conteo_id: "c1",
        motivo: "NO_UBICADO",
        hora_dispositivo: HORA,
        clave: "k",
      });
    });
    expect(alcance).toEqual({ envio_id: "e9", eventos: ["ev"], retenidos: 1, total_bultos: 2 });
    expect(invalidadas(invalidar)).toContainEqual(claves.envio("e9"));
  });

  it("el reintento tras una falla de red usa la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(
      ok({ envio_id: "e1", eventos: [], retenidos: 1, total_bultos: 1 }),
    );
    const { envoltura } = preparar();
    const { result } = renderHook(() => useRetener(), { wrapper: envoltura });
    const retencion = { envio_id: "e1", motivo: "M1", hora_dispositivo: HORA, clave: "k-fija" };
    await act(async () => {
      await expect(result.current.mutateAsync(retencion)).rejects.toThrow("Failed to fetch");
    });
    await act(() => result.current.mutateAsync(retencion));
    expect(POST.mock.calls.map(([, o]) => o.params.header["Idempotency-Key"])).toEqual(["k-fija", "k-fija"]);
  });
});

describe("lecturas para clasificar", () => {
  it("no llevan clave ni invalidan nada", async () => {
    POST.mockResolvedValue(ok({ resultado: "IDENTIFICADO" }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useLeerParaClasificar(), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ codigo: "X1", hora_dispositivo: HORA }));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/bodega/clasificacion/lecturas");
    expect(opciones.params).toBeUndefined();
    expect(invalidar).not.toHaveBeenCalled();
  });
});

describe("useMotivosBloqueo", () => {
  it("ofrece solo los motivos que la API marca como seleccionables", async () => {
    GET.mockResolvedValue(
      ok([
        { codigo: "M1", nombre: "Motivo uno", seleccionable: true },
        { codigo: "NO_UBICADO", nombre: "No ubicado en conteo", seleccionable: false },
      ]),
    );
    const { envoltura } = preparar();
    const { result } = renderHook(() => useMotivosBloqueo(), { wrapper: envoltura });
    await waitFor(() => expect(result.current.data).toBeDefined());
    expect(result.current.data?.map((m) => m.codigo)).toEqual(["M1"]);
    expect(GET.mock.calls[0][0]).toBe("/api/v1/bodega/motivos-bloqueo");
  });
});

describe("useSubirFotoBloqueo", () => {
  it("sube la foto como multipart al envío", async () => {
    POST.mockResolvedValue(ok({ foto_id: "f".repeat(64) }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useSubirFotoBloqueo("e1"), { wrapper: envoltura });
    const foto = new Blob(["jpeg"], { type: "image/jpeg" });
    await act(() => result.current.mutateAsync(foto));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/bodega/envios/{envio_id}/fotos");
    expect(opciones.params.path.envio_id).toBe("e1");
    expect((opciones.bodySerializer() as FormData).get("archivo")).toBeInstanceOf(Blob);
  });
});

describe("escrituras del conteo", () => {
  const casos = [
    ["abrir", () => useAbrirConteo(), "/api/v1/inventario/conteos", { bodega_id: "bo1", clave: "k-abrir" }],
    ["leer", () => useLeerEnConteo("c1"), "/api/v1/inventario/conteos/{conteo_id}/lecturas", { codigo: "X", hora_dispositivo: HORA, clave: "k-leer" }],
    ["cerrar", () => useCerrarConteo("c1"), "/api/v1/inventario/conteos/{conteo_id}/cierre", { clave: "k-cerrar" }],
    ["anular", () => useAnularConteo("c1"), "/api/v1/inventario/conteos/{conteo_id}/anulacion", { motivo: "Conteo repetido", clave: "k-anular" }],
  ] as const;

  it.each(casos)("%s manda la clave e invalida los conteos (lista y ficha)", async (_n, hook, ruta, valores) => {
    POST.mockResolvedValue(ok({ id: "c1" }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)(valores));
    const [rutaLlamada, opciones] = POST.mock.calls[0];
    expect(rutaLlamada).toBe(ruta);
    expect(opciones.params.header["Idempotency-Key"]).toBe(valores.clave);
    expect(invalidadas(invalidar)).toContainEqual(claves.conteos);
    // La ficha y la lista cuelgan del prefijo `conteos`.
    expect(claves.conteo("c1").slice(0, 2)).toEqual([...claves.conteos]);
    expect(claves.conteosPagina({}).slice(0, 2)).toEqual([...claves.conteos]);
  });

  it("la URL del PDF se pide a la API en cada clic", async () => {
    GET.mockResolvedValue(ok({ url: "https://firmada", expira_en_segundos: 300 }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useUrlPdfConteo("c1"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync());
    await act(() => result.current.mutateAsync());
    expect(GET).toHaveBeenCalledTimes(2);
    expect(GET.mock.calls[0][0]).toBe("/api/v1/inventario/conteos/{conteo_id}/pdf");
  });
});

describe("textoErrorBodega", () => {
  it("traduce el código estable y, sin código conocido, usa el detail o el texto por defecto", () => {
    expect(textoErrorBodega(new ErrorApi(409, "ZONA_REQUERIDA"), "x")).toContain("elige una zona");
    expect(textoErrorBodega(new ErrorApi(422, "PAYLOAD_INVALIDO", "Falta la observación"), "x")).toBe("Falta la observación");
    expect(textoErrorBodega(new Error("red"), "No se pudo retener.")).toBe("No se pudo retener.");
  });
});
