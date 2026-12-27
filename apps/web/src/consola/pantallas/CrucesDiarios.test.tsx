import { screen, within } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { rutasConsola } from "../rutas";
import CrucesDiarios from "./CrucesDiarios";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) }, supabase: {} }));

const LISTA = "/api/v1/cruce/dias";
const CUENTAS = [{ id: "c1", nombre: "IMILE", usa_conector: true, contrato_vigente: true }];

const ok = (data: unknown) => ({ data, response: new Response() });

function fila(extra: Record<string, unknown> = {}) {
  return { dia: "2026-12-24", resultado: "SIN_DIFERENCIAS", diferencias: 0, medido_en: "2026-12-25T13:40:00Z", ...extra };
}

let items: ReturnType<typeof fila>[];

beforeEach(() => {
  GET.mockReset();
  items = [fila()];
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === LISTA) return ok({ total: items.length, posicion: 0, limite: 50, items });
    return ok(CUENTAS);
  });
});

function Destino() {
  const { pathname, search } = useLocation();
  return <p>{`destino ${pathname}${search}`}</p>;
}

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/imile/cruce" element={<CrucesDiarios />} />
      <Route path="/consola/imile/carga" element={<Destino />} />
    </Routes>,
    { ruta: "/consola/imile/cruce?cuenta=c1" },
  );
}

describe("lista del cruce diario", () => {
  it("muestra el día con su resultado y lo que dio la API", async () => {
    abrir();
    const tabla = within(await screen.findByRole("table", { name: "Días del cruce" }));
    expect(screen.getByRole("heading", { level: 1, name: "Cruce diario" })).toBeInTheDocument();
    expect(tabla.getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Día",
      "Resultado",
      "Diferencias",
      "Medido el",
    ]);
    expect(tabla.getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "24 dic 2026",
      "Sin diferencias",
      "0",
      "25 dic 2026, 08:40",
    ]);
    expect(GET.mock.calls.find((c) => c[0] === LISTA)![1].params.query).toEqual({
      cuenta_id: "c1",
      posicion: 0,
      limite: 50,
    });
  });

  it("un día por explicar lleva su número y uno en espera no muestra un cero", async () => {
    items = [
      fila({ resultado: "POR_EXPLICAR", diferencias: 2 }),
      fila({ dia: "2026-12-23", resultado: "EN_ESPERA" }),
    ];
    abrir();
    const tabla = within(await screen.findByRole("table", { name: "Días del cruce" }));
    const [primera, segunda] = tabla.getAllByRole("row").slice(1);
    expect(within(primera!).getByText("Por explicar (2)")).toBeInTheDocument();
    expect(within(segunda!).getAllByRole("cell")[2]).toHaveTextContent("—");
    expect(within(segunda!).getByText("Faltan archivos de IMILE")).toBeInTheDocument();
  });

  it("sin días muestra el vacío con «Cargar archivo»", async () => {
    items = [];
    abrir();
    expect(await screen.findByText("Aún no hay días para cruzar")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar archivo" })).toHaveAttribute(
      "href",
      "/consola/imile/carga?cuenta=c1",
    );
  });

  it("la entrada va después de «Importaciones», con el conector y el permiso «cruce.ver»", () => {
    const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);
    expect(indice("imile/cruce")).toBeGreaterThan(indice("imile/importaciones/:id"));
    expect(indice("imile/cruce")).toBeLessThan(indice("imile/hallazgos"));
    // El marco solo pinta las entradas cuyo `permiso` trae el usuario (Marco.tsx).
    expect(rutasConsola[indice("imile/cruce")]).toMatchObject({
      texto: "Cruce diario",
      seccion: "IMILE",
      conector: "IMILE",
      permiso: "cruce.ver",
    });
  });
});
