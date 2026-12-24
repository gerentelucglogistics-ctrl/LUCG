import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { periodoPorDefecto } from "../lib/consultas";
import { renderConConsulta } from "../lib/prueba";
import Liquidacion from "./Liquidacion";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));
const descargar = vi.fn();
vi.mock("../lib/descargar", () => ({ descargar: (...a: unknown[]) => descargar(...a) }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const ANA = {
  repartidor_id: "r1",
  nombre: "Ana Pérez",
  entregas_liquidadas: 30,
  valor_bruto: "105000.00",
  entregas_sin_tarifa: 2,
  entregas_por_generar: 0,
  de_periodo_anterior: 1,
  reversos: 0,
  sin_documento: false,
};
const LUIS = { ...ANA, repartidor_id: "r2", nombre: "Luis Gómez", entregas_liquidadas: 5, valor_bruto: "17500.00", sin_documento: true };
const conteo = (entregas: number, das = 1) => ({ das, entregas });
const RESUMEN = {
  periodo: "2026-11",
  estado: "ABIERTO",
  por_repartidor: [ANA, LUIS],
  no_liquidables: conteo(3),
  pendientes: conteo(4, 2),
  no_entregados: conteo(0, 0),
  repartidores_sin_documento: 1,
  descuentos: { DESCUENTO_FALTANTE: "0", MULTA_RETRASO: "0", PERDIDO: "0", leyenda: "por aprobar: gerencia" },
  inconsistentes: 0,
  calculado_en: "2026-12-07T15:00:00Z",
  cerrado_en: null,
  cerrado_por: null,
  huella: null,
};
const CARGO = {
  id: "k1",
  cuenta_id: "c1",
  envio_id: "e1",
  evento_entrega_id: "ev1",
  concepto: "PAGO_ENTREGA",
  repartidor_id: "r1",
  tarifa_id: "t1",
  cantidad: 1,
  valor_unitario: "3500.00",
  valor: "3500.00",
  fecha_entrega: "2026-11-10",
  semana_iso: "2026-W46",
  municipio_codigo: "05837",
  periodo_entrega: "2026-11",
  periodo: "2026-11",
  version: 1,
  revierte_cargo_id: null,
  de_periodo_anterior: false,
};
const abierto = (periodo: string) => ({ periodo, estado: "ABIERTO", cerrado_en: null, cerrado_por: null, huella: null });
const cerrado = (periodo: string) => ({
  periodo,
  estado: "CERRADO",
  cerrado_en: "2026-12-07T16:00:00Z",
  cerrado_por: "u1",
  huella: "d".repeat(64),
});

let datos: { periodos: unknown; resumen: unknown };
let cuentas: () => Promise<unknown>;

beforeEach(() => {
  GET.mockReset();
  descargar.mockReset();
  descargar.mockResolvedValue(undefined);
  datos = { periodos: [cerrado("2026-10"), abierto("2026-11")], resumen: RESUMEN };
  cuentas = async () => ({ data: [CUENTA] });
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return cuentas();
    if (ruta === "/api/v1/catalogos/municipios") return { data: [{ codigo: "05837", nombre: "Turbo", activo: true }] };
    if (ruta === "/api/v1/liquidacion/periodos") return { data: datos.periodos };
    if (ruta === "/api/v1/liquidacion/periodos/{periodo}/resumen") return { data: datos.resumen };
    if (ruta === "/api/v1/liquidacion/periodos/{periodo}/cargos") {
      return { data: { total: 1, posicion: 0, limite: 50, items: [CARGO] } };
    }
    return { data: {} };
  });
});
afterEach(() => {
  vi.useRealTimers();
  act(() => onlineManager.setOnline(true));
});

function Ubicacion() {
  return <span data-testid="ubicacion">{useLocation().pathname}</span>;
}

function renderLiquidacion(ruta: string) {
  return renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/liquidacion" element={<Liquidacion />} />
        <Route path="/consola/liquidacion/:periodo" element={<Liquidacion />} />
      </Routes>
      <Ubicacion />
    </>,
    { ruta },
  );
}

