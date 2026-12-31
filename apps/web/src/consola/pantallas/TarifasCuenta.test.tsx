import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import TarifasCuenta from "./TarifasCuenta";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const VALORES = { base: 8000, kilos_incluidos: 5, kilo_adicional: 500, bulto_adicional: 2000, devolucion: null };
const TURBO = {
  base: 9500,
  kilos_incluidos: null,
  kilo_adicional: 0,
  bulto_adicional: 0,
  devolucion: 4000,
  municipio_codigo: "05837",
  municipio: "Turbo",
  zona_id: null,
  zona: null,
};
const VIGENTE = {
  id: "t1",
  cuenta_id: "c1",
  servicio: "ULTIMA_MILLA",
  servicio_nombre: "Última milla",
  vigente_desde: "2027-01-01",
  vigente_hasta: null,
  estado: "VIGENTE",
  revision_actual: 1,
  valores: VALORES,
  excepciones: [TURBO],
};
const HISTORIAL = [
  { id: "t2", vigente_desde: "2027-04-01", vigente_hasta: null, estado: "PROGRAMADA", base: 9000, excepciones: 0, corregida_en: null },
  { id: "t1", vigente_desde: "2027-01-01", vigente_hasta: "2027-03-31", estado: "VIGENTE", base: 8000, excepciones: 1, corregida_en: "2027-01-03T15:00:00Z" },
];
const PANEL = {
  situacion: "CON_TARIFA",
  envios_sin_tarifa: 0,
  cuentas_que_la_usan: null,
  fecha_minima: { fecha: "2027-04-02", razon: "CON_PROGRAMADA" },
  vigente: VIGENTE,
  historial: HISTORIAL,
};
const SIN_TARIFAS = { ...PANEL, situacion: "ALIADO_SIN_TARIFA", vigente: null, historial: [] };

let permisos: string[] = [];
let panel: () => unknown;

beforeEach(() => {
  GET.mockReset();
  permisos = ["tarifas.ver", "tarifas.editar"];
  panel = () => ({ data: PANEL });
  GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/yo" ? { data: { permisos } } : panel()));
});
afterEach(() => act(() => onlineManager.setOnline(true)));

function Destino() {
  const { pathname, search } = useLocation();
  return <p>{`en ${pathname}${search}`}</p>;
}

const montar = (ruta = "/consola/cuentas/c1?pestana=tarifas") =>
  renderConConsulta(
    <Routes>
      <Route path="/consola/cuentas/:id" element={<TarifasCuenta cuentaId="c1" />} />
      <Route path="*" element={<Destino />} />
    </Routes>,
    { ruta },
  );

/** `Tabla` pinta además las tarjetas del teléfono: aquí se lee la tabla. */
const tabla = (nombre: string) => screen.findByRole("table", { name: nombre });

describe("pestaña «Tarifas»: valores vigentes e historial", () => {
  it("muestra la vigente con «Todos los destinos» primero y las excepciones después", async () => {
    montar();
    const valores = await tabla("Valores de la tarifa");
    expect(screen.getByRole("heading", { name: "Vigente desde el 1 ene 2027" })).toBeInTheDocument();
    expect(screen.getByText("Última milla")).toBeInTheDocument();
    const filas = within(valores).getAllByRole("row").slice(1);
    expect(filas[0]).toHaveTextContent("Todos los destinos");
    expect(filas[0]).toHaveTextContent("$ 8.000");
    expect(filas[0]).toHaveTextContent("5 kg");
    expect(filas[0]).toHaveTextContent("No se cobra");
    expect(filas[1]).toHaveTextContent("Turbo");
    expect(filas[1]).toHaveTextContent("El peso no cambia el precio");
    expect(screen.getByText("Valores en pesos, antes de impuestos.")).toBeInTheDocument();
    expect(screen.getByText("Un destino con excepción usa solo los valores de su fila.")).toBeInTheDocument();
  });

  it("un destino con nombre largo parte línea dentro de su celda", async () => {
    const municipio = "San Pedro de ".repeat(8).trim();
    panel = () => ({ data: { ...PANEL, vigente: { ...VIGENTE, excepciones: [{ ...TURBO, municipio }] } } });
    montar();
    expect(within(await tabla("Valores de la tarifa")).getByText(municipio)).toHaveClass("wrap-anywhere");
  });

  it("sin excepciones la tabla tiene una fila y no explica cómo se aplican", async () => {
    panel = () => ({ data: { ...PANEL, vigente: { ...VIGENTE, excepciones: [] } } });
    montar();
    const valores = await tabla("Valores de la tarifa");
    expect(within(valores).getAllByRole("row")).toHaveLength(2);
    expect(screen.queryByText(/Un destino con excepción/)).not.toBeInTheDocument();
  });

  it("el historial respeta el orden de la API y cada fila abre su detalle", async () => {
    montar("/consola/cuentas/c1?pestana=tarifas&cuenta=c9");
    const historial = await tabla("Historial");
    const [programada, vigente] = within(historial).getAllByRole("row").slice(1);
    expect(programada).toHaveTextContent("Programada");
    expect(programada).toHaveTextContent("Sin fecha de cierre");
    expect(programada).toHaveTextContent("No");
    expect(vigente).toHaveTextContent("31 mar 2027");
    expect(vigente).toHaveTextContent("Sí, 3 ene 2027");
    const enlace = within(vigente!).getByRole("link", { name: "Ver tarifa desde el 1 ene 2027" });
    expect(enlace).toHaveAttribute("href", "/consola/tarifas/t1?cuenta=c9");
    await userEvent.click(vigente!);
    expect(await screen.findByText("en /consola/tarifas/t1?cuenta=c9")).toBeInTheDocument();
  });

  it("con una programada y ninguna vigente sale el aviso y el historial, sin valores vigentes", async () => {
    panel = () => ({ data: { ...PANEL, situacion: "ALIADO_SIN_TARIFA", vigente: null, historial: [HISTORIAL[0]] } });
    montar();
    expect(await screen.findByText(/Este aliado no tiene tarifa\./)).toBeInTheDocument();
    expect(await tabla("Historial")).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Valores de la tarifa" })).not.toBeInTheDocument();
  });
});

