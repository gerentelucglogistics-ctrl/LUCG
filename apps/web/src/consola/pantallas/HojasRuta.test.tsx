import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { HojasRuta } from "./HojasRuta";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

function hoja(extra: Record<string, unknown> = {}) {
  return {
    id: "h1",
    numero: 12,
    fecha: "2026-12-12",
    estado: "EN_CURSO",
    repartidor_id: "r1",
    repartidor_nombre: "Ana Ruiz",
    vehiculo_id: "v1",
    vehiculo_placa: "ABC12D",
    capacidad: 40,
    salida_en: "2026-12-12T12:30:00Z",
    asignados: 18,
    recibidos: 15,
    ...extra,
  };
}

let permisos: string[] = [];

let sinCerrar: unknown = { data: [] };

function responder(lista: () => unknown = () => ({ data: [hoja()] })) {
  GET.mockImplementation(async (ruta: string, opciones?: { params?: { query?: { sin_cerrar?: boolean } } }) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/hojas-ruta" && opciones?.params?.query?.sin_cerrar) return sinCerrar;
    if (ruta === "/api/v1/hojas-ruta") return lista();
    if (ruta === "/api/v1/repartidores") return { data: [{ id: "r1", nombre: "Ana Ruiz", activo: true }] };
    if (ruta === "/api/v1/vehiculos") return { data: [] };
    return { data: {} };
  });
}

const fechasPedidas = () =>
  GET.mock.calls
    .filter((c) => c[0] === "/api/v1/hojas-ruta" && !c[1].params.query.sin_cerrar)
    .map((c) => c[1].params.query.fecha);

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{l.pathname + l.search}</output>;
}

function abrir(ruta = "/consola/rutas/hojas") {
  return renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/rutas/hojas" element={<HojasRuta />} />
        <Route path="/consola/rutas/hojas/:id" element={<p>Detalle de la hoja</p>} />
      </Routes>
      <Ubicacion />
    </>,
    { ruta },
  );
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = [];
  sinCerrar = { data: [] };
  // 22:00 del 12 de diciembre en Bogotá: ya es 13 en UTC.
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-13T03:00:00Z"));
  act(() => onlineManager.setOnline(true));
});

afterEach(() => {
  vi.useRealTimers();
  act(() => onlineManager.setOnline(true));
});

