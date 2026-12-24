import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Retenidos from "./Retenidos";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const CUENTAS = [
  { id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" },
  { id: "c2", nombre: "IMILE", tipo: "ALIADO" },
];
const MOTIVOS = [
  { codigo: "RETENIDO_POR_CUENTA", nombre: "Retenido por la cuenta", seleccionable: true },
  { codigo: "NO_UBICADO", nombre: "No ubicado en conteo", seleccionable: false },
];

function retenido(extra: Record<string, unknown> = {}) {
  return {
    bulto_id: "b1",
    codigo: "LUCG-0001-1",
    envio_id: "e1",
    guia_lucg: "LUCG-0001",
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    motivo: "RETENIDO_POR_CUENTA",
    motivo_nombre: "Retenido por la cuenta",
    observacion: null,
    retenido_por: "Ana Bodega",
    desde: "2026-12-01T15:00:00Z",
    dias_retenido: 9,
    zona_actual: null,
    zona_propuesta: null,
    por_devolver: false,
    acciones_devolucion: [],
    ...extra,
  };
}

let permisos: string[] = [];
let cuentasBodega: unknown = { data: CUENTAS };

function responder(lista: unknown = { data: { total: 1, renglones: [retenido()] } }) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    // El rol bodega no tiene cuentas.ver (ME-03): la pantalla usa la lista de bodega.
    if (ruta === "/api/v1/cuentas") return { data: undefined, error: { title: "PERMISO_DENEGADO" }, response: { status: 403 } };
    if (ruta === "/api/v1/bodega/cuentas") return cuentasBodega;
    if (ruta === "/api/v1/bodega/motivos-bloqueo") return { data: MOTIVOS };
    if (ruta === "/api/v1/devoluciones/envios/{envio_id}/propuesta") return { data: { lote: { id: "l7", numero: 7 } } };
    if (ruta === "/api/v1/bodega/retenidos") return typeof lista === "function" ? lista() : lista;
    if (ruta === "/api/v1/bodega/envios/{envio_id}/zona") return { data: { zona_actual: null, zona_propuesta: null, requiere_zona: false } };
    return { data: {} };
  });
}

const consultasRetenidos = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/bodega/retenidos").map((c) => c[1].params.query);

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}

function abrir(ruta = "/consola/retenidos") {
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/retenidos" element={<Retenidos />} />
      </Routes>
    </>,
    { ruta },
  );
}

beforeEach(() => {
  cuentasBodega = { data: CUENTAS };
  GET.mockReset();
  POST.mockReset();
  permisos = [];
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Retenidos", () => {
  it("muestra guía, bulto, cuenta, motivo, quién, desde en Bogotá y los días que da la API", async () => {
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Bultos retenidos" });
    const encabezados = within(tabla).getAllByRole("columnheader").map((th) => th.textContent);
    expect(encabezados).toEqual(["Días retenido", "Guía", "Bulto", "Cuenta", "Motivo", "Quién", "Desde"]);
    const fila = within(tabla).getAllByRole("row")[1];
    expect(within(fila).getByText("9")).toBeInTheDocument();
    expect(within(fila).getByRole("link", { name: "LUCG-0001" })).toHaveAttribute("href", "/consola/envios/e1");
    expect(within(fila).getByText("LUCG-0001-1")).toBeInTheDocument();
    expect(within(fila).getByText("Tienda Uno")).toBeInTheDocument();
    expect(within(fila).getByText("Retenido por la cuenta")).toBeInTheDocument();
    expect(within(fila).getByText("Ana Bodega")).toBeInTheDocument();
    expect(within(fila).getByText("2026-12-01 10:00")).toBeInTheDocument();
  });

  it("vacío sin filtros: «No hay bultos retenidos»", async () => {
    responder({ data: { total: 0, renglones: [] } });
    abrir();
    expect(await screen.findByText("No hay bultos retenidos")).toBeInTheDocument();
  });

  it("error con «Reintentar» vuelve a consultar", async () => {
    let falla = true;
    responder(() => (falla ? { data: undefined, error: { title: "ERROR" }, response: { status: 500 } } : { data: { total: 1, renglones: [retenido()] } }));
    abrir();
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar los retenidos/);
    falla = false;
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("table", { name: "Bultos retenidos" })).toBeInTheDocument();
  });

  it("cargando muestra el estado de carga", async () => {
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/bodega/retenidos" ? new Promise(() => undefined) : { data: [] }));
    abrir();
    expect(await screen.findByText("Cargando…")).toBeInTheDocument();
  });

  it("los filtros van en la URL y a la API; un motivo desconocido no llega a la API", async () => {
    responder();
    abrir("/consola/retenidos?cuenta_id=c2&motivo=INVENTADO");
    await screen.findByRole("table", { name: "Bultos retenidos" });
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/bodega/motivos-bloqueo")).toBe(true));
    for (const q of consultasRetenidos()) {
      expect(q.cuenta_id).toBe("c2");
      expect(q.motivo).toBeUndefined();
    }
    await userEvent.click(screen.getByRole("combobox", { name: "Motivo" }));
    // También se filtra por los motivos que no se eligen al retener (no ubicado en conteo).
    await userEvent.click(await screen.findByRole("option", { name: "No ubicado en conteo" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toContain("motivo=NO_UBICADO"));
    await waitFor(() => expect(consultasRetenidos().at(-1)).toMatchObject({ cuenta_id: "c2", motivo: "NO_UBICADO", posicion: 0 }));
  });

  it("el filtro de cuenta lista las cuentas sin cuentas.ver (ME-03)", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Bultos retenidos" });
    await userEvent.click(screen.getByRole("combobox", { name: "Cuenta" }));
    await userEvent.click(await screen.findByRole("option", { name: "Tienda Uno" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toContain("cuenta_id=c1"));
    await waitFor(() => expect(consultasRetenidos().at(-1)).toMatchObject({ cuenta_id: "c1" }));
  });

  it("si no cargan las cuentas lo dice en vez de dejar el selector vacío (ME-03)", async () => {
    cuentasBodega = { data: undefined, error: { title: "ERROR" }, response: { status: 500 } };
    responder();
    abrir();
    expect(await screen.findByText("No pudimos cargar las cuentas.")).toBeInTheDocument();
    cuentasBodega = { data: CUENTAS };
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(screen.queryByText("No pudimos cargar las cuentas.")).not.toBeInTheDocument());
  });

  it("sin envios.desbloquear no hay acción", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Bultos retenidos" });
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: /Desbloquear/ })).not.toBeInTheDocument();
  });

  it("con envios.desbloquear «Desbloquear» abre el diálogo del bulto y libera solo ese bulto", async () => {
    permisos = ["envios.desbloquear"];
    responder();
    POST.mockResolvedValue({ data: { envio_id: "e1", liberados: 1, zona: null, eventos: [] }, response: new Response() });
    abrir();
    // La tabla se pinta también como lista para pantallas angostas: se toma el primer botón.
    await userEvent.click((await screen.findAllByRole("button", { name: "Desbloquear LUCG-0001-1" }))[0]);
    const dialogo = await screen.findByRole("dialog", { name: "Liberar bulto" });
    await userEvent.type(within(dialogo).getByLabelText(/Observación/), "Cliente confirmó la dirección");
    await waitFor(() => expect(within(dialogo).getByRole("button", { name: "Liberar" })).toBeEnabled());
    await userEvent.click(within(dialogo).getByRole("button", { name: "Liberar" }));
    await waitFor(() => expect(POST).toHaveBeenCalled());
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/bodega/desbloqueos");
    expect(opciones.body).toMatchObject({ envio_id: "e1", bulto_id: "b1" });
  });

  it("sin conexión «Desbloquear» queda deshabilitado con aviso", async () => {
    permisos = ["envios.desbloquear"];
    responder();
    abrir();
    const botones = await screen.findAllByRole("button", { name: "Desbloquear LUCG-0001-1" });
    act(() => onlineManager.setOnline(false));
    for (const boton of botones) expect(boton).toBeDisabled();
    expect(screen.getByText(/no están disponibles sin conexión/)).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder();
    abrir();
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});

