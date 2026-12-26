import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Pendientes from "./Pendientes";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTAS = [
  { id: "c1", nombre: "Aliado Uno" },
  { id: "c2", nombre: "Tienda Dos" },
];

function fila(id: string, extra: Record<string, unknown> = {}) {
  return {
    envio_id: id,
    guia_lucg: `LUCG-${id}`,
    referencia: `IM-${id}`,
    cuenta_id: "c1",
    cuenta_nombre: "Aliado Uno",
    estado_operativo: "ASIGNADO",
    estado_nombre: "Asignado",
    grupo_panel: "asignados",
    por_devolver: false,
    fecha_limite: "2026-12-25T04:59:00Z",
    nivel: "alerta",
    municipio: "APARTADÓ",
    repartidor: "Ana Ruiz",
    sin_asignar: false,
    ...extra,
  };
}

// El límite es 5 h después de `calculado_en`, a propósito lejos del reloj real.
const CALCULADO = "2026-12-24T23:59:00Z";
let lista: unknown;
function responder(filas: unknown[], total = filas.length) {
  lista = { data: { total, calculado_en: CALCULADO, filas } };
}

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}
const ubicacion = () => screen.getByTestId("ubicacion").textContent ?? "";

const ui = (
  <>
    <Ubicacion />
    <Routes>
      <Route path="/consola/operacion/pendientes" element={<Pendientes />} />
    </Routes>
  </>
);
const RUTA = "/consola/operacion/pendientes";
const pintar = (query = "") => renderConConsulta(ui, { ruta: `${RUTA}${query}` });

const consultas = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/operacion/pendientes");
const ultimaQuery = () => consultas().at(-1)![1].params.query;
const tabla = () => screen.findByRole("table", { name: "Pendientes" });

async function elegir(filtro: string, opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: filtro }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

