import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Pqrs from "./Pqrs";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTAS = [{ id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" }];

const fila = (extra: Record<string, unknown> = {}) => ({
  id: "p1",
  numero: 7,
  clase: "RECLAMO",
  estado: "ABIERTA",
  envio: { id: "e1", guia_lucg: "LUCG-000123" },
  cuenta_id: "c1",
  cuenta_nombre: "Tienda Uno",
  recibida_en: "2026-12-28",
  plazo: { vence_en: "2027-01-19", nivel: "alerta", habiles: 3, resultado: null },
  responsable_nombre: "Coordinadora Prueba",
  responde_aliado: false,
  ...extra,
});

let permisos: string[] = [];

function responder(items: unknown[], lista?: unknown) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "u1", permisos } };
    if (ruta === "/api/v1/cuentas") return { data: CUENTAS };
    if (ruta === "/api/v1/pqr") return lista ?? { data: { total: items.length, filas: items } };
    return { data: {} };
  });
}

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}
const ubicacion = () => screen.getByTestId("ubicacion").textContent ?? "";

const montar = (ruta = "/consola/pqr?cuenta=c9") =>
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/pqr" element={<Pqrs />} />
        <Route path="/consola/pqr/nueva" element={<p>Formulario de registro</p>} />
        <Route path="/consola/pqr/:id" element={<p>Ficha de la PQR</p>} />
      </Routes>
    </>,
    { ruta },
  );

const consultas = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/pqr");
const ultimaQuery = () => consultas().at(-1)![1].params.query;
const tabla = () => screen.findByRole("table", { name: "PQR" });

async function elegir(filtro: string, opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: filtro }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

beforeEach(() => {
  GET.mockReset();
  permisos = ["pqr.ver", "pqr.gestionar"];
});

