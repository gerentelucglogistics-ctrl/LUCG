import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Consola from "../Consola";
import { renderConConsulta } from "../lib/prueba";
import Tablero from "./Tablero";

const GET = vi.fn();
const getSession = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a) },
  supabase: {
    auth: {
      getSession: () => getSession(),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => undefined } } }),
      signOut: vi.fn(),
    },
  },
}));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true, usa_conector: true };
const RESUMEN = {
  calculado_en: "2026-12-07T15:00:00Z",
  ultima_entrega_importada: "2026-11-30T05:00:00Z",
  ultima_importacion_entregas: "2026-12-01T05:00:00Z",
  pendientes: 12,
  pendientes_por_rango: { "0": 4, "1": 3, "2": 2, "3-5": 2, "6+": 1 },
  pendientes_sin_llegada: 0,
  vencidos: 3,
  vencidos_en_devolucion: 2,
  entregados_tarde: 4,
  sin_plazo: 2,
  multa: { estado: "POR_CONFIRMAR", tipo: null, total: null, leyenda: "por confirmar: gerencia" },
  riesgo_perdido: null,
};

const PENDIENTE = {
  envio_id: "e1",
  guia_lucg: "LUCG-0001",
  guia: "IM123",
  estado_operativo: "RECIBIDO_BODEGA",
  estado_nombre: "Recibido sin clasificar",
  grupo_panel: "en-inventario",
  llegada: "2026-12-01T15:00:00Z",
  fecha_limite: "2026-12-03T04:59:00Z",
  dias_antiguedad: 6,
  rango: "6+",
  vencido: true,
  municipio_codigo: "05045",
  marcas: [],
};
const PAGINA = { calculado_en: "2026-12-07T15:00:00Z", ultima_entrega_importada: null, ultima_importacion_entregas: null };
const pendientes = (items: unknown[] = [PENDIENTE], total = items.length, posicion = 0) => ({
  data: { ...PAGINA, total, posicion, limite: 50, items },
});
const VENCIMIENTO = {
  envio_id: "e2",
  guia_lucg: "LUCG-0002",
  guia: "IM999",
  estado_operativo: "ENTREGADO",
  estado_nombre: "Entregado",
  grupo_panel: "entregados",
  tipo: "TARDE",
  llegada: "2026-12-01T15:00:00Z",
  fecha_limite: "2026-12-03T04:59:00Z",
  entregado_en: "2026-12-05T15:00:00Z",
  retraso_horas: 58,
  dias_retraso: 2,
  multa_estado: "CALCULADA",
  multa_monto: "50000",
  municipio_codigo: null,
  marcas: [],
  por_devolver: false,
  lote_id: null,
  lote_numero: null,
};
const vencimientos = (items: unknown[] = [VENCIMIENTO]) => ({
  data: {
    ...PAGINA,
    total: items.length,
    posicion: 0,
    limite: 50,
    multa: { estado: "POR_CONFIRMAR", tipo: null, total: null, leyenda: "por confirmar: gerencia" },
    items,
    recaudo: null,
  },
});

let rutas: Record<string, unknown> = {};
function responder(resumen: unknown, extra: Record<string, unknown> = {}) {
  rutas = { "/api/v1/seguimiento/pendientes": pendientes(), "/api/v1/seguimiento/vencimientos": vencimientos(), ...extra };
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/catalogos/municipios") return { data: [{ codigo: "05045", nombre: "Apartadó", activo: true }] };
    if (ruta in rutas) return rutas[ruta];
    if (ruta === "/api/v1/seguimiento/resumen") return resumen;
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg" } };
    return { data: { status: "ok", version: "t" } };
  });
}

