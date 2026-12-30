import { QueryClient, QueryClientProvider, type QueryKey } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  claves,
  LIMITE_PAGINA,
  useAsignarTarifa,
  useCorregirPeso,
  useCorregirTarifaCuenta,
  useCrearTarifaCuenta,
  useDestinosTarifa,
  useEditarTarifaCuenta,
  useEfectoAsignacion,
  useEfectoCorreccion,
  useEnviosFacturables,
  useOpcionesAsignacion,
  usePreciosPorResolver,
  useTarifa,
  useTarifaGeneral,
  useTarifasCuenta,
} from "./consultas";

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
const falla = () => ({ error: { title: "X" }, response: new Response(null, { status: 503 }) });
const TARIFAS = "/api/v1/tarifas";
const DE_CUENTA = "/api/v1/cuentas/{cuenta_id}/tarifas";

function preparar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const envoltura = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={cliente}>{children}</QueryClientProvider>
  );
  return { cliente, envoltura };
}

beforeEach(() => {
  for (const metodo of [GET, POST, PATCH]) {
    metodo.mockReset();
    metodo.mockResolvedValue(ok({}));
  }
});

const valores = { base: 8000, kilo_adicional: 0, bulto_adicional: 0 };
const cuerpoTarifa = { vigente_desde: "2027-01-01", valores, excepciones: [] };
const porEnvio = { envio_id: "e1" };

describe("lecturas", () => {
  it("cada una va a su ruta con sus parámetros", async () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useTarifasCuenta("c1");
        useTarifaGeneral();
        useTarifa("t1");
        useDestinosTarifa();
        usePreciosPorResolver({ cuenta_id: "c1", aviso: "SIN_TARIFA", posicion: 50 });
        useOpcionesAsignacion("c1");
        useEnviosFacturables("c1", "2027-01", { aviso: "SIN_PESO", posicion: 50 });
      },
      { wrapper: envoltura },
    );
    await waitFor(() => expect(GET).toHaveBeenCalledTimes(7));
    expect(GET).toHaveBeenCalledWith(DE_CUENTA, { params: { path: { cuenta_id: "c1" } } });
    expect(GET).toHaveBeenCalledWith(`${TARIFAS}/general`);
    expect(GET).toHaveBeenCalledWith(`${TARIFAS}/{tarifa_id}`, { params: { path: { tarifa_id: "t1" } } });
    expect(GET).toHaveBeenCalledWith(`${TARIFAS}/destinos`);
    expect(GET).toHaveBeenCalledWith(`${TARIFAS}/por-resolver`, {
      params: { query: { cuenta_id: "c1", aviso: "SIN_TARIFA", posicion: 50, limite: LIMITE_PAGINA } },
    });
    expect(GET).toHaveBeenCalledWith(`${TARIFAS}/asignacion/opciones`, { params: { query: { cuenta_id: "c1" } } });
    expect(GET).toHaveBeenCalledWith("/api/v1/facturables/{cuenta_id}/{periodo}/envios", {
      params: {
        path: { cuenta_id: "c1", periodo: "2027-01" },
        query: { aviso: "SIN_PESO", posicion: 50, limite: LIMITE_PAGINA },
      },
    });
  });

  it("sin id, cuenta o mes no hay petición", () => {
    const { envoltura } = preparar();
    renderHook(
      () => {
        useTarifasCuenta(undefined);
        useTarifa(undefined);
        useOpcionesAsignacion(undefined);
        useEnviosFacturables(undefined, "2027-01");
        useEnviosFacturables("c1", undefined);
      },
      { wrapper: envoltura },
    );
    expect(GET).not.toHaveBeenCalled();
  });

  it.each([
    ["precios por resolver", (posicion: number) => usePreciosPorResolver({ posicion })],
    ["envíos de facturables", (posicion: number) => useEnviosFacturables("c1", "2027-01", { posicion })],
  ])("%s: al cambiar de página conserva los datos anteriores", async (_, usar) => {
    GET.mockResolvedValue(ok({ posicion: 0 }));
    const { envoltura } = preparar();
    const { result, rerender } = renderHook((posicion: number) => usar(posicion), {
      wrapper: envoltura,
      initialProps: 0,
    });
    await waitFor(() => expect(result.current.data).toEqual({ posicion: 0 }));
    GET.mockReturnValue(new Promise(() => {}));
    rerender(50);
    expect(result.current.data).toEqual({ posicion: 0 });
    expect(result.current.isPlaceholderData).toBe(true);
  });
});

/** Lo que una escritura puede dejar viejo, y algo ajeno que no debe tocar. */
const CACHE = {
  panelCuenta: claves.tarifasCuenta.cuenta("c1"),
  panelGeneral: claves.tarifasCuenta.general,
  detalleTarifa: claves.tarifasCuenta.ficha("t1"),
  porResolver: claves.tarifasCuenta.porResolver({ posicion: 0 }),
  lista: claves.listaFacturables("c1", "2027-01"),
  enviosDeLista: claves.enviosFacturables("c1", "2027-01", {}),
  envio: claves.envio("e1"),
  otroEnvio: claves.envio("e2"),
  custodia: claves.custodia("e1"),
  destinos: claves.destinosTarifa,
  liquidacion: claves.tarifas("r1"),
} satisfies Record<string, QueryKey>;

type Guardada = keyof typeof CACHE;

function sembrar(cliente: QueryClient) {
  for (const clave of Object.values(CACHE)) cliente.setQueryData(clave, {});
}