beforeEach(() => {
  GET.mockReset();
  responder([fila("1")]);
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: CUENTAS };
    if (ruta === "/api/v1/operacion/pendientes") return lista;
    return { data: {} };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Pendientes", () => {
  it("abre en «Por atender», que no va en la URL ni en la consulta", async () => {
    pintar("?cuenta=c9");
    await tabla();
    expect(ubicacion()).toBe(`${RUTA}?cuenta=c9`);
    expect(ultimaQuery().plazo).toBeUndefined();
    expect(screen.getByRole("combobox", { name: "Plazo" })).toHaveTextContent("Por atender");
    expect(screen.getByText("Por atender: los vencidos y los que están por vencer sin asignar.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
  });

  it.each([
    ["Todos", "todos"],
    ["Vencidos", "vencidos"],
    ["Por vencer", "por_vencer"],
    ["Dentro del plazo", "dentro"],
    ["Sin plazo", "sin_plazo"],
    ["Vencidos en devolución", "vencidos_en_devolucion"],
  ])("«%s» va en la URL y en la consulta", async (opcion, valor) => {
    pintar();
    await tabla();
    await elegir("Plazo", opcion);
    expect(ubicacion()).toBe(`${RUTA}?plazo=${valor}`);
    await vi.waitFor(() => expect(ultimaQuery().plazo).toBe(valor));
    expect(screen.queryByText(/^Por atender: los vencidos/)).not.toBeInTheDocument();
    await elegir("Plazo", "Por atender");
    expect(ubicacion()).toBe(RUTA);
  });

  it("un valor desconocido de la URL no llega a la API", async () => {
    pintar("?plazo=BASURA&grupo=entregados&asignacion=otra");
    await tabla();
    const q = consultas()[0]![1].params.query;
    expect([q.plazo, q.grupo, q.asignacion]).toEqual([undefined, undefined, undefined]);
  });

  it("los filtros de la URL se combinan y sobreviven a recargar", async () => {
    pintar("?cuenta_id=c1&plazo=todos&grupo=en-ruta&asignacion=sin_asignar&posicion=50");
    await tabla();
    expect(consultas()[0]![1].params.query).toMatchObject({
      cuenta_id: "c1",
      plazo: "todos",
      grupo: "en-ruta",
      asignacion: "sin_asignar",
      posicion: 50,
    });
    expect(screen.getByRole("combobox", { name: "Estado" })).toHaveTextContent("En ruta");
    expect(screen.getByRole("combobox", { name: "Asignación" })).toHaveTextContent("Sin asignar");
  });

  it.each([
    ["Cuenta", "Tienda Dos", "cuenta_id=c2"],
    ["Estado", "Con novedades", "grupo=con-novedades"],
    ["Asignación", "Sin asignar", "asignacion=sin_asignar"],
    ["Plazo", "Vencidos", "plazo=vencidos"],
  ])("cambiar «%s» vuelve a la página 1", async (filtro, opcion, esperado) => {
    responder([fila("1")], 120);
    pintar("?posicion=50");
    await tabla();
    await elegir(filtro, opcion);
    expect(ubicacion()).toBe(`${RUTA}?${esperado}`);
    await vi.waitFor(() => expect(ultimaQuery().posicion).toBe(0));
  });

  it("«Limpiar filtros» vuelve a «Por atender» y conserva la cuenta de trabajo", async () => {
    pintar("?cuenta=c9&cuenta_id=c1&plazo=todos&grupo=en-ruta");
    await tabla();
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    expect(ubicacion()).toBe(`${RUTA}?cuenta=c9`);
  });

  it("muestra las seis columnas, con el tiempo contra la hora de la respuesta", async () => {
    responder([
      fila("1"),
      fila("2", { fecha_limite: null, nivel: null, repartidor: null, referencia: null }),
      fila("3", { por_devolver: true, estado_nombre: "Con novedad", grupo_panel: "con-novedades" }),
    ]);
    pintar("?cuenta=c9");
    const t = await tabla();
    expect(within(t).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Guía",
      "Cuenta",
      "Estado",
      "Plazo de entrega",
      "Municipio",
      "Repartidor",
    ]);
    const [, uno, dos, tres] = within(t).getAllByRole("row");
    expect(within(uno!).getByRole("link", { name: "LUCG-1" })).toHaveAttribute("href", "/consola/envios/1?cuenta=c9");
    expect(uno).toHaveTextContent("IM-1");
    expect(uno).toHaveTextContent("Por vencer");
    expect(uno).toHaveTextContent("Límite: 24 dic 2026, 23:59");
    expect(uno).toHaveTextContent("quedan 5 h");
    expect(uno).toHaveTextContent("Aliado Uno");
    expect(uno).toHaveTextContent("Asignado");
    expect(uno).not.toHaveTextContent("Por devolver");
    const celdas = within(dos!).getAllByRole("cell");
    expect(celdas[3]).toHaveTextContent(/^Sin plazo$/);
    expect(celdas[3]!.querySelector("[class*=estado-]")).toBeNull();
    expect(celdas[5]).toHaveTextContent(/^—$/);
    expect(within(tres!).getAllByRole("cell")[2]).toHaveTextContent("Con novedadPor devolver");
  });

  it("vacío en «Por atender» ofrece ver todos", async () => {
    responder([]);
    pintar();
    expect(await screen.findByText("Nada por atender")).toBeInTheDocument();
    expect(screen.getByText("No hay envíos vencidos ni por vencer sin asignar.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ver todos los pendientes" }));
    expect(ubicacion()).toBe(`${RUTA}?plazo=todos`);
  });

  it("vacío en «Todos» sin otros filtros", async () => {
    responder([]);
    pintar("?plazo=todos");
    expect(await screen.findByText("No hay envíos pendientes")).toBeInTheDocument();
  });

  it.each(["?grupo=en-ruta", "?plazo=todos&cuenta_id=c1", "?plazo=vencidos", "?asignacion=sin_asignar"])(
    "vacío con filtros (%s)",
    async (query) => {
      responder([]);
      pintar(query);
      expect(await screen.findByText("Ningún envío coincide")).toBeInTheDocument();
      expect(screen.getByText("Cambia o limpia los filtros.")).toBeInTheDocument();
    },
  );

  it("una página que quedó vacía lleva a la última con envíos", async () => {
    responder([], 10);
    pintar("?posicion=50");
    await vi.waitFor(() => expect(ubicacion()).toBe(RUTA));
  });

  it("con 403 muestra «Sin permiso»", async () => {
    lista = { data: undefined, error: { title: "ERROR" }, response: { status: 403 } };
    pintar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("si la carga falla muestra el error de los pendientes", async () => {
    lista = { data: undefined, error: { title: "ERROR" }, response: { status: 500 } };
    pintar();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos cargar los pendientes. Revisa la conexión y toca «Reintentar».",
    );
  });
});