beforeEach(() => {
  GET.mockReset();
  getSession.mockReset();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Tablero", () => {
  it("muestra las cifras del resumen, la leyenda de la multa y la última entrega en hora de Bogotá", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByTestId("indicador-pendientes")).toHaveTextContent("12");
    expect(screen.getByTestId("indicador-vencidos")).toHaveTextContent("3");
    expect(screen.getByTestId("indicador-tarde")).toHaveTextContent("4");
    expect(screen.getByTestId("indicador-sin-plazo")).toHaveTextContent("2");
    expect(screen.getByTestId("indicador-multa")).toHaveTextContent("por confirmar: gerencia");
    expect(screen.getByText(/Última entrega importada: 2026-11-30 00:00/)).toBeInTheDocument();
  });

  it("con la multa calculada muestra el monto en pesos", async () => {
    responder({ data: { ...RESUMEN, multa: { estado: "CALCULADA", tipo: "FIJO_POR_DIA", total: "1234567", leyenda: null } } });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByTestId("indicador-multa")).toHaveTextContent("$ 1.234.567");
  });

  it("si la consulta falla muestra el error y Reintentar vuelve a consultar", async () => {
    responder({ data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar/);
    responder({ data: RESUMEN });
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByTestId("indicador-pendientes")).toHaveTextContent("12");
  });

  it("sin entregas importadas ni cifras muestra el vacío con instrucción", async () => {
    responder({
      data: { ...RESUMEN, ultima_entrega_importada: null, ultima_importacion_entregas: null, pendientes: 0, vencidos: 0, vencidos_en_devolucion: 0, entregados_tarde: 0, sin_plazo: 0 },
    });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByText(/Carga un archivo de llegada o de entregas/)).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión, no el esqueleto", async () => {
    act(() => onlineManager.setOnline(false));
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
    expect(screen.queryByText("Cargando…")).not.toBeInTheDocument();
  });

  it("con datos ya cargados y sin conexión sigue mostrándolos", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByTestId("indicador-pendientes")).toHaveTextContent("12");
    act(() => onlineManager.setOnline(false));
    expect(screen.getByTestId("indicador-pendientes")).toHaveTextContent("12");
  });

  it("avisa cuando la cuenta no tiene contrato vigente", async () => {
    // `responder` da a cada ruta su forma; solo se cambia la cuenta. Antes todas las rutas recibían el resumen y el
    // catálogo de municipios fallaba en `.map` según el orden de resolución de las consultas (CI del PR #53).
    responder({ data: RESUMEN });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/cuentas" ? { data: [{ ...CUENTA, contrato_vigente: false }] } : base(ruta),
    );
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByText("La cuenta no tiene contrato vigente")).toBeInTheDocument();
  });
});

function Ubicacion() {
  const { pathname, search } = useLocation();
  return <span data-testid="ubicacion">{`${pathname}${search}`}</span>;
}