describe("pestaña «Tarifas»: situación de la cuenta", () => {
  it("con tarifa vigente no hay aviso ni línea de envíos sin tarifa", async () => {
    montar();
    await tabla("Historial");
    expect(screen.queryByText(/no tiene tarifa/)).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ver precios por resolver" })).not.toBeInTheDocument();
  });

  it.each([
    ["ALIADO_SIN_TARIFA", "Este aliado no tiene tarifa. Sus envíos quedan sin tarifa hasta que se cargue una."],
    ["USA_GENERAL", "Esta cuenta no tiene tarifa propia: se le cobra la tarifa general."],
    ["SIN_GENERAL", "Esta cuenta no tiene tarifa propia y no hay tarifa general. Sus envíos quedan sin tarifa."],
  ])("%s muestra su aviso", async (situacion, texto) => {
    panel = () => ({ data: { ...SIN_TARIFAS, situacion } });
    montar();
    expect(await screen.findByText(texto)).toBeInTheDocument();
    const enlace = screen.queryByRole("link", { name: "Ver tarifa general" });
    if (situacion === "USA_GENERAL") expect(enlace).toHaveAttribute("href", "/consola/tarifas/general");
    else expect(enlace).not.toBeInTheDocument();
  });

  it.each([
    [1, "1 envío sin tarifa"],
    [12, "12 envíos sin tarifa"],
  ])("con %i envíos sin tarifa enlaza los precios por resolver de la cuenta", async (envios_sin_tarifa, texto) => {
    panel = () => ({ data: { ...PANEL, envios_sin_tarifa } });
    montar();
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver precios por resolver" })).toHaveAttribute(
      "href",
      "/consola/reportes/precios?cuenta_id=c1",
    );
  });
});

describe("pestaña «Tarifas»: permisos y estados", () => {
  it("con tarifas.editar «Nueva tarifa» abre el formulario de la cuenta", async () => {
    panel = () => ({ data: SIN_TARIFAS });
    montar();
    expect(await screen.findByText("Sin tarifas")).toBeInTheDocument();
    expect(await screen.findByText("Crea la primera con «Nueva tarifa».")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Nueva tarifa" }));
    expect(await screen.findByText("en /consola/cuentas/c1/tarifas/nueva")).toBeInTheDocument();
  });

  it("sin tarifas.editar no hay botón y el vacío dice quién la carga", async () => {
    permisos = ["tarifas.ver"];
    panel = () => ({ data: SIN_TARIFAS });
    montar();
    expect(await screen.findByText("La carga un superadministrador.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Nueva tarifa" })).not.toBeInTheDocument();
  });

  it("mientras carga muestra el esqueleto y ningún monto", () => {
    panel = () => new Promise(() => {});
    montar();
    expect(screen.getByText("Cargando…")).toBeInTheDocument();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("sin datos ofrece «Reintentar»", async () => {
    panel = () => ({ error: { title: "ERROR_API" }, response: { status: 500 } });
    montar();
    expect(await screen.findByText(/No pudimos cargar las tarifas\./)).toBeInTheDocument();
    panel = () => ({ data: PANEL });
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await tabla("Historial")).toBeInTheDocument();
  });

  it("un refresco que falla deja los datos y agrega el aviso", async () => {
    const { cliente } = montar();
    await tabla("Historial");
    panel = () => ({ error: { title: "ERROR_API" }, response: { status: 500 } });
    await act(() => cliente.refetchQueries());
    expect(await screen.findByText(/No pudimos actualizar las tarifas\./)).toBeInTheDocument();
    expect(screen.getAllByText("$ 9.500")).not.toHaveLength(0);
  });

  it("sin conexión «Nueva tarifa» queda deshabilitado", async () => {
    montar();
    await tabla("Historial");
    const nueva = await screen.findByRole("button", { name: "Nueva tarifa" });
    act(() => onlineManager.setOnline(false));
    expect(nueva).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});
