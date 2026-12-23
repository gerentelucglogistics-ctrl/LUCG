import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DetalleImportacion, ListaImportaciones } from "./Importaciones";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const CONTEOS = { creadas: 4, aplicadas: 0, repetidas: 1, conflictos: 0, errores: 2, sin_llegada_registrada: 0, fuera_cobertura: 0 };

function item(id: string, estado: string, tipo = "LLEGADA") {
  return {
    id,
    cuenta_id: "c1",
    conector: "IMILE",
    tipo,
    sha256: "x",
    nombre_archivo: `archivo-${id}.xlsx`,
    origen: "API",
    estado,
    filas_total: 7,
    conteos: CONTEOS,
    error: null,
    creado_en: "2026-12-02T03:30:00Z",
    iniciado_en: null,
    terminado_en: null,
  };
}

function pagina(items: ReturnType<typeof item>[]) {
  return { data: { total: items.length, posicion: 0, limite: 50, items } };
}

function responder(lista: unknown) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/importaciones") return lista;
    if (ruta === "/api/v1/importaciones/{importacion_id}") {
      return { data: { ...item("i2", "COMPLETADA_CON_ERRORES"), filas: [], siguiente_fila: null } };
    }
    return { data: {} };
  });
}

const ui = (
  <Routes>
    <Route path="/consola/imile/importaciones" element={<ListaImportaciones />} />
    <Route path="/consola/imile/importaciones/:id" element={<DetalleImportacion />} />
  </Routes>
);
const RUTA = "/consola/imile/importaciones?cuenta=c1";

beforeEach(() => GET.mockReset());
afterEach(() => act(() => onlineManager.setOnline(true)));

function consultasLista() {
  return GET.mock.calls.filter((c) => c[0] === "/api/v1/importaciones");
}

describe("Importaciones", () => {
  it("lista tipo, estado, hora de Bogotá y cifras", async () => {
    responder(pagina([item("i1", "COMPLETADA"), item("i2", "COMPLETADA_CON_ERRORES", "ENTREGAS"), item("i3", "FALLIDA")]));
    renderConConsulta(ui, { ruta: RUTA });
    expect((await screen.findAllByText("archivo-i2.xlsx")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Archivo de entregas").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Completada con errores").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2026-12-01 22:30").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Fallida").length).toBeGreaterThan(0);
  });

  it("los filtros viven en la URL y viajan como query; un valor desconocido no llega a la API", async () => {
    responder(pagina([item("i1", "COMPLETADA")]));
    renderConConsulta(ui, { ruta: `${RUTA}&tipo=ENTREGAS&estado=BASURA` });
    await screen.findAllByText("archivo-i1.xlsx");
    const q = consultasLista()[0][1].params.query;
    expect(q).toMatchObject({ cuenta_id: "c1", tipo: "ENTREGAS", posicion: 0 });
    expect(q.estado).toBeUndefined();
  });

  it("estado y tipo válidos de la URL viajan juntos como query", async () => {
    responder(pagina([item("i1", "FALLIDA")]));
    renderConConsulta(ui, { ruta: `${RUTA}&tipo=LLEGADA&estado=FALLIDA&posicion=50` });
    await screen.findAllByText("archivo-i1.xlsx");
    expect(consultasLista()[0][1].params.query).toMatchObject({ tipo: "LLEGADA", estado: "FALLIDA", posicion: 50 });
  });

  it("se refresca sola mientras haya una importación en curso", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      responder(pagina([item("i1", "PROCESANDO")]));
      renderConConsulta(ui, { ruta: RUTA });
      expect(await screen.findByText(/Hay una importación en curso/)).toBeInTheDocument();
      const antes = consultasLista().length;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5100);
      });
      expect(consultasLista().length).toBeGreaterThan(antes);
    } finally {
      vi.useRealTimers();
    }
  });

  it("clic en una fila abre el detalle con el reporte", async () => {
    responder(pagina([item("i2", "COMPLETADA_CON_ERRORES")]));
    renderConConsulta(ui, { ruta: RUTA });
    await userEvent.click((await screen.findAllByText("archivo-i2.xlsx"))[0]);
    expect(await screen.findByRole("heading", { name: "Reporte de importación" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a las importaciones" })).toHaveAttribute(
      "href",
      "/consola/imile/importaciones?cuenta=c1",
    );
  });

  it("un 409 CUENTA_SIN_CONECTOR en el detalle muestra el estado de la cuenta, sin «Reintentar»", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/cuentas"
        ? { data: [CUENTA] }
        : { error: { title: "CUENTA_SIN_CONECTOR" }, response: { status: 409 } },
    );
    renderConConsulta(ui, { ruta: "/consola/imile/importaciones/i2?cuenta=c1" });
    expect(await screen.findByText("Esta cuenta no usa el conector IMILE")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Envíos" })).toHaveAttribute("href", "/consola/envios?cuenta=c1");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("sin importaciones muestra el vacío con la acción Cargar archivo", async () => {
    responder(pagina([]));
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText("Aún no hay importaciones de esta cuenta")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Cargar archivo" }).length).toBeGreaterThan(0);
  });

  it("un 500 muestra el error con Reintentar", async () => {
    responder({ data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(ui, { ruta: RUTA });
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar las importaciones/);
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder(pagina([]));
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});