const invalidadas = (cliente: QueryClient) =>
  (Object.keys(CACHE) as Guardada[]).filter((n) => cliente.getQueryState(CACHE[n])!.isInvalidated).sort();

const TODO_LO_DE_TARIFAS: Guardada[] = [
  "detalleTarifa",
  "envio",
  "enviosDeLista",
  "lista",
  "otroEnvio",
  "panelCuenta",
  "panelGeneral",
  "porResolver",
];

type Escritura = {
  nombre: string;
  useHook: () => { mutateAsync: (valores: never) => Promise<unknown> };
  metodo: typeof POST;
  ruta: string;
  valores: object;
  path?: object;
  body: object;
  refresca: Guardada[];
};

const conClave = { clave: "k-1" };
const huella = "h".repeat(64);
const motivo = "Se digitó mal el valor";

const ESCRITURAS: Escritura[] = [
  {
    nombre: "crear la tarifa de una cuenta",
    useHook: () => useCrearTarifaCuenta({ cuentaId: "c1" }),
    metodo: POST,
    ruta: DE_CUENTA,
    valores: cuerpoTarifa,
    path: { cuenta_id: "c1" },
    body: cuerpoTarifa,
    refresca: TODO_LO_DE_TARIFAS,
  },
  {
    nombre: "crear la tarifa general",
    useHook: () => useCrearTarifaCuenta("GENERAL"),
    metodo: POST,
    ruta: `${TARIFAS}/general`,
    valores: cuerpoTarifa,
    body: cuerpoTarifa,
    refresca: TODO_LO_DE_TARIFAS,
  },
  {
    nombre: "editar la programada",
    useHook: () => useEditarTarifaCuenta("t1"),
    metodo: PATCH,
    ruta: `${TARIFAS}/{tarifa_id}`,
    valores: { ...cuerpoTarifa, revision_vista: 2 },
    path: { tarifa_id: "t1" },
    body: { ...cuerpoTarifa, revision_vista: 2 },
    refresca: TODO_LO_DE_TARIFAS,
  },
  {
    nombre: "corregir",
    useHook: () => useCorregirTarifaCuenta("t1"),
    metodo: POST,
    ruta: `${TARIFAS}/{tarifa_id}/correccion`,
    valores: { valores, excepciones: [], motivo, huella, revision_vista: 2 },
    path: { tarifa_id: "t1" },
    body: { valores, excepciones: [], motivo, huella, revision_vista: 2 },
    refresca: TODO_LO_DE_TARIFAS,
  },
  {
    nombre: "asignar",
    useHook: () => useAsignarTarifa(),
    metodo: POST,
    ruta: `${TARIFAS}/asignacion`,
    valores: { alcance: porEnvio, tarifa_id: "t1", motivo, huella },
    body: { alcance: porEnvio, tarifa_id: "t1", motivo, huella },
    refresca: TODO_LO_DE_TARIFAS,
  },
  {
    nombre: "corregir el peso",
    useHook: () => useCorregirPeso(),
    metodo: POST,
    ruta: "/api/v1/bodega/pesos",
    valores: { envio_id: "e1", peso: "7,2" },
    body: { envio_id: "e1", peso: "7,2" },
    refresca: ["envio", "enviosDeLista", "lista", "porResolver"],
  },
];

describe.each(ESCRITURAS)("$nombre", ({ useHook, metodo, ruta, valores: entrada, path, body, refresca }) => {
  const esperado = {
    params: { ...(path ? { path } : {}), header: { "Idempotency-Key": "k-1" } },
    body,
  };

  it("manda la Idempotency-Key, la conserva al reintentar y refresca lo suyo, también si falla", async () => {
    metodo.mockResolvedValueOnce(falla());
    const { envoltura, cliente } = preparar();
    const { result } = renderHook(useHook, { wrapper: envoltura });
    const enviar = () => result.current.mutateAsync({ ...entrada, ...conClave } as never);

    sembrar(cliente);
    await act(() => expect(enviar()).rejects.toThrow());
    expect(invalidadas(cliente)).toEqual(refresca);

    sembrar(cliente);
    await act(enviar);
    expect(invalidadas(cliente)).toEqual(refresca);
    expect(metodo.mock.calls).toEqual([
      [ruta, esperado],
      [ruta, esperado],
    ]);
  });
});

describe("efectos: preguntan y no escriben", () => {
  it.each([
    [
      "de una corrección",
      () => useEfectoCorreccion("t1"),
      { valores, excepciones: [] },
      `${TARIFAS}/{tarifa_id}/correccion/efecto`,
      { path: { tarifa_id: "t1" } },
    ],
    [
      "de una asignación",
      () => useEfectoAsignacion(),
      { alcance: porEnvio, tarifa_id: "t1" },
      `${TARIFAS}/asignacion/efecto`,
      undefined,
    ],
  ])("%s va sin Idempotency-Key y no invalida nada", async (_, usar, body, ruta, params) => {
    const { envoltura, cliente } = preparar();
    sembrar(cliente);
    const { result } = renderHook(
      usar as () => { mutateAsync: (valores: never) => Promise<unknown> },
      { wrapper: envoltura },
    );
    await act(() => result.current.mutateAsync(body as never));
    expect(POST.mock.calls).toEqual([[ruta, params ? { params, body } : { body }]]);
    expect(invalidadas(cliente)).toEqual([]);
  });
});
