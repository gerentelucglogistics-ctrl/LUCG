import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { ListaActas } from "./Actas";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTAS = [
  { id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" },
  { id: "c2", nombre: "Aliado Dos", tipo: "ALIADO" },
];
const TOTALES = { esperados: 5, recibidos: 3, faltantes: 2, sobrantes: 1, danados: 1 };

function acta(id: string, numero: number, estado: string, extra: Record<string, unknown> = {}) {
  return {
    id,
    cuenta_id: "c1",
    relacion_id: "r1",
    numero,
    tipo: numero === 1 ? "PRINCIPAL" : "COMPLEMENTARIA",
    estado,
    huella: "h".repeat(64),
    cerrada_por: "u1",
    cerrada_en: "2026-12-09T15:00:00Z",
    vence_en: "2026-12-10T15:05:00Z",
    aceptada_en: null,
    pdf_listo: true,
    totales: TOTALES,
    ...extra,
  };
}

function pagina(items: ReturnType<typeof acta>[]) {
  return { data: { total: items.length, posicion: 0, limite: 50, items } };
}

function responder(lista: unknown) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/relaciones/cuentas") return { data: CUENTAS };
    if (ruta === "/api/v1/actas") return lista;
    return { data: {} };
  });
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
      <Route path="/consola/actas" element={<ListaActas />} />
      <Route path="/consola/actas/:id" element={<p>Ficha del acta</p>} />
    </Routes>
  </>
);
const RUTA = "/consola/actas?cuenta=c9";

const consultasLista = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/actas");
const ultimaQuery = () => consultasLista().at(-1)![1].params.query;

beforeEach(() => GET.mockReset());
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Actas", () => {
  it("lista número, cuenta, tipo, cierre y vencimiento en Bogotá y el estado legible", async () => {
    responder(
      pagina([
        acta("a1", 1, "EMITIDA"),
        acta("a2", 2, "ACEPTADA_TACITA"),
        acta("a3", 3, "OBJETADA", { vence_en: null }),
        acta("a4", 4, "RESUELTA"),
      ]),
    );
    renderConConsulta(ui, { ruta: RUTA });
    expect((await screen.findAllByText("Aceptada tácitamente")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Emitida").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Objetada").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Resuelta").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Principal").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Complementaria").length).toBeGreaterThan(0);
    // 15:00 UTC = 10:00 en Bogotá; 15:05 UTC del día siguiente = 10:05.
    expect(screen.getAllByText("2026-12-09 10:00").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2026-12-10 10:05").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin notificar").length).toBeGreaterThan(0);
    expect((await screen.findAllByText("Tienda Uno")).length).toBeGreaterThan(0);
  });

  it("cambiar el estado lo pone en la URL y lo manda como filtro", async () => {
    responder(pagina([acta("a1", 1, "EMITIDA")]));
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findAllByText("Emitida");
    expect(ultimaQuery()).toMatchObject({ posicion: 0 });
    expect(ultimaQuery().estado).toBeUndefined();

    await userEvent.click(screen.getByRole("combobox", { name: "Estado" }));
    await userEvent.click(await screen.findByRole("option", { name: "Objetada" }));
    expect(ubicacion()).toContain("estado=OBJETADA");
    expect(ubicacion()).toContain("cuenta=c9");
    await vi.waitFor(() => expect(ultimaQuery()).toMatchObject({ estado: "OBJETADA" }));
  });

  it("cuenta y relación de la URL viajan como filtros; un estado desconocido no llega a la API", async () => {
    responder(pagina([acta("a1", 1, "EMITIDA")]));
    renderConConsulta(ui, { ruta: `${RUTA}&cuenta_id=c1&relacion_id=r1&estado=BASURA&posicion=50` });
    await screen.findAllByText("Emitida");
    const q = consultasLista()[0][1].params.query;
    expect(q).toMatchObject({ cuenta_id: "c1", relacion_id: "r1", posicion: 50 });
    expect(q.estado).toBeUndefined();
    expect(screen.getByRole("link", { name: "Ver la relación" })).toHaveAttribute("href", "/consola/relaciones/r1?cuenta=c9");
    await userEvent.click(screen.getByRole("button", { name: "Ver todas las actas" }));
    expect(ubicacion()).not.toContain("relacion_id");
  });

  it("clic en una fila abre la ficha del acta conservando la cuenta de trabajo", async () => {
    responder(pagina([acta("a1", 7, "EMITIDA")]));
    renderConConsulta(ui, { ruta: RUTA });
    const tabla = await screen.findByRole("table", { name: "Actas de recepción" });
    await userEvent.click(within(tabla).getByText("7"));
    expect(await screen.findByText("Ficha del acta")).toBeInTheDocument();
    expect(ubicacion()).toBe("/consola/actas/a1?cuenta=c9");
  });

  it("sin actas muestra el vacío con instrucción", async () => {
    responder(pagina([]));
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText("Aún no hay actas de recepción")).toBeInTheDocument();
    expect(screen.getByText(/se emiten al cerrar la recepción/)).toBeInTheDocument();
  });

  it("con filtros y sin resultados ofrece limpiar los filtros", async () => {
    responder(pagina([]));
    renderConConsulta(ui, { ruta: `${RUTA}&estado=RESUELTA` });
    expect(await screen.findByText("Ninguna acta coincide")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Limpiar filtros" }).at(-1)!);
    expect(ubicacion()).not.toContain("estado=");
  });

  it("un 500 muestra el error con Reintentar", async () => {
    responder({ data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByRole("alert")).toHaveTextContent(/No pudimos cargar las actas/);
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder(pagina([]));
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});