describe("Tablero: cuenta sin conector y enlaces (fase 3.5.1, D-08, D-16)", () => {
  it("un 409 CUENTA_SIN_CONECTOR del resumen muestra el estado de la cuenta, sin «Reintentar»", async () => {
    responder({ data: undefined, error: { title: "CUENTA_SIN_CONECTOR" }, response: { status: 409 } });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    expect(await screen.findByText("Esta cuenta no usa el conector IMILE")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Envíos" })).toHaveAttribute("href", "/consola/envios?cuenta=c1");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("un refresco fallido de las cuentas deja los indicadores a la vista", async () => {
    responder({ data: RESUMEN });
    const { cliente } = renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    expect(await screen.findByTestId("indicador-pendientes")).toHaveTextContent("12");
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/cuentas" ? { error: { title: "ERROR_API" }, response: { status: 500 } } : base(ruta),
    );
    await act(() => cliente.invalidateQueries({ queryKey: ["cuentas"] }));
    await waitFor(() => expect(cliente.getQueryState(["cuentas", "aliados"])?.status).toBe("error"));
    expect(screen.getByTestId("indicador-pendientes")).toHaveTextContent("12");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("«Cargar archivo» conserva ?cuenta=", async () => {
    responder({ data: RESUMEN });
    // El destino es otra ruta: con el tablero montado, `useCuenta` volvería a escribir `?cuenta=` y taparía el fallo.
    renderConConsulta(
      <Routes>
        <Route path="/consola/imile" element={<Tablero />} />
        <Route path="/consola/imile/carga" element={<Ubicacion />} />
      </Routes>,
      { ruta: "/consola/imile?cuenta=c1" },
    );
    await screen.findByTestId("indicador-pendientes");
    await userEvent.click(screen.getByRole("button", { name: "Cargar archivo" }));
    expect(screen.getByTestId("ubicacion").textContent).toBe("/consola/imile/carga?cuenta=c1");
  });
});

const llamadas = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta);

describe("Tablero: pendientes, vencimientos y descarga", () => {
  it("la tabla de pendientes muestra estado de la API, municipio por nombre y enlace al detalle", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    const enlaces = await screen.findAllByRole("link", { name: "IM123" });
    for (const enlace of enlaces) expect(enlace).toHaveAttribute("href", "/consola/envios/e1?cuenta=c1");
    expect(screen.getAllByText("Recibido sin clasificar").length).toBeGreaterThan(0);
    expect(await screen.findAllByText("Apartadó")).not.toHaveLength(0);
    expect(screen.getAllByText("Vencido").length).toBeGreaterThan(0);
  });

  it("elegir un rango lo pone en la URL, vuelve a la primera página y la consulta lo lleva", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&posicion=50" });
    await userEvent.click(await screen.findByRole("button", { name: /3-5 días/ }));
    await waitFor(() =>
      expect(llamadas("/api/v1/seguimiento/pendientes").at(-1)?.[1].params.query).toEqual({
        cuenta_id: "c1",
        rango: "3-5",
        posicion: 0,
        limite: 50,
      }),
    );
    expect(await screen.findByText("Filtro activo")).toBeInTheDocument();
  });

  it("un rango desconocido en la URL no llega a la API", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&rango=DROP" });
    await screen.findAllByRole("link", { name: "IM123" });
    expect(llamadas("/api/v1/seguimiento/pendientes")[0]?.[1].params.query.rango).toBeUndefined();
  });

  it("el Paginador cambia la posición", async () => {
    responder({ data: RESUMEN }, { "/api/v1/seguimiento/pendientes": pendientes([PENDIENTE], 120, 0) });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    expect(await screen.findByText("1–50 de 120")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Siguiente" }));
    await waitFor(() => expect(llamadas("/api/v1/seguimiento/pendientes").at(-1)?.[1].params.query.posicion).toBe(50));
  });

  it("Vencidos consulta tipo=VENCIDO y muestra el retraso y la multa o «por confirmar»", async () => {
    responder(
      { data: RESUMEN },
      {
        "/api/v1/seguimiento/vencimientos": vencimientos([
          { ...VENCIMIENTO, tipo: "VENCIDO", multa_estado: "POR_CONFIRMAR", multa_monto: null },
        ]),
      },
    );
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    await userEvent.click(await screen.findByRole("tab", { name: "Vencidos" }));
    expect(await screen.findAllByText("2 d (58 h)")).not.toHaveLength(0);
    expect(llamadas("/api/v1/seguimiento/vencimientos")[0]?.[1].params.query.tipo).toBe("VENCIDO");
    expect(screen.getAllByText("por confirmar: gerencia").length).toBeGreaterThan(0);
  });

  it("Entregados tarde consulta tipo=TARDE y muestra la multa en pesos", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=tarde" });
    expect(await screen.findAllByText("$ 50.000")).not.toHaveLength(0);
    expect(llamadas("/api/v1/seguimiento/vencimientos")[0]?.[1].params.query.tipo).toBe("TARDE");
    expect(screen.getAllByRole("link", { name: "IM999" })[0]).toHaveAttribute("href", "/consola/envios/e2?cuenta=c1");
  });

  it("sin pendientes que coincidan muestra el vacío con instrucción", async () => {
    responder({ data: RESUMEN }, { "/api/v1/seguimiento/pendientes": pendientes([]) });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    expect(await screen.findByText("Ningún envío pendiente coincide")).toBeInTheDocument();
    expect(screen.getByText(/Cambia el rango o el plazo/)).toBeInTheDocument();
  });

  it("si falla la tabla muestra el error con Reintentar", async () => {
    responder({ data: RESUMEN }, { "/api/v1/seguimiento/pendientes": { data: undefined, error: { title: "X" }, response: { status: 500 } } });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    const aviso = await screen.findByText(/No pudimos cargar pendientes de imile/i);
    expect(within(aviso.closest("[role=alert]") as HTMLElement).getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  describe("descarga .xlsx", () => {
    const crear = vi.fn(() => "blob:x");
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    beforeEach(() => {
      URL.createObjectURL = crear;
      URL.revokeObjectURL = vi.fn();
      crear.mockClear();
      clic.mockClear();
    });

    it("descarga con parseAs blob y crea el enlace temporal", async () => {
      responder(
        { data: RESUMEN },
        { "/api/v1/seguimiento/vencimientos.xlsx": { data: new Blob(["x"]), response: new Response(null) } },
      );
      renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos" });
      await userEvent.click(await screen.findByRole("button", { name: "Descargar .xlsx" }));
      await waitFor(() => expect(clic).toHaveBeenCalledOnce());
      const [, opciones] = llamadas("/api/v1/seguimiento/vencimientos.xlsx")[0] as [string, { parseAs: string; params: { query: unknown } }];
      expect(opciones.parseAs).toBe("blob");
      expect(opciones.params.query).toEqual({ cuenta_id: "c1", tipo: "VENCIDO" });
    });

    it("un 422 muestra el texto de la API sin romper la pantalla", async () => {
      const detail = "La exportación tiene demasiadas filas: filtre por fechas o por tipo";
      responder(
        { data: RESUMEN },
        {
          "/api/v1/seguimiento/vencimientos.xlsx": {
            error: { title: "EXPORTACION_DEMASIADO_GRANDE", detail },
            response: new Response(null, { status: 422 }),
          },
        },
      );
      renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos" });
      await userEvent.click(await screen.findByRole("button", { name: "Descargar .xlsx" }));
      expect(await screen.findByText(detail)).toBeInTheDocument();
      expect(screen.getByRole("heading", { name: "Tablero IMILE" })).toBeInTheDocument();
    });

    it("sin conexión el botón está deshabilitado y lo explica", async () => {
      responder({ data: RESUMEN });
      renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos" });
      await screen.findByRole("button", { name: "Descargar .xlsx" });
      act(() => onlineManager.setOnline(false));
      expect(screen.getByRole("button", { name: "Descargar .xlsx" })).toBeDisabled();
      expect(screen.getByText("La descarga no está disponible sin conexión.")).toBeInTheDocument();
    });
  });
});

const EN_DEVOLUCION = {
  ...VENCIMIENTO,
  envio_id: "e3",
  guia: "IM777",
  tipo: "VENCIDO_EN_DEVOLUCION",
  estado_operativo: "EN_DEVOLUCION",
  estado_nombre: "En devolución",
  grupo_panel: "en-devolucion",
  entregado_en: null,
  lote_id: "l7",
  lote_numero: 7,
};
const CEROS = {
  ultima_entrega_importada: null,
  ultima_importacion_entregas: null,
  pendientes: 0,
  vencidos: 0,
  vencidos_en_devolucion: 0,
  entregados_tarde: 0,
  sin_plazo: 0,
};
const conPermisos = (permisos: string[]) => ({
  "/api/v1/yo": { data: { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg", permisos } },
});

describe("Tablero: vencidos en devolución (D-16)", () => {
  const NOTA = "La multa sigue corriendo hasta que la cuenta recibe la devolución (por confirmar: gerencia).";

  it("muestra la tarjeta después de «Vencidos» y la multa dice que incluye los envíos en devolución", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    const tarjeta = await screen.findByTestId("indicador-vencidos-devolucion");
    expect(tarjeta).toHaveTextContent("Vencidos en devolución");
    expect(tarjeta).toHaveTextContent("2");
    expect(screen.getByTestId("indicador-vencidos").nextElementSibling).toBe(tarjeta);
    expect(screen.getByTestId("indicador-multa")).toHaveTextContent("Incluye los envíos en devolución");
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual([
      "Pendientes",
      "Vencidos",
      "Vencidos en devolución",
      "Entregados tarde",
    ]);
  });

  it("la pestaña pide su tipo y muestra la nota, el lote con enlace y la multa del conjunto", async () => {
    responder(
      { data: RESUMEN },
      { "/api/v1/seguimiento/vencimientos": vencimientos([EN_DEVOLUCION]), ...conPermisos(["devoluciones.ver"]) },
    );
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos-devolucion" });
    const enlaces = await screen.findAllByRole("link", { name: "Lote N.º 7" });
    expect(enlaces[0]).toHaveAttribute("href", "/consola/bodega/devoluciones/lotes/l7?cuenta=c1");
    expect(llamadas("/api/v1/seguimiento/vencimientos")[0]?.[1].params.query.tipo).toBe("VENCIDO_EN_DEVOLUCION");
    expect(screen.getByRole("tab", { name: "Vencidos en devolución" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText(NOTA)).toBeInTheDocument();
    expect(screen.getByTestId("multa-conjunto")).toHaveTextContent("por confirmar: gerencia");
    expect(screen.queryByText("Entregado", { selector: "th" })).not.toBeInTheDocument();
  });

  it("sin permiso de devoluciones el lote se ve sin enlace", async () => {
    responder({ data: RESUMEN }, { "/api/v1/seguimiento/vencimientos": vencimientos([EN_DEVOLUCION]) });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos-devolucion" });
    expect(await screen.findAllByText("Lote N.º 7")).not.toHaveLength(0);
    expect(screen.queryByRole("link", { name: "Lote N.º 7" })).not.toBeInTheDocument();
  });

  it("las otras pestañas no llevan la nota ni la columna «Lote»", async () => {
    responder({ data: RESUMEN });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos" });
    await screen.findAllByRole("link", { name: "IM999" });
    expect(screen.queryByText(NOTA)).not.toBeInTheDocument();
    expect(screen.queryByText("Lote")).not.toBeInTheDocument();
  });

  it("descarga el .xlsx de su tipo", async () => {
    responder(
      { data: RESUMEN },
      { "/api/v1/seguimiento/vencimientos.xlsx": { data: new Blob(["x"]), response: new Response(null) } },
    );
    URL.createObjectURL = vi.fn(() => "blob:x");
    URL.revokeObjectURL = vi.fn();
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos-devolucion" });
    await userEvent.click(await screen.findByRole("button", { name: "Descargar .xlsx" }));
    await waitFor(() => expect(clic).toHaveBeenCalled());
    const [, opciones] = llamadas("/api/v1/seguimiento/vencimientos.xlsx")[0] as [string, { params: { query: unknown } }];
    expect(opciones.params.query).toEqual({ cuenta_id: "c1", tipo: "VENCIDO_EN_DEVOLUCION" });
  });

  it("sin envíos en el grupo muestra su vacío", async () => {
    responder({ data: RESUMEN }, { "/api/v1/seguimiento/vencimientos": vencimientos([]) });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos-devolucion" });
    expect(await screen.findByText("No hay envíos vencidos en devolución")).toBeInTheDocument();
  });

  it("un vencido por devolver muestra la marca «Por devolver» en «Marcas»", async () => {
    responder(
      { data: RESUMEN },
      { "/api/v1/seguimiento/vencimientos": vencimientos([{ ...VENCIMIENTO, tipo: "VENCIDO", por_devolver: true }]) },
    );
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos" });
    expect(await screen.findAllByText("Por devolver")).not.toHaveLength(0);
  });

  it("con todo en cero salvo el grupo en devolución sí muestra las cifras", async () => {
    responder({ data: { ...RESUMEN, ...CEROS, vencidos_en_devolucion: 1 } });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    expect(await screen.findByTestId("indicador-vencidos-devolucion")).toHaveTextContent("1");
    expect(screen.queryByText("Aún no hay envíos de IMILE")).not.toBeInTheDocument();
  });

  it("si la API no trae el campo no pinta la tarjeta ni dice que la multa lo incluye", async () => {
    const anterior: Record<string, unknown> = { ...RESUMEN };
    delete anterior.vencidos_en_devolucion;
    responder({ data: anterior });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1" });
    await screen.findByTestId("indicador-pendientes");
    expect(screen.queryByTestId("indicador-vencidos-devolucion")).not.toBeInTheDocument();
    expect(screen.getByTestId("indicador-multa")).not.toHaveTextContent("Incluye los envíos en devolución");
  });

  it("si la API no trae el campo tampoco ofrece la pestaña ni pide un tipo que rechaza", async () => {
    const anterior: Record<string, unknown> = { ...RESUMEN };
    delete anterior.vencidos_en_devolucion;
    const vencido: Record<string, unknown> = { ...VENCIMIENTO, tipo: "VENCIDO" };
    for (const campo of ["por_devolver", "lote_id", "lote_numero"]) delete vencido[campo];
    responder({ data: anterior }, { "/api/v1/seguimiento/vencimientos": vencimientos([vencido]) });
    renderConConsulta(<Tablero />, { ruta: "/consola/imile?cuenta=c1&tab=vencidos-devolucion" });
    expect(await screen.findByRole("tab", { name: "Vencidos" })).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByRole("table", { name: "Envíos vencidos" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Vencidos en devolución" })).not.toBeInTheDocument();
    expect(JSON.stringify(GET.mock.calls)).not.toContain("VENCIDO_EN_DEVOLUCION");
  });
});

describe("Consola (enrutador con sesión)", () => {
  const ui = (
    <Routes>
      <Route path="/consola/*" element={<Consola />} />
      <Route path="/login" element={<p>pantalla de ingreso</p>} />
    </Routes>
  );

  it("sin sesión redirige a /login", async () => {
    getSession.mockResolvedValue({ data: { session: null } });
    renderConConsulta(ui, { ruta: "/consola" });
    expect(await screen.findByText("pantalla de ingreso")).toBeInTheDocument();
  });

  it("con sesión el índice abre el tablero IMILE", async () => {
    getSession.mockResolvedValue({ data: { session: { access_token: "t" } } });
    responder({ data: RESUMEN });
    renderConConsulta(ui, { ruta: "/consola" });
    expect(await screen.findByRole("heading", { name: "Tablero IMILE" })).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("indicador-pendientes")).toHaveTextContent("12"));
  });
});
