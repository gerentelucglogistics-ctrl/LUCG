import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Relaciones from "./Relaciones";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("../lib/clave", () => ({ claveImportacion: vi.fn(async () => "clave-determinista") }));

const ok = (data: unknown) => ({ data, response: new Response() });

function relacion(id: string, estado = "ABIERTA", extra: object = {}) {
  return {
    id,
    cuenta_id: "c1",
    cuenta_nombre: "Tienda Uno",
    nombre_archivo: `relacion-${id}.xlsx`,
    sha256: "x",
    formato: "XLSX",
    origen: "ARCHIVO",
    fecha_anunciada: "2026-12-10",
    estado,
    filas_total: 5,
    envios_creados: 4,
    filas_repetidas: 1,
    filas_error: 0,
    codigo_error: null,
    creado_por: "u1",
    creado_en: "2026-12-09T03:30:00Z",
    actualizado_en: "2026-12-09T03:30:00Z",
    cerrada_en: null,
    ...extra,
  };
}

function responder({ items = [relacion("r1")], permisos = ["relaciones.ver", "relaciones.importar"] } = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/relaciones") return ok({ total: items.length, posicion: 0, limite: 50, items });
    if (ruta === "/api/v1/relaciones/cuentas") return ok([{ id: "c1", nombre: "Tienda Uno", tipo: "CLIENTE" }]);
    return ok({});
  });
}

const ui = (
  <Routes>
    <Route path="/consola/relaciones" element={<Relaciones />} />
    <Route path="/consola/relaciones/:id" element={<p>detalle abierto</p>} />
  </Routes>
);
const RUTA = "/consola/relaciones";

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

async function elegirCuenta() {
  await userEvent.click(screen.getByRole("combobox", { name: "Cuenta de la relación" }));
  await userEvent.click(await screen.findByRole("option", { name: "Tienda Uno" }));
}

function elegirArchivo(nombre: string) {
  const entrada = screen.getByLabelText("Archivo de la relación");
  fireEvent.change(entrada, { target: { files: [new File(["x"], nombre)] } });
}

describe("Relaciones", () => {
  it("lista con fecha en Bogotá, cuenta, archivo, estado y contadores", async () => {
    responder({ items: [relacion("r1"), relacion("r2", "EN_RECEPCION")] });
    renderConConsulta(ui, { ruta: RUTA });
    expect((await screen.findAllByText("relacion-r1.xlsx")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("2026-12-08 22:30").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Tienda Uno").length).toBeGreaterThan(0);
    expect(screen.getAllByText("En recepción").length).toBeGreaterThan(0);
    expect(screen.getAllByText("10 dic 2026").length).toBeGreaterThan(0);
  });

  it("una relación de captura se lista como «Captura en consola», sin nombre de archivo", async () => {
    const captura = relacion("r3", "ABIERTA", { origen: "CAPTURA", nombre_archivo: null, sha256: null, formato: null });
    responder({ items: [relacion("r1"), captura] });
    renderConConsulta(ui, { ruta: RUTA });
    expect((await screen.findAllByText("Captura en consola")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Sin nombre")).not.toBeInTheDocument();
    expect(screen.getAllByText("relacion-r1.xlsx").length).toBeGreaterThan(0);
  });

  it("los filtros viven en la URL y un estado desconocido no llega a la API", async () => {
    responder();
    renderConConsulta(ui, { ruta: `${RUTA}?cuenta_id=c1&estado=BASURA` });
    await screen.findAllByText("relacion-r1.xlsx");
    const q = GET.mock.calls.find((c) => c[0] === "/api/v1/relaciones")![1].params.query;
    expect(q).toMatchObject({ cuenta_id: "c1", posicion: 0 });
    expect(q.estado).toBeUndefined();
  });

  it("exige cuenta, fecha y archivo; sube y navega al detalle", async () => {
    responder();
    POST.mockResolvedValue(ok(relacion("nueva", "IMPORTANDO")));
    renderConConsulta(ui, { ruta: RUTA });
    const subir = await screen.findByRole("button", { name: "Subir relación" });
    expect(subir).toBeDisabled();
    await elegirCuenta();
    fireEvent.change(screen.getByLabelText("Fecha anunciada de llegada"), { target: { value: "2026-12-10" } });
    expect(subir).toBeDisabled();
    elegirArchivo("llegada.csv");
    expect(subir).toBeEnabled();
    await userEvent.click(subir);
    expect(await screen.findByText("detalle abierto")).toBeInTheDocument();
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/relaciones");
    expect(opciones.params.header["Idempotency-Key"]).toBe("clave-determinista");
    const formulario = opciones.bodySerializer() as FormData;
    expect(formulario.get("cuenta_id")).toBe("c1");
    expect(formulario.get("fecha_anunciada")).toBe("2026-12-10");
  });

  it("con un .pdf avisa el formato y no deja subir", async () => {
    responder();
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByRole("button", { name: "Subir relación" });
    await elegirCuenta();
    fireEvent.change(screen.getByLabelText("Fecha anunciada de llegada"), { target: { value: "2026-12-10" } });
    elegirArchivo("relacion.pdf");
    expect(screen.getByText(/El archivo debe ser .xlsx o .csv/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Subir relación" })).toBeDisabled();
  });

  it("muestra el error de la API al subir", async () => {
    responder();
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "ARCHIVO_INVALIDO", detail: "El archivo debe ser un .xlsx o un .csv" },
      response: new Response(null, { status: 422 }),
    });
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByRole("button", { name: "Subir relación" });
    await elegirCuenta();
    fireEvent.change(screen.getByLabelText("Fecha anunciada de llegada"), { target: { value: "2026-12-10" } });
    elegirArchivo("llegada.xlsx");
    await userEvent.click(screen.getByRole("button", { name: "Subir relación" }));
    expect(await screen.findByText("El archivo debe ser un .xlsx o un .csv")).toBeInTheDocument();
  });

  it("sin conexión el botón Subir está deshabilitado con el aviso", async () => {
    responder();
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByRole("button", { name: "Subir relación" });
    act(() => onlineManager.setOnline(false));
    expect(screen.getByRole("button", { name: "Subir relación" })).toBeDisabled();
    expect(screen.getByText("La subida no está disponible sin conexión.")).toBeInTheDocument();
  });

  it("sin relaciones.importar no hay formulario de subida", async () => {
    responder({ permisos: ["relaciones.ver"] });
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findAllByText("relacion-r1.xlsx");
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: "Subir relación" })).not.toBeInTheDocument();
    expect(GET.mock.calls.some((c) => c[0] === "/api/v1/relaciones/cuentas")).toBe(false);
  });

  it("sin relaciones muestra el vacío con instrucción", async () => {
    responder({ items: [] });
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText("Aún no hay relaciones de llegada")).toBeInTheDocument();
  });
});
