import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import TarifaGeneral from "./TarifaGeneral";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const VACIA = {
  situacion: "SIN_GENERAL",
  envios_sin_tarifa: null,
  cuentas_que_la_usan: 2,
  fecha_minima: { fecha: "2027-01-01", razon: "PRIMERA" },
  vigente: null,
  historial: [],
};
const VALORES = { base: 12000, kilos_incluidos: null, kilo_adicional: 0, bulto_adicional: 0, devolucion: null };
const CON_TARIFA = {
  ...VACIA,
  situacion: "CON_TARIFA",
  vigente: {
    id: "g1",
    cuenta_id: null,
    servicio: "ULTIMA_MILLA",
    servicio_nombre: "Última milla",
    vigente_desde: "2027-01-01",
    vigente_hasta: null,
    estado: "VIGENTE",
    revision_actual: 1,
    valores: VALORES,
    excepciones: [],
  },
  historial: [
    { id: "g1", vigente_desde: "2027-01-01", vigente_hasta: null, estado: "VIGENTE", base: 12000, excepciones: 0, corregida_en: null },
  ],
};

let permisos: string[] = [];
let panel: () => unknown;

beforeEach(() => {
  GET.mockReset();
  permisos = ["tarifas.ver", "tarifas.editar"];
  panel = () => ({ data: CON_TARIFA });
  GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/yo" ? { data: { permisos } } : panel()));
});

function Destino() {
  return <p>{`en ${useLocation().pathname}`}</p>;
}

const montar = () =>
  renderConConsulta(
    <Routes>
      <Route path="/consola/tarifas/general" element={<TarifaGeneral />} />
      <Route path="*" element={<Destino />} />
    </Routes>,
    { ruta: "/consola/tarifas/general" },
  );

describe("«Tarifa general»", () => {
  it("muestra a quién se le cobra, los valores vigentes y el historial", async () => {
    montar();
    expect(screen.getByRole("heading", { level: 1, name: "Tarifa general" })).toBeInTheDocument();
    expect(screen.getByText(/No se aplica a los aliados\./)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { name: "Vigente desde el 1 ene 2027" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Historial" })).toBeInTheDocument();
    expect(screen.getAllByText("$ 12.000")).not.toHaveLength(0);
    expect(GET).toHaveBeenCalledWith("/api/v1/tarifas/general");
    expect(screen.queryByText(/Esta cuenta/)).not.toBeInTheDocument();
  });

  it("sin tarifa general muestra el vacío y «Nueva tarifa» va a su propia ruta", async () => {
    panel = () => ({ data: VACIA });
    montar();
    expect(await screen.findByText("Aún no hay tarifa general")).toBeInTheDocument();
    expect(screen.getByText(/los envíos de las cuentas sin tarifa propia quedan sin tarifa\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Nueva tarifa" }));
    expect(await screen.findByText("en /consola/tarifas/general/nueva")).toBeInTheDocument();
  });

  it("el coordinador no ve el botón", async () => {
    permisos = ["tarifas.ver"];
    montar();
    await screen.findByRole("heading", { name: "Historial" });
    expect(screen.queryByRole("button", { name: "Nueva tarifa" })).not.toBeInTheDocument();
  });

  it("con 403 muestra «Sin permiso»", async () => {
    panel = () => ({ error: { title: "NO_AUTORIZADO" }, response: { status: 403 } });
    montar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("un fallo de carga dice qué no cargó", async () => {
    panel = () => ({ error: { title: "ERROR_API" }, response: { status: 500 } });
    montar();
    expect(await screen.findByText(/No pudimos cargar la tarifa general\./)).toBeInTheDocument();
  });
});