describe("Lista de PQR", () => {
  it("muestra las ocho columnas con el plazo, sin el nombre de quien la presenta", async () => {
    responder([fila(), fila({ id: "p2", numero: 8, envio: null, cuenta_nombre: null, responsable_nombre: null })]);
    montar();
    const t = await tabla();
    expect(within(t).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Número",
      "Clase",
      "Envío",
      "Cuenta",
      "Recibida",
      "Plazo de respuesta",
      "Responsable",
      "Estado",
    ]);
    const [, primera, segunda] = within(t).getAllByRole("row");
    for (const texto of ["7", "Reclamo", "LUCG-000123", "Tienda Uno", "28 dic 2026", "Por vencer", "Abierta"]) {
      expect(within(primera!).getByText(texto)).toBeInTheDocument();
    }
    expect(within(primera!).getByText("quedan 3 días hábiles")).toBeInTheDocument();
    expect(within(primera!).getByText("Límite: 19 ene 2027")).toBeInTheDocument();
    expect(within(segunda!).getByText("Sin cuenta")).toBeInTheDocument();
    expect(within(segunda!).getAllByText("—")).toHaveLength(2);
    // Ocho columnas no caben a 1024 px: se desplaza la tabla, no la página.
    expect(screen.getByRole("region", { name: "PQR" })).toContainElement(t);
  });

  it("abre en «Sin cerrar» y no manda los demás filtros", async () => {
    responder([fila()]);
    montar();
    await tabla();
    expect(ultimaQuery()).toMatchObject({ estado: "sin_cerrar", posicion: 0 });
    for (const clave of ["plazo", "clase", "cuenta_id", "sin_cuenta", "envio_id"]) {
      expect(ultimaQuery()[clave]).toBeUndefined();
    }
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
  });

  it("los filtros van a la URL y a la API", async () => {
    responder([fila()]);
    montar("/consola/pqr?cuenta=c9&posicion=50");
    await tabla();
    await elegir("Estado", "Cerradas");
    await elegir("Plazo", "Vencidas");
    await elegir("Clase", "Queja");
    await elegir("Cuenta", "Tienda Uno");
    for (const parte of ["cuenta=c9", "estado=cerradas", "plazo=vencidas", "clase=QUEJA", "cuenta_id=c1"]) {
      expect(ubicacion()).toContain(parte);
    }
    expect(ubicacion()).not.toContain("posicion");
    await vi.waitFor(() =>
      expect(ultimaQuery()).toMatchObject({ estado: "cerradas", plazo: "vencidas", clase: "QUEJA", cuenta_id: "c1" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    expect(ubicacion()).toBe("/consola/pqr?cuenta=c9");
  });

  it("«Sin cuenta» manda sin_cuenta y no cuenta_id, también si la URL trae los dos", async () => {
    responder([fila()]);
    montar("/consola/pqr?cuenta_id=c1");
    await tabla();
    await elegir("Cuenta", "Sin cuenta");
    expect(ubicacion()).toBe("/consola/pqr?sin_cuenta=true");
    await vi.waitFor(() => expect(ultimaQuery().sin_cuenta).toBe(true));
    expect(ultimaQuery().cuenta_id).toBeUndefined();
  });

  it("una URL con las dos manda solo sin_cuenta, y los valores desconocidos no llegan a la API", async () => {
    responder([fila()]);
    montar("/consola/pqr?sin_cuenta=true&cuenta_id=c1&estado=x&plazo=x&clase=x");
    await tabla();
    expect(ultimaQuery()).toMatchObject({ sin_cuenta: true, estado: "sin_cerrar" });
    for (const clave of ["cuenta_id", "plazo", "clase"]) expect(ultimaQuery()[clave]).toBeUndefined();
  });

  it("con el envío en la URL lo dice y «Ver todas» lo quita", async () => {
    responder([fila()]);
    montar("/consola/pqr?cuenta=c9&envio=e1");
    await tabla();
    expect(ultimaQuery()).toMatchObject({ envio_id: "e1" });
    expect(screen.getByText("Solo las PQR de un envío.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ver todas" }));
    expect(ubicacion()).toBe("/consola/pqr?cuenta=c9");
    expect(screen.queryByText("Solo las PQR de un envío.")).not.toBeInTheDocument();
  });

  it("la fila abre el detalle conservando la cuenta de trabajo", async () => {
    responder([fila()]);
    montar();
    await userEvent.click(within(await tabla()).getByText("7"));
    expect(await screen.findByText("Ficha de la PQR")).toBeInTheDocument();
    expect(ubicacion()).toBe("/consola/pqr/p1?cuenta=c9");
  });

  it("«Registrar PQR» abre el formulario", async () => {
    responder([fila()]);
    montar();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar PQR" }));
    expect(ubicacion()).toBe("/consola/pqr/nueva?cuenta=c9");
  });

  it("sin pqr.gestionar no hay «Registrar PQR»", async () => {
    permisos = ["pqr.ver"];
    responder([fila()]);
    montar();
    await tabla();
    expect(screen.queryByRole("button", { name: "Registrar PQR" })).not.toBeInTheDocument();
  });

  it("pagina con el total de la API y vuelve a una página con filas si la suya quedó vacía", async () => {
    GET.mockImplementation(async (ruta: string, opciones: { params: { query: { posicion: number } } }) => {
      if (ruta === "/api/v1/pqr") {
        return { data: { total: 40, filas: opciones.params.query.posicion === 0 ? [fila()] : [] } };
      }
      return { data: ruta === "/api/v1/cuentas" ? CUENTAS : { usuario: "u1", permisos } };
    });
    montar("/consola/pqr?posicion=50");
    await tabla();
    expect(ubicacion()).toBe("/consola/pqr?posicion=0");
  });

  it("vacío sin filtros", async () => {
    responder([]);
    montar();
    expect(await screen.findByText("No hay PQR sin cerrar")).toBeInTheDocument();
    expect(screen.getByText("Cuando llegue una, regístrala con «Registrar PQR».")).toBeInTheDocument();
  });

  it("vacío con filtros ofrece limpiarlos", async () => {
    responder([]);
    montar("/consola/pqr?estado=todas");
    expect(await screen.findByText("Ninguna PQR coincide")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Limpiar filtros" }).at(-1)!);
    expect(ubicacion()).toBe("/consola/pqr");
  });

  it("un 500 muestra el error con «Reintentar»", async () => {
    responder([], { error: { title: "ERROR" }, response: { status: 500 } });
    montar();
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar las PQR");
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("un 403 muestra «Sin permiso»", async () => {
    responder([], { error: { title: "PROHIBIDO" }, response: { status: 403 } });
    montar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });
});
