import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import erroresApi from "../../../../api/app/modules/devoluciones/errores.py?raw";
import {
  claves,
  pedirLoteXlsx,
  useAbrirLote,
  useAccionesDevolucion,
  useAnularLote,
  useCancelarDevolucion,
  useCerrarLote,
  useConsultarCodigos,
  useCuentasFiltro,
  useCuentasPorDevolver,
  useDeclararSiniestro,
  useDevolverEnvio,
  useLeerLote,
  useLoteDevolucion,
  useMarcarDevoluciones,
  useQuitarBulto,
  useReenviarCorreoLote,
  useReferenciaLote,
  useRegistrarRecibo,
  useSalidaLote,
  useSubirActaFirmada,
  useUrlActaDevolucion,
  useUrlActaFirmada,
} from "./consultas";
import { ErrorApi } from "./errores";
import {
  bultosDelRechazo,
  loteAbiertoDelRechazo,
  textoErrorDevolucion,
  textoRazonCierre,
  textoResultadoConsulta,
  textoResultadoLote,
} from "./textosDevolucion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const HORA = "2026-12-24T15:00:00.000Z";
const BASE = "/api/v1/devoluciones";
const LOTE = `${BASE}/lotes/{lote_id}`;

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

describe("escrituras de devoluciones: Idempotency-Key e invalidación", () => {
  const casos: [string, () => { mutateAsync: unknown }, string, Record<string, unknown>, object][] = [
    ["devolver", () => useDevolverEnvio(), `${BASE}/envios/{envio_id}`, { envio_id: "e1", motivo_codigo: "OTRO" }, { envio_id: "e1" }],
    [
      "cancelar",
      () => useCancelarDevolucion(),
      `${BASE}/envios/{envio_id}/cancelacion`,
      { envio_id: "e1", motivo: "La cuenta pide entregarlo" },
      { envio_id: "e1" },
    ],
    ["marcar", () => useMarcarDevoluciones(), `${BASE}/marcas`, { envios: ["e1"] }, {}],
    ["abrir lote", () => useAbrirLote(), `${BASE}/lotes`, { cuenta_id: "c1" }, {}],
    ["leer", () => useLeerLote("l1"), `${LOTE}/lecturas`, { codigo: "X-1", hora_dispositivo: HORA }, { lote_id: "l1" }],
    ["quitar", () => useQuitarBulto("l1"), `${LOTE}/bultos/{bulto_id}/retiro`, { bulto_id: "b1" }, { lote_id: "l1", bulto_id: "b1" }],
    ["anular", () => useAnularLote("l1"), `${LOTE}/anulacion`, { motivo: "Se armó por error" }, { lote_id: "l1" }],
    ["referencia", () => useReferenciaLote("l1"), `${LOTE}/referencia`, { referencia_aliado: "DV-1" }, { lote_id: "l1" }],
    ["cerrar", () => useCerrarLote("l1"), `${LOTE}/cierre`, {}, { lote_id: "l1" }],
    ["salida", () => useSalidaLote("l1"), `${LOTE}/salida`, { modalidad: "CUENTA_RECOGE" }, { lote_id: "l1" }],
    ["reenviar correo", () => useReenviarCorreoLote("l1"), `${LOTE}/notificacion`, {}, { lote_id: "l1" }],
    [
      "registrar recibo",
      () => useRegistrarRecibo("l1"),
      `${LOTE}/recibos`,
      { archivo_sha256: "a".repeat(64), archivo_mime: "application/pdf", recibio_nombre: "Ana", fecha_recibo: "2026-12-24", bultos: ["b1"] },
      { lote_id: "l1" },
    ],
    [
      "declarar siniestro",
      () => useDeclararSiniestro("l1"),
      `${LOTE}/bultos/{bulto_id}/siniestro`,
      { bulto_id: "b1", valor_cobrado: 0, motivo: "No llegó a la cuenta" },
      { lote_id: "l1", bulto_id: "b1" },
    ],
  ];

  it.each(casos)("%s", async (_n, hook, ruta, valores, enRuta) => {
    POST.mockResolvedValue(ok({}));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)({ ...valores, clave: "k-1" }));

    const [rutaLlamada, opciones] = POST.mock.calls[0]!;
    expect(rutaLlamada).toBe(ruta);
    expect(opciones.params.header).toEqual({ "Idempotency-Key": "k-1" });
    expect(opciones.params.path ?? {}).toEqual(enRuta);
    // La clave y los ids de la ruta no viajan en el cuerpo (la API rechaza campos de más).
    for (const campo of ["clave", ...Object.keys(enRuta)]) expect(opciones.body ?? {}).not.toHaveProperty(campo);
    const lista = invalidar.mock.calls.map(([f]) => f?.queryKey);
    expect(lista).toEqual(
      expect.arrayContaining([claves.devoluciones, ["envio"], claves.novedades, claves.retenidos]),
    );
  });

  it("subir el acta firmada manda el archivo en el campo `archivo` e invalida lo mismo", async () => {
    POST.mockResolvedValue(ok({ archivo_sha256: "a", archivo_mime: "application/pdf" }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useSubirActaFirmada("l1"), { wrapper: envoltura });
    await act(() => result.current.mutateAsync(new File(["%PDF"], "acta.pdf", { type: "application/pdf" })));
    const [ruta, opciones] = POST.mock.calls[0]!;
    expect(ruta).toBe(`${LOTE}/acta-firmada`);
    expect((opciones.bodySerializer() as FormData).get("archivo")).toBeInstanceOf(File);
    expect(invalidar.mock.calls.map(([f]) => f?.queryKey)).toContainEqual(claves.devoluciones);
  });

  it("consultar códigos no escribe: ni clave ni invalidación", async () => {
    POST.mockResolvedValue(ok({ resultados: [] }));
    const { envoltura, invalidar } = preparar();
    const { result } = renderHook(() => useConsultarCodigos(), { wrapper: envoltura });
    await act(() => result.current.mutateAsync({ codigos: ["X-1"] }));
    expect(POST.mock.calls[0]).toEqual([`${BASE}/consulta`, { body: { codigos: ["X-1"] } }]);
    expect(invalidar).not.toHaveBeenCalled();
  });
});

