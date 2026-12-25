import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import ReportesDiarios from "./ReportesDiarios";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) }, supabase: {} }));

const LISTA = "/api/v1/reportes/diarios";
const CUENTAS = "/api/v1/reportes/diarios/cuentas";

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

function fila(extra: Record<string, unknown> = {}) {
  return {
    id: "r1",
    dia: "2026-12-24",
    cuenta: { id: "c1", nombre: "Tienda Uno" },
    estado: "ENVIADO",
    reconteo: "COINCIDE",
    diferencias: 0,
    entregados: 12,
    con_novedad: 3,
    pendientes: 7,
    enviado_en: "2026-12-25T12:02:00Z",
    datos_incompletos: false,
    ...extra,
  };
}

let items: ReturnType<typeof fila>[];
let faltaTelefono: boolean;
let respuestaLista: (() => unknown) | null;

beforeEach(() => {
  GET.mockReset();
  items = [fila()];
  faltaTelefono = false;
  respuestaLista = null;
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === CUENTAS) return ok([{ id: "c1", nombre: "Tienda Uno" }]);
    if (respuestaLista) return respuestaLista();
    return ok({ total: items.length, posicion: 0, limite: 50, items, falta_telefono: faltaTelefono });
  });
});

afterEach(() => act(() => onlineManager.setOnline(true)));

function Destino() {
  const { pathname, search } = useLocation();
  return <p>{`destino ${pathname}${search}`}</p>;
}

function abrir(consulta = "?cuenta=c9") {
  renderConConsulta(
    <Routes>
      <Route path="/consola/reportes/diario" element={<ReportesDiarios />} />
      <Route path="/consola/reportes/diario/:id" element={<Destino />} />
    </Routes>,
    { ruta: `/consola/reportes/diario${consulta}` },
  );
}

const filtrosPedidos = () => GET.mock.calls.filter((c) => c[0] === LISTA).at(-1)![1].params.query;
const tabla = () => within(screen.getByRole("table", { name: "Reportes diarios" }));

describe("lista del reporte diario", () => {
  it("muestra las ocho columnas con las cifras de la API", async () => {
    abrir();
    await screen.findByRole("table", { name: "Reportes diarios" });
    expect(tabla().getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Día",
      "Cuenta",
      "Estado",
      "Reconteo",
      "Entregados",
      "Con novedad",
      "Pendientes",
      "Enviado el",
    ]);
    expect(tabla().getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "24 dic 2026",
      "Tienda Uno",
      "Enviado",
      "Coincide",
      "12",
      "3",
      "7",
      "2026-12-25 07:02",
    ]);
  });

  it("un día sin contenido sale anotado, con «—»; los datos incompletos van bajo el estado", async () => {
    items = [
      fila({ estado: "SIN_CONTENIDO", enviado_en: null, datos_incompletos: true }),
      fila({ id: "r2", reconteo: "CON_DIFERENCIAS", diferencias: 2 }),
    ];
    abrir();
    await screen.findByRole("table", { name: "Reportes diarios" });
    const [primera, segunda] = tabla().getAllByRole("row").slice(1);
    const celdas = within(primera!).getAllByRole("cell");
    expect(celdas[2]).toHaveTextContent("No se envió: sin movimientos ni pendientes");
    expect(celdas[2]).toHaveTextContent("Datos incompletos");
    expect(celdas[7]).toHaveTextContent("—");
    expect(within(segunda!).getByText("Con diferencias (2)")).toBeInTheDocument();
    expect(within(segunda!).queryByText("Datos incompletos")).not.toBeInTheDocument();
  });

  it.each(["clic", "Enter"])("la fila abre el detalle con %s y conserva la cuenta de trabajo", async (forma) => {
    abrir();
    await screen.findByRole("table", { name: "Reportes diarios" });
    const filaTabla = tabla().getAllByRole("row")[1]!;
    if (forma === "clic") await userEvent.click(filaTabla);
    else {
      filaTabla.focus();
      await userEvent.keyboard("{Enter}");
    }
    expect(screen.getByText("destino /consola/reportes/diario/r1?cuenta=c9")).toBeInTheDocument();
  });
});