describe("HojasRuta", () => {
  it("sin ?fecha= pide las hojas de hoy en Bogotá y cambiar la fecha actualiza la URL y la consulta", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Hojas de ruta" });
    expect(fechasPedidas()).toEqual(["2026-12-12"]);
    expect(screen.getByLabelText("Fecha")).toHaveValue("2026-12-12");

    fireEvent.change(screen.getByLabelText("Fecha"), { target: { value: "2026-12-14" } });
    await waitFor(() => expect(fechasPedidas()).toContain("2026-12-14"));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/rutas/hojas?fecha=2026-12-14");
  });

  it("cada fila muestra número, repartidor, placa, estado en texto, conteos y salida en Bogotá, con enlace al detalle", async () => {
    responder(() => ({ data: [hoja(), hoja({ id: "h2", numero: 13, estado: "ABIERTA", salida_en: null, asignados: 4, recibidos: 0 })] }));
    abrir("/consola/rutas/hojas?fecha=2026-12-12&cuenta=imile");
    const tabla = await screen.findByRole("table", { name: "Hojas de ruta" });
    const [, primera, segunda] = within(tabla).getAllByRole("row");
    const celdas = within(primera!).getAllByRole("cell").map((c) => c.textContent);
    expect(celdas).toEqual(["Hoja 12", "Ana Ruiz", "ABC12D", "En curso", "18", "15", "12 dic 2026, 07:30"]);
    expect(within(segunda!).getByText("Abierta")).toBeInTheDocument();
    expect(within(segunda!).getByText("—")).toBeInTheDocument();
    expect(within(tabla).getByRole("link", { name: "Hoja 12" })).toHaveAttribute("href", "/consola/rutas/hojas/h1?cuenta=imile");
  });

  it("«Nueva hoja» solo aparece con hojas_ruta.crear y al crear navega al detalle", async () => {
    responder();
    const { unmount } = abrir();
    await screen.findByRole("table", { name: "Hojas de ruta" });
    expect(screen.queryByRole("button", { name: "Nueva hoja" })).not.toBeInTheDocument();
    unmount();

    permisos = ["hojas_ruta.crear"];
    POST.mockResolvedValue({ data: { id: "h9", numero: 14, avisos: [] }, response: new Response() });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Nueva hoja" }));
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByLabelText("Fecha")).toHaveValue("2026-12-12");
    await waitFor(() => expect(within(dialogo).getByRole("combobox", { name: "Repartidor" })).toBeEnabled());
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Repartidor" }));
    await userEvent.click(await screen.findByRole("option", { name: "Ana Ruiz" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Crear hoja" }));

    expect(await screen.findByText("Detalle de la hoja")).toBeInTheDocument();
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/rutas/hojas/h9");
  });

  it("sin hojas muestra el vacío con instrucción", async () => {
    responder(() => ({ data: [] }));
    abrir();
    expect(await screen.findByText("No hay hojas de ruta para esta fecha")).toBeInTheDocument();
  });

  it("un error muestra «Reintentar» y vuelve a pedir", async () => {
    let fallar = true;
    responder(() =>
      fallar ? { data: undefined, error: { title: "ERROR" }, response: new Response(null, { status: 500 }) } : { data: [hoja()] },
    );
    abrir();
    const reintentar = await screen.findByRole("button", { name: "Reintentar" });
    fallar = false;
    await userEvent.click(reintentar);
    expect(await screen.findByRole("table", { name: "Hojas de ruta" })).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder();
    abrir();
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});

describe("Recaudo en poder por hoja (D-16, D-24)", () => {
  it("muestra la columna numérica en pesos, también con $ 0", async () => {
    responder(() => ({
      data: [hoja({ recaudo_en_poder: "70000.00" }), hoja({ id: "h2", numero: 13, recaudo_en_poder: "0" })],
    }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Hojas de ruta" });
    expect(within(tabla).getByRole("columnheader", { name: "Recaudo en poder" })).toBeInTheDocument();
    expect(within(tabla).getByText("$ 70.000")).toBeInTheDocument();
    expect(within(tabla).getByText("$ 0")).toBeInTheDocument();
  });

  it("si todas las hojas vienen en null no muestra la columna", async () => {
    responder(() => ({ data: [hoja({ recaudo_en_poder: null }), hoja({ id: "h2", numero: 13, recaudo_en_poder: null })] }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Hojas de ruta" });
    expect(within(tabla).queryByRole("columnheader", { name: "Recaudo en poder" })).not.toBeInTheDocument();
  });

  it("sin el campo (respuesta sin permiso) tampoco la muestra", async () => {
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Hojas de ruta" });
    expect(within(tabla).queryByRole("columnheader", { name: "Recaudo en poder" })).not.toBeInTheDocument();
  });
});

describe("Hojas sin cerrar de días anteriores (Pitfall 5)", () => {
  it("avisa las hojas EN_CURSO de días anteriores con enlace a cada una", async () => {
    sinCerrar = { data: [hoja({ id: "h9", numero: 4, fecha: "2026-12-11" })] };
    responder();
    abrir();
    expect(await screen.findByText("Hojas sin cerrar de días anteriores")).toBeInTheDocument();
    const enlace = screen.getByRole("link", { name: "Hoja 4 · Ana Ruiz · 11 dic 2026" });
    expect(enlace).toHaveAttribute("href", "/consola/rutas/hojas/h9");
    const pedido = GET.mock.calls.find((c) => c[0] === "/api/v1/hojas-ruta" && c[1].params.query.sin_cerrar);
    expect(pedido?.[1].params.query).toEqual({ sin_cerrar: true });
  });

  it("sin hojas sin cerrar no aparece el aviso", async () => {
    responder();
    abrir();
    await screen.findAllByRole("link", { name: "Hoja 12" });
    expect(screen.queryByText("Hojas sin cerrar de días anteriores")).not.toBeInTheDocument();
  });
});