describe("useLoteDevolucion", () => {
  afterEach(() => vi.useRealTimers());
  const ficha = (extra: object) => ok({ id: "l1", acta: { numero: 1 }, pdf_listo: false, ...extra });
  const montar = () => {
    const { envoltura } = preparar();
    return renderHook(() => useLoteDevolucion("l1"), { wrapper: envoltura });
  };

  it("con el lote cerrado y sin PDF consulta cada 5 s, y deja de hacerlo cuando está listo", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    GET.mockResolvedValueOnce(ficha({})).mockResolvedValue(ficha({ pdf_listo: true }));
    const { result } = montar();
    await waitFor(() => expect(result.current.data).toBeDefined());
    await act(() => vi.advanceTimersByTimeAsync(5000));
    await waitFor(() => expect(result.current.data?.pdf_listo).toBe(true));
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(GET).toHaveBeenCalledTimes(2);
  });

  it("con el correo pendiente sondea hasta que sale, con tope", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const conCorreo = (estado: string) => ficha({ pdf_listo: true, correo: { estado } });
    GET.mockResolvedValueOnce(conCorreo("PENDIENTE")).mockResolvedValue(conCorreo("ENVIADA"));
    const { result, unmount } = montar();
    await waitFor(() => expect(result.current.data).toBeDefined());
    await act(() => vi.advanceTimersByTimeAsync(5000));
    await waitFor(() => expect(result.current.data?.correo?.estado).toBe("ENVIADA"));
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(GET).toHaveBeenCalledTimes(2);
    unmount();

    GET.mockReset().mockResolvedValue(conCorreo("PENDIENTE"));
    const otra = montar();
    await waitFor(() => expect(otra.result.current.data).toBeDefined());
    await act(() => vi.advanceTimersByTimeAsync(180_000));
    const hasta = GET.mock.calls.length;
    expect(hasta).toBeGreaterThan(5);
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(GET).toHaveBeenCalledTimes(hasta);
  });

  it("con el lote abierto (sin acta) no sondea", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    GET.mockResolvedValue(ficha({ acta: null }));
    const { result } = montar();
    await waitFor(() => expect(result.current.data).toBeDefined());
    await act(() => vi.advanceTimersByTimeAsync(20_000));
    expect(GET).toHaveBeenCalledTimes(1);
  });
});