describe("filtros en la URL", () => {
  it("lleva a la API cuenta_id, estado y reconteo", async () => {
    abrir("?cuenta_id=c1&estado=FALLIDO&reconteo=CON_DIFERENCIAS&posicion=50");
    await screen.findByRole("table", { name: "Reportes diarios" });
    expect(filtrosPedidos()).toEqual({
      cuenta_id: "c1",
      estado: "FALLIDO",
      reconteo: "CON_DIFERENCIAS",
      posicion: 50,
      limite: 50,
    });
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeEnabled();
  });

  it("un estado o reconteo desconocido no llega a la API y sin filtros no hay nada que limpiar", async () => {
    abrir("?estado=OTRO&reconteo=x");
    await screen.findByRole("table", { name: "Reportes diarios" });
    expect(filtrosPedidos().estado).toBeUndefined();
    expect(filtrosPedidos().reconteo).toBeUndefined();
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
  });

  it("elegir un estado lo pide y «Limpiar filtros» lo quita", async () => {
    abrir();
    await screen.findByRole("table", { name: "Reportes diarios" });
    await userEvent.click(screen.getByRole("combobox", { name: "Estado" }));
    await userEvent.click(screen.getByRole("option", { name: "No se pudo enviar" }));
    await waitFor(() => expect(filtrosPedidos().estado).toBe("FALLIDO"));
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
    expect(screen.getByRole("combobox", { name: "Estado" })).toHaveTextContent("Todos");
  });
});

describe("avisos y estados", () => {
  const AVISO = "Falta el teléfono de coordinación de LUCG. Los reportes salen sin él.";

  it("avisa si falta el teléfono de coordinación", async () => {
    faltaTelefono = true;
    abrir();
    expect(await screen.findByText(AVISO)).toBeInTheDocument();
  });

  it("con teléfono no hay aviso", async () => {
    abrir();
    await screen.findByRole("table", { name: "Reportes diarios" });
    expect(screen.queryByText(AVISO)).not.toBeInTheDocument();
  });

  it("vacío sin filtros lleva a las cuentas", async () => {
    items = [];
    abrir();
    expect(await screen.findByText("Aún no hay reportes diarios")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a cuentas" })).toHaveAttribute("href", "/consola/cuentas?cuenta=c9");
  });

  it("vacío con filtros ofrece limpiarlos", async () => {
    items = [];
    abrir("?estado=ENVIADO");
    expect(await screen.findByText("Ningún reporte coincide")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Ir a cuentas" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Limpiar filtros" })).toHaveLength(2);
  });

  it("un error se reintenta", async () => {
    respuestaLista = () => falla("ERROR_API", 500);
    abrir();
    expect(
      await screen.findByText("No pudimos cargar los reportes diarios. Revisa la conexión y toca «Reintentar»."),
    ).toBeInTheDocument();
    respuestaLista = null;
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("table", { name: "Reportes diarios" })).toBeInTheDocument();
  });

  it("403: sin permiso", async () => {
    respuestaLista = () => falla("SIN_PERMISO", 403);
    abrir();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión lo dice en vez de cargar", async () => {
    onlineManager.setOnline(false);
    abrir();
    expect(await screen.findByText(/^Sin conexión\./)).toBeInTheDocument();
  });

  it("si las cuentas del filtro no cargan, se dice", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === CUENTAS
        ? falla("ERROR_API", 500)
        : ok({ total: 1, posicion: 0, limite: 50, items, falta_telefono: false }),
    );
    abrir();
    expect(await screen.findByText("No pudimos cargar las cuentas.")).toBeInTheDocument();
  });

  it("una página que quedó vacía vuelve a una con filas (IN-07)", async () => {
    respuestaLista = () =>
      filtrosPedidos().posicion > 0
        ? ok({ total: 1, posicion: 50, limite: 50, items: [], falta_telefono: false })
        : ok({ total: 1, posicion: 0, limite: 50, items, falta_telefono: false });
    abrir("?estado=PENDIENTE&posicion=50");
    expect(await screen.findByRole("table", { name: "Reportes diarios" })).toBeInTheDocument();
    expect(filtrosPedidos()).toMatchObject({ estado: "PENDIENTE", posicion: 0 });
  });

  it("una cuenta de la URL sin reportes no deja el selector en blanco (IN-07)", async () => {
    items = [];
    abrir("?cuenta_id=c7");
    await screen.findByText("Ningún reporte coincide");
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Cuenta" })).toHaveTextContent("Cuenta sin reportes"),
    );
  });
});