describe("periodoPorDefecto", () => {
  const a = (periodo: string) => ({ periodo, estado: "ABIERTO" as const });
  const c = (periodo: string) => ({ periodo, estado: "CERRADO" as const });
  it("elige el abierto más reciente o más antiguo y, sin abiertos, el más reciente", () => {
    const lista = [c("2026-09"), a("2026-12"), a("2026-11")];
    expect(periodoPorDefecto(lista, "abierto-mas-reciente")).toBe("2026-12");
    expect(periodoPorDefecto(lista, "abierto-mas-antiguo")).toBe("2026-11");
    expect(periodoPorDefecto([c("2026-10"), c("2026-11")], "abierto-mas-antiguo")).toBe("2026-11");
    expect(periodoPorDefecto([], "abierto-mas-reciente")).toBeUndefined();
  });
});

describe("Liquidación sin periodo en la URL", () => {
  it("va al periodo ABIERTO más reciente", async () => {
    datos.periodos = [cerrado("2026-10"), abierto("2026-11"), abierto("2026-12")];
    renderLiquidacion("/consola/liquidacion?cuenta=c1");
    await waitFor(() => expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/liquidacion/2026-12"));
  });

  it("con todos cerrados va al más reciente, en solo lectura con «Cerrado el …» y la huella", async () => {
    datos.periodos = [cerrado("2026-10"), cerrado("2026-11")];
    datos.resumen = { ...RESUMEN, estado: "CERRADO", cerrado_en: "2026-12-07T16:00:00Z", huella: "d".repeat(64) };
    renderLiquidacion("/consola/liquidacion?cuenta=c1");
    expect(await screen.findByText(/Cerrado el 2026-12-07 11:00/)).toBeInTheDocument();
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/liquidacion/2026-11");
    expect(screen.getByText("d".repeat(64))).toBeInTheDocument();
    expect(screen.queryByText(/Borrador/)).toBeNull();
  });

  it("sin periodos muestra el estado vacío con instrucción y no redirige", async () => {
    datos.periodos = [];
    renderLiquidacion("/consola/liquidacion");
    expect(
      await screen.findByText("Aún no hay periodos de liquidación. Se crean al importar entregas."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("ubicacion")).toHaveTextContent(/^\/consola\/liquidacion$/);
  });
});

describe("Liquidación de un periodo", () => {
  it("muestra el resumen por repartidor con montos de la API, Borrador y la nota de ADR-018", async () => {
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    expect(await screen.findByRole("heading", { name: /Liquidación · noviembre de 2026/ })).toBeInTheDocument();
    await screen.findAllByText("Ana Pérez");
    expect(screen.getAllByText("$ 105.000").length).toBeGreaterThan(0);
    expect(screen.getAllByText("$ 17.500").length).toBeGreaterThan(0);
    expect(screen.getAllByText("sin documento").length).toBeGreaterThan(0);
    expect(screen.getByText(/Borrador/)).toBeInTheDocument();
    expect(screen.getByText(/mes de entrega y la liquidación, por periodo de destino/)).toBeInTheDocument();
    expect(screen.getByText("4 entregas no se liquidan porque su DA no tiene equivalencia confirmada.")).toBeInTheDocument();
    expect(screen.getByText("Descuentos: por aprobar: gerencia.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir al cierre del mes" })).toHaveAttribute(
      "href",
      "/consola/imile/cierre/2026-11?cuenta=c1",
    );
    expect(GET).toHaveBeenCalledWith("/api/v1/liquidacion/periodos/{periodo}/resumen", {
      params: { path: { periodo: "2026-11" }, query: { cuenta_id: "c1" } },
    });
  });

  it("el selector de periodo cambia la ruta", async () => {
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getByRole("combobox", { name: "Periodo" }));
    await userEvent.click(await screen.findByRole("option", { name: "octubre de 2026 (cerrado)" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/liquidacion/2026-10"));
  });

  it("clic en un repartidor abre el detalle de cargos paginado", async () => {
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getAllByRole("button", { name: "Ana Pérez" })[0]!);
    const detalle = await screen.findByRole("region", { name: "Detalle de Ana Pérez" });
    expect((await within(detalle).findAllByText("Pago por entrega")).length).toBeGreaterThan(0);
    expect(within(detalle).getAllByText("Turbo").length).toBeGreaterThan(0);
    expect(within(detalle).getByText("1–1 de 1")).toBeInTheDocument();
    expect(GET).toHaveBeenCalledWith("/api/v1/liquidacion/periodos/{periodo}/cargos", {
      params: { path: { periodo: "2026-11" }, query: { repartidor_id: "r1", cuenta_id: "c1", posicion: 0, limite: 50 } },
    });
  });

  it("con entregas por generar dice «Generando cargos…» y vuelve a pedir el resumen cada 5 s", async () => {
    datos.resumen = { ...RESUMEN, por_repartidor: [{ ...ANA, entregas_por_generar: 3 }] };
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    expect(await screen.findByText(/Generando cargos…/)).toBeInTheDocument();
    const pedidos = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/liquidacion/periodos/{periodo}/resumen").length;
    const antes = pedidos();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100);
    });
    expect(pedidos()).toBeGreaterThan(antes);
    // La espera crece (5 s, 7,5 s…): 5 s después de la segunda lectura todavía no hay una tercera.
    const segunda = pedidos();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5100);
    });
    expect(pedidos()).toBe(segunda);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3000);
    });
    expect(pedidos()).toBeGreaterThan(segunda);
  });

  it("descarga el exportable .xlsx y .csv con -borrador y se deshabilita sin conexión", async () => {
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getByRole("button", { name: "Descargar .xlsx" }));
    expect(descargar).toHaveBeenLastCalledWith(expect.anything(), "liquidacion-2026-11-borrador.xlsx");
    await userEvent.click(screen.getByRole("button", { name: "Descargar .csv" }));
    expect(descargar).toHaveBeenLastCalledWith(expect.anything(), "liquidacion-2026-11-borrador.csv");
    expect(GET).toHaveBeenCalledWith("/api/v1/liquidacion/periodos/{periodo}/exportable.csv", {
      params: { path: { periodo: "2026-11" } },
      parseAs: "blob",
    });
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("La descarga no está disponible sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descargar .xlsx" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Descargar .csv" })).toBeDisabled();
  });

  it("un periodo sin entregas muestra la instrucción", async () => {
    datos.resumen = { ...RESUMEN, por_repartidor: [], no_liquidables: conteo(0, 0), pendientes: conteo(0, 0) };
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    expect(await screen.findByText("No hay entregas para liquidar en noviembre de 2026")).toBeInTheDocument();
    expect(screen.getByText("Importa el archivo de entregas del mes para calcular la liquidación.")).toBeInTheDocument();
  });

  it("un error de la API ofrece reintentar", async () => {
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
      if (ruta === "/api/v1/liquidacion/periodos") return { data: datos.periodos };
      return { error: { title: "X" }, response: { status: 500 } };
    });
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1");
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });
});

