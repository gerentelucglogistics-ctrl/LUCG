import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Operacion from "./Operacion";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTAS = [
  { id: "c1", nombre: "Aliado Uno" },
  { id: "c2", nombre: "Tienda Dos" },
];
const ATENCION = {
  vencidos: 12,
  vencidos_sin_asignar: 3,
  por_vencer: 9,
  por_vencer_sin_asignar: 4,
  novedades_sin_decidir: 5,
  agotados: 6,
  agotados_por_devolver: 2,
  pqr_por_vencer_o_vencidas: 7,
  pqr_vencidas: 1,
};
const SIN_ATENCION = Object.fromEntries(Object.keys(ATENCION).map((k) => [k, 0]));
const FILA = {
  cuenta_id: "c1",
  nombre: "Aliado Uno",
  pendientes: 40,
  vencidos: 12,
  por_vencer_sin_asignar: 4,
  novedades_sin_decidir: 5,
  agotados: 6,
  pqr_por_vencer_o_vencidas: 7,
};
const RESUMEN = {
  calculado_en: "2026-12-24T19:05:00Z",
  cuenta_id: null,
  cuenta_nombre: null,
  hay_envios: true,
  atencion: ATENCION,
  estado: { en_bodega: 21, asignados: 22, en_ruta: 23, entregados_hoy: 24, devueltos_bodega: 25 },
  aparte: { vencidos_en_devolucion: 8, sin_plazo: 11 },
  por_cuenta: [FILA],
  pqr_sin_cuenta: 2,
};

let resumen: unknown;
function responder(cambios: Record<string, unknown> = {}) {
  resumen = { data: { ...RESUMEN, ...cambios } };
}
const fallo = (status: number) => ({ data: undefined, error: { title: "ERROR" }, response: { status } });

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}
const ubicacion = () => screen.getByTestId("ubicacion").textContent ?? "";

const ui = (
  <>
    <Ubicacion />
    <Routes>
      <Route path="/consola/operacion" element={<Operacion />} />
      <Route path="*" element={<p>Otra pantalla</p>} />
    </Routes>
  </>
);
const RUTA = "/consola/operacion";
const pintar = (ruta = RUTA) => renderConConsulta(ui, { ruta });
const consultasResumen = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/operacion/resumen");
const h2 = (nombre: string) => screen.queryByRole("heading", { level: 2, name: nombre });
const seccion = (nombre: string) => screen.getByRole("region", { name: nombre });