describe("Retenidos: devolver (4.1, D-05)", () => {
  const conAcciones = (...acciones: string[]) => ({
    data: { total: 1, renglones: [retenido({ acciones_devolucion: acciones, por_devolver: acciones.includes("CANCELAR") })] },
  });

  it("la columna se llama «Acciones», conserva «Desbloquear» y suma «Devolver»", async () => {
    permisos = ["envios.desbloquear", "devoluciones.decidir"];
    responder(conAcciones("DEVOLVER"));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Bultos retenidos" });
    await within(tabla).findByRole("button", { name: "Devolver LUCG-0001" });
    expect(within(tabla).getByRole("columnheader", { name: "Acciones" })).toBeInTheDocument();
    expect(within(tabla).getByRole("button", { name: "Desbloquear LUCG-0001-1" })).toBeInTheDocument();
    expect(within(tabla).queryByText("Por devolver")).not.toBeInTheDocument();
  });

  it("por devolver: insignia bajo el motivo y «Cancelar devolución», que nombra el lote", async () => {
    permisos = ["devoluciones.decidir"];
    responder(conAcciones("CANCELAR"));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Bultos retenidos" });
    expect(within(tabla).getByText("Por devolver")).toBeInTheDocument();
    const cancelar = await within(tabla).findByRole("button", { name: "Cancelar devolución LUCG-0001" });
    expect(within(tabla).queryByRole("button", { name: /Desbloquear/ })).not.toBeInTheDocument();
    await userEvent.click(cancelar);
    expect(await within(screen.getByRole("alertdialog")).findByText(/Se quita del lote N\.º 7\./)).toBeInTheDocument();
  });

  it("sin ninguno de los dos permisos no hay columna de acciones, pero sí la insignia", async () => {
    permisos = ["envios.bloquear"];
    responder(conAcciones("CANCELAR"));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Bultos retenidos" });
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(within(tabla).getByText("Por devolver")).toBeInTheDocument();
    expect(within(tabla).queryByRole("columnheader", { name: "Acciones" })).not.toBeInTheDocument();
    expect(within(tabla).queryByRole("button")).not.toBeInTheDocument();
  });
});

describe("Retenidos con la API anterior a 4.1", () => {
  it("sin los campos de devolución se ve igual que antes", async () => {
    permisos = ["envios.desbloquear", "devoluciones.decidir"];
    const anterior: Record<string, unknown> = { ...retenido() };
    delete anterior.por_devolver;
    delete anterior.acciones_devolucion;
    responder({ data: { total: 1, renglones: [anterior] } });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Bultos retenidos" });
    expect(await within(tabla).findByRole("button", { name: "Desbloquear LUCG-0001-1" })).toBeInTheDocument();
    expect(within(tabla).queryByRole("button", { name: /Devolver|devolución/ })).not.toBeInTheDocument();
  });
});