describe("Liquidación sin cuenta resuelta (3.5.1)", () => {
  const RUTA_RESUMEN = "/api/v1/liquidacion/periodos/{periodo}/resumen";
  const resumenes = () => GET.mock.calls.filter(([ruta]) => ruta === RUTA_RESUMEN);

  it("mientras carga la lista no pide el total de todas las cuentas; después pide el de la elegida", async () => {
    let soltar: (v: unknown) => void = () => {};
    cuentas = () => new Promise((r) => (soltar = r));
    renderLiquidacion("/consola/liquidacion/2026-11?cuenta=c1&repartidor=r1");
    await waitFor(() => expect(GET.mock.calls.some(([ruta]) => ruta === "/api/v1/cuentas")).toBe(true));
    expect(resumenes()).toHaveLength(0);
    act(() => soltar({ data: [CUENTA] }));
    expect((await screen.findAllByRole("button", { name: "Ana Pérez" })).length).toBeGreaterThan(0);
    const pedidas = GET.mock.calls.filter(([ruta]) => String(ruta).startsWith("/api/v1/liquidacion/periodos/{periodo}/"));
    expect(pedidas.length).toBeGreaterThan(0);
    for (const [, opciones] of pedidas) expect(opciones.params.query.cuenta_id).toBe("c1");
  });

  it("sin cuentas aliadas activas lo dice y no muestra importes", async () => {
    cuentas = async () => ({ data: [] });
    renderLiquidacion("/consola/liquidacion/2026-11");
    expect(await screen.findByText("No hay cuentas aliadas activas")).toBeInTheDocument();
    // El exportable es de todas las cuentas: se puede bajar igual.
    expect(screen.getByRole("button", { name: "Descargar .xlsx" })).toBeEnabled();
    expect(resumenes()).toHaveLength(0);
  });
});