beforeEach(() => {
  GET.mockReset();
  responder();
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: CUENTAS };
    if (ruta === "/api/v1/operacion/resumen") return resumen;
    return { data: {} };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

const ENLACES: [string, string][] = [
  ["Vencidos, 12, 3 sin asignar", "operacion/pendientes?plazo=vencidos"],
  ["Por vencer sin asignar, 4, De 9 por vencer en total", "operacion/pendientes?plazo=por_vencer&asignacion=sin_asignar"],
  ["Novedades sin decidir, 5, Con intentos disponibles", "rutas/novedades?decision=pendiente&agotados=no"],
  ["Intentos agotados, 6, 2 por devolver", "rutas/novedades?agotados=si"],
  ["PQR por vencer o vencidas, 7, 1 vencida", "pqr?plazo=por_vencer_o_vencidas"],
  ["En bodega, 21", "operacion/pendientes?plazo=todos&grupo=en-inventario"],
  ["Asignados, 22", "operacion/pendientes?plazo=todos&grupo=asignados"],
  ["En ruta, 23", "operacion/pendientes?plazo=todos&grupo=en-ruta"],
  ["Devueltos a bodega, 25", "operacion/pendientes?plazo=todos&grupo=devueltos-bodega"],
];

/** El nombre accesible de las tarjetas sin nivel también va completo. */
const enlace = (nombre: string) => screen.getByRole("link", { name: nombre });

describe("Operación", () => {
  it("cinco tarjetas de atención y cinco de estado, en orden y con sus enlaces completos", async () => {
    pintar();
    await screen.findByRole("link", { name: ENLACES[0][0] });
    for (const [nombre, destino] of ENLACES) {
      expect(enlace(nombre)).toHaveAttribute("href", `/consola/${destino}`);
    }
    const nombres = within(seccion("Pide atención"))
      .getAllByRole("link")
      .map((a) => a.getAttribute("aria-label"));
    expect(nombres).toEqual(ENLACES.slice(0, 5).map(([n]) => n));
    const estado = seccion("Estado de la operación");
    expect(estado).toHaveTextContent(/En bodega.*Asignados.*En ruta.*Entregados hoy.*24.*Devueltos a bodega/);
    expect(within(estado).queryByRole("link", { name: /Entregados hoy/ })).not.toBeInTheDocument();
    expect(within(estado).queryByRole("button", { name: /Entregados hoy/ })).not.toBeInTheDocument();
    expect(screen.getByText("Actualizado: 24 dic 2026, 14:05")).toBeInTheDocument();
    expect(screen.getByText("Todas las cuentas. Las cifras cuentan envíos, no bultos.")).toBeInTheDocument();
    expect(document.querySelector("[aria-live]")).toBeNull();
  });

  it("con filtro de cuenta todos los enlaces llevan cuenta_id y la cuenta de trabajo", async () => {
    responder({ cuenta_id: "c1", cuenta_nombre: "Aliado Uno", por_cuenta: [], pqr_sin_cuenta: 0 });
    pintar(`${RUTA}?cuenta_id=c1&cuenta=c9`);
    await screen.findByRole("link", { name: ENLACES[0][0] });
    for (const [nombre, destino] of ENLACES) {
      expect(enlace(nombre)).toHaveAttribute("href", `/consola/${destino}&cuenta_id=c1&cuenta=c9`);
    }
    expect(enlace("8 vencidos en devolución")).toHaveAttribute(
      "href",
      "/consola/operacion/pendientes?plazo=vencidos_en_devolucion&cuenta_id=c1&cuenta=c9",
    );
    expect(screen.getByText("Aliado Uno. Las cifras cuentan envíos, no bultos.")).toBeInTheDocument();
    expect(h2("Por cuenta")).not.toBeInTheDocument();
    expect(consultasResumen()[0][1].params.query).toEqual({ cuenta_id: "c1" });
  });

  it("elegir una cuenta la pone en la URL y «Limpiar filtro» la quita", async () => {
    pintar(`${RUTA}?cuenta=c9`);
    await screen.findByRole("link", { name: ENLACES[0][0] });
    expect(screen.getByRole("button", { name: "Limpiar filtro" })).toBeDisabled();
    await userEvent.click(screen.getByRole("combobox", { name: "Cuenta" }));
    await userEvent.click(await screen.findByRole("option", { name: "Tienda Dos" }));
    expect(ubicacion()).toBe(`${RUTA}?cuenta=c9&cuenta_id=c2`);
    await vi.waitFor(() => expect(consultasResumen().at(-1)![1].params.query).toEqual({ cuenta_id: "c2" }));
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtro" }));
    expect(ubicacion()).toBe(`${RUTA}?cuenta=c9`);
  });

  it("un clic en una tarjeta abre la lista", async () => {
    pintar(`${RUTA}?cuenta=c9`);
    await userEvent.click(await screen.findByRole("link", { name: ENLACES[0][0] }));
    expect(ubicacion()).toBe("/consola/operacion/pendientes?plazo=vencidos&cuenta=c9");
  });

  const borde = (nombre: RegExp) => screen.getByRole("link", { name: nombre }).className;

  it("el nivel sale solo con cifra mayor que 0", async () => {
    pintar();
    await screen.findByRole("link", { name: ENLACES[0][0] });
    expect(borde(/^Vencidos, /)).toContain("border-l-estado-error");
    expect(borde(/^Por vencer sin asignar/)).toContain("border-l-estado-alerta");
    expect(borde(/^Novedades/)).toContain("border-l-estado-alerta");
    expect(borde(/^Intentos agotados/)).toContain("border-l-estado-error");
    expect(borde(/^PQR/)).toContain("border-l-estado-error");
    expect(screen.queryByText("Nada pide atención ahora.")).not.toBeInTheDocument();
  });

  it("agotados ya todos por devolver no piden atención; las PQR sin vencidas van en alerta", async () => {
    responder({ atencion: { ...ATENCION, agotados_por_devolver: 6, pqr_vencidas: 0 } });
    pintar();
    await screen.findByRole("link", { name: "Intentos agotados, 6, 6 por devolver" });
    expect(borde(/^Intentos agotados/)).not.toContain("border-l-estado");
    expect(borde(/^PQR/)).toContain("border-l-estado-alerta");
    expect(screen.getByRole("link", { name: "PQR por vencer o vencidas, 7, Ninguna vencida" })).toBeInTheDocument();
  });

  it("con las cinco sin nivel dice que nada pide atención; las tarjetas siguen", async () => {
    responder({ atencion: SIN_ATENCION });
    pintar();
    expect(await screen.findByText("Nada pide atención ahora.")).toBeInTheDocument();
    const enlaces = within(seccion("Pide atención")).getAllByRole("link");
    expect(enlaces).toHaveLength(5);
    for (const a of enlaces) expect(a.className).not.toContain("border-l-estado");
    expect(enlaces[3]).not.toHaveTextContent("por devolver");
  });

  it("«Por cuenta» con la fila «Sin cuenta» al final y el nombre filtra el tablero", async () => {
    pintar(`${RUTA}?cuenta=c9`);
    const tabla = await screen.findByRole("table", { name: "Por cuenta" });
    const filas = within(tabla)
      .getAllByRole("row")
      .map((f) => within(f).queryAllByRole("cell").map((c) => c.textContent));
    expect(filas.slice(1)).toEqual([
      ["Aliado Uno", "40", "12", "4", "5", "6", "7"],
      ["Sin cuenta", "—", "—", "—", "—", "—", "2"],
    ]);
    expect(within(tabla).getByRole("link", { name: "Aliado Uno" })).toHaveAttribute(
      "href",
      "/consola/operacion?cuenta_id=c1&cuenta=c9",
    );
  });

  it("sin PQR sin cuenta no hay fila «Sin cuenta»; la línea «Aparte» omite las partes en 0", async () => {
    responder({ pqr_sin_cuenta: 0, aparte: { vencidos_en_devolucion: 0, sin_plazo: 11 } });
    pintar();
    const tabla = await screen.findByRole("table", { name: "Por cuenta" });
    expect(within(tabla).queryByText("Sin cuenta")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "11 sin plazo" })).toHaveAttribute(
      "href",
      "/consola/operacion/pendientes?plazo=sin_plazo",
    );
    expect(screen.queryByRole("link", { name: /en devolución/ })).not.toBeInTheDocument();
  });

  it("sin nada aparte no sale la línea", async () => {
    responder({ aparte: { vencidos_en_devolucion: 0, sin_plazo: 0 } });
    pintar();
    await screen.findByRole("link", { name: ENLACES[0][0] });
    expect(screen.queryByText(/Aparte:/)).not.toBeInTheDocument();
  });

  it("sin envíos ni PQR muestra el vacío", async () => {
    responder({ hay_envios: false, atencion: SIN_ATENCION, por_cuenta: [], pqr_sin_cuenta: 0 });
    pintar();
    expect(await screen.findByText("Aún no hay envíos en la operación")).toBeInTheDocument();
    expect(h2("Pide atención")).not.toBeInTheDocument();
  });

  it("sin envíos pero con PQR no las esconde", async () => {
    responder({ hay_envios: false, atencion: { ...SIN_ATENCION, pqr_por_vencer_o_vencidas: 1 }, por_cuenta: [] });
    pintar();
    expect(await screen.findByRole("link", { name: /^PQR por vencer o vencidas, 1/ })).toBeInTheDocument();
  });

  it("si la carga falla muestra el error y «Reintentar»", async () => {
    resumen = fallo(500);
    pintar();
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent("No pudimos cargar el tablero. Revisa la conexión y toca «Reintentar».");
    responder();
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("link", { name: ENLACES[0][0] })).toBeInTheDocument();
  });

  it("con 403 muestra «Sin permiso»", async () => {
    resumen = fallo(403);
    pintar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("un refresco que falla conserva las cifras y avisa con la hora", async () => {
    const { cliente } = pintar();
    await screen.findByRole("link", { name: ENLACES[0][0] });
    resumen = fallo(500);
    await act(() => cliente.refetchQueries());
    expect(
      await screen.findByText("No pudimos actualizar las cifras. Son las de las 14:05."),
    ).toBeInTheDocument();
    expect(enlace(ENLACES[0][0])).toBeInTheDocument();
  });
});