describe("URL firmadas y descargas", () => {
  it.each([
    ["el PDF del acta", () => useUrlActaDevolucion("l1"), undefined],
    ["el acta firmada", () => useUrlActaFirmada(), "r1"],
  ])("la URL de %s no queda en caché", async (_n, hook, valor) => {
    GET.mockResolvedValue(ok({ url: "https://firmada", expira_en_segundos: 300 }));
    const { cliente, envoltura } = preparar();
    const { result, unmount } = renderHook(() => hook(), { wrapper: envoltura });
    await act(() => (result.current.mutateAsync as (v: unknown) => Promise<unknown>)(valor));
    expect(cliente.getQueryCache().getAll()).toHaveLength(0);
    unmount();
    await waitFor(() => expect(cliente.getMutationCache().getAll()).toHaveLength(0));
  });

  it("el Excel del lote se pide como blob", async () => {
    GET.mockResolvedValue(ok(new Blob()));
    await pedirLoteXlsx("l1");
    expect(GET).toHaveBeenCalledWith(`${LOTE}/exportacion`, { params: { path: { lote_id: "l1" } }, parseAs: "blob" });
  });
});

describe("cuentas y permisos", () => {
  it("el filtro de devoluciones incluye las cuentas con lotes; para abrir un lote, solo las que tienen pendientes", async () => {
    GET.mockResolvedValue(ok([]));
    const { envoltura } = preparar();
    renderHook(() => [useCuentasFiltro("devoluciones"), useCuentasPorDevolver()], { wrapper: envoltura });
    await waitFor(() => expect(GET).toHaveBeenCalledTimes(2));
    expect(GET.mock.calls.map(([, o]) => o.params.query)).toEqual(
      expect.arrayContaining([{ con_lotes: true }, { con_lotes: false }]),
    );
  });

  it("las acciones de la API se cruzan con los permisos de quien entra", async () => {
    GET.mockResolvedValue(ok({ permisos: ["devoluciones.ver", "devoluciones.armar"] }));
    const { envoltura } = preparar();
    const { result } = renderHook(() => useAccionesDevolucion(), { wrapper: envoltura });
    await waitFor(() => expect(result.current.puede("devoluciones.armar")).toBe(true));
    expect(result.current.permitidas(["REGISTRAR_SALIDA", "REENVIAR_CORREO", "EDITAR_REFERENCIA"])).toEqual([
      "REGISTRAR_SALIDA",
      "EDITAR_REFERENCIA",
    ]);
    expect(result.current.permitidas(["CANCELAR", "DECLARAR_SINIESTRO"])).toEqual([]);
  });
});

