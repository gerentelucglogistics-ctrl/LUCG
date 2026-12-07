import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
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

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const RESUMEN = {
  calculado_en: "2026-12-07T15:00:00Z",
  ultima_entrega_importada: "2026-11-30T05:00:00Z",
  ultima_importacion_entregas: "2026-12-01T05:00:00Z",
  pendientes: 12,
  pendientes_por_rango: { "0-1": 12 },
  pendientes_sin_llegada: 0,
  vencidos: 3,
  entregados_tarde: 4,
  sin_plazo: 2,
  multa: { estado: "POR_CONFIRMAR", tipo: null, total: null, leyenda: "por confirmar: gerencia" },
  riesgo_perdido: null,
};

function responder(resumen: unknown) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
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
      data: { ...RESUMEN, ultima_entrega_importada: null, ultima_importacion_entregas: null, pendientes: 0, vencidos: 0, entregados_tarde: 0, sin_plazo: 0 },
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
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/cuentas" ? { data: [{ ...CUENTA, contrato_vigente: false }] } : { data: RESUMEN },
    );
    renderConConsulta(<Tablero />, { ruta: "/consola/imile" });
    expect(await screen.findByText("La cuenta no tiene contrato vigente")).toBeInTheDocument();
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