describe("textos de devoluciones", () => {
  const CODIGOS = [...erroresApi.matchAll(/super\(\)\.__init__\(\s*"([A-Z_]+)"/g)].map((m) => m[1]!);
  const DE_OTROS_MODULOS = [
    "NOTIFICACION_YA_ENVIADA",
    "SIN_DESTINATARIOS",
    "CUENTA_NO_ENCONTRADA",
    "ENVIO_NO_ENCONTRADO",
    "IDEMPOTENCY_KEY_REUTILIZADA",
  ];

  it("traduce cada código del módulo de la API", () => {
    expect(CODIGOS.length).toBeGreaterThan(25);
    for (const codigo of [...CODIGOS, ...DE_OTROS_MODULOS]) {
      expect(textoErrorDevolucion(new ErrorApi(409, codigo), "sin texto"), codigo).not.toBe("sin texto");
    }
  });

  it("un código desconocido usa el texto por defecto y un 403 dice que no puede", () => {
    expect(textoErrorDevolucion(new ErrorApi(409, "OTRA_COSA"), "Por defecto")).toBe("Por defecto");
    expect(textoErrorDevolucion(new Error("red"), "Por defecto")).toBe("Por defecto");
    expect(textoErrorDevolucion(new ErrorApi(403, "SIN_PERMISO"), "Por defecto")).toBe("Tu usuario no puede hacer esta acción.");
  });

  it("LOTE_OCUPADO dice que otra persona tiene el lote", () => {
    expect(textoErrorDevolucion(new ErrorApi(409, "LOTE_OCUPADO"), "x")).toBe(
      "Otra persona está trabajando en este lote. Espera unos segundos y vuelve a intentarlo.",
    );
  });

  it("un rechazo de validación dice lo que dijo la API; un código conocido conserva su texto", () => {
    const campos = { motivo: "Debe tener como máximo 500 caracteres." };
    expect(textoErrorDevolucion(new ErrorApi(422, "VALIDACION", undefined, undefined, campos), "x")).toBe(campos.motivo);
    expect(textoErrorDevolucion(new ErrorApi(422, "MOTIVO_REQUERIDO", undefined, undefined, campos), "x")).toBe(
      "Elige el motivo de la devolución.",
    );
  });

  it("LOTE_LLENO dice el tope que manda la API", () => {
    expect(textoErrorDevolucion(new ErrorApi(409, "LOTE_LLENO", undefined, { tope: 250 }), "x")).toBe(
      "El lote ya tiene 250 bultos, que es el máximo. Si algún envío quedó incompleto, quita sus bultos. Después ciérralo y abre otro.",
    );
  });

  it("LOTE_CAMBIO solo pide quitar cuando no falta nada por escanear", () => {
    const rechazo = (...razones: string[]) =>
      new ErrorApi(409, "LOTE_CAMBIO", undefined, {
        bultos: razones.map((razon, i) => ({ bulto_id: `b${i}`, guia: "G", codigo_mostrado: "G-1", razon })),
      });
    expect(textoErrorDevolucion(rechazo("CAMBIO"), "x")).toBe(
      "El lote cambió y no se cerró. Quita los bultos marcados y vuelve a cerrar.",
    );
    expect(textoErrorDevolucion(rechazo("CAMBIO", "POR_ESCANEAR"), "x")).toContain("Escanea los bultos que faltan");
    expect(bultosDelRechazo(rechazo("CAMBIO"))).toHaveLength(1);
    expect(bultosDelRechazo(new ErrorApi(409, "LOTE_VACIO"))).toEqual([]);
  });

  it("LOTE_YA_ABIERTO deja llegar al lote abierto", () => {
    const e = new ErrorApi(409, "LOTE_YA_ABIERTO", undefined, { lote_id: "l9", numero: 4 });
    expect(loteAbiertoDelRechazo(e)).toEqual({ id: "l9", numero: 4 });
    expect(loteAbiertoDelRechazo(new ErrorApi(409, "LOTE_VACIO"))).toBeUndefined();
  });

  it("los resultados y las razones se completan con los datos de la API", () => {
    expect(textoResultadoConsulta({ codigo: "X", resultado: "EN_DEVOLUCION", lote_numero: 3 })).toBe("Ya está en el lote N.º 3");
    expect(textoResultadoLote({ resultado: "OTRA_CUENTA", cuenta: "Tienda Uno" })).toBe(
      "Es de otra cuenta (Tienda Uno): no va en este lote.",
    );
    expect(textoRazonCierre({ codigo: "INCOMPLETOS", cantidad: 2 })).toBe(
      "Hay 2 envíos incompletos. Escanea los bultos que faltan o quita del lote los demás bultos de esos envíos.",
    );
  });
});
