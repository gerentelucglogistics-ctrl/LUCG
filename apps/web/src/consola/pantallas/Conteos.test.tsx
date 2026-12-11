import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Conteos from "./Conteos";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const BODEGAS = [
  { id: "bod1", codigo: "APA", nombre: "Bodega Apartadó", principal: true },
  { id: "bod2", codigo: "TUR", nombre: "Bodega Turbo", principal: false },
];
const CUENTAS = [{ id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" }];
const ZONAS = [{ id: "z1", nombre: "Zona A", municipio_codigo: "05045" }];

function conteo(extra: Record<string, unknown> = {}) {
  return {
    id: "k1",
    numero: 7,
    bodega_id: "bod1",
    bodega: "Bodega Apartadó",
    filtro_cuenta_id: null,
    cuenta: null,
    filtro_zona_id: null,
    zona: null,
    estado: "ABIERTO",
    abierto_por: "u1",
    abierto_por_nombre: "Ana Bodega",
    abierto_en: "2026-12-10T15:00:00Z",
    cerrado_en: null,
    anulado_en: null,
    totales: null,
    ...extra,
  };
}

let permisos: string[] = [];
let cuentasInventario: unknown = { data: CUENTAS };

function responder(lista: unknown = { data: { total: 1, posicion: 0, limite: 50, items: [conteo()] } }) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/inventario/bodegas") return { data: BODEGAS };
    // El rol bodega no tiene cuentas.ver (ME-03): el diálogo usa la lista de inventario.
    if (ruta === "/api/v1/cuentas") return { data: undefined, error: { title: "PERMISO_DENEGADO" }, response: { status: 403 } };
    if (ruta === "/api/v1/inventario/cuentas") return cuentasInventario;
    if (ruta === "/api/v1/bodega/zonas") return { data: ZONAS };
    if (ruta === "/api/v1/inventario/conteos") return typeof lista === "function" ? lista() : lista;
    return { data: {} };
  });
}

const consultasConteos = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/inventario/conteos").map((c) => c[1].params.query);

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}

function abrir(ruta = "/consola/bodega/conteos") {
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/bodega/conteos" element={<Conteos />} />
        <Route path="/consola/bodega/conteos/:id" element={<p>Ficha del conteo</p>} />
      </Routes>
    </>,
    { ruta },
  );
}

async function abrirDialogo() {
  await userEvent.click(await screen.findByRole("button", { name: "Abrir conteo" }));
  return screen.findByRole("dialog", { name: "Abrir conteo" });
}

beforeEach(() => {
  cuentasInventario = { data: CUENTAS };
  GET.mockReset();
  POST.mockReset();
  permisos = [];
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Conteos", () => {
  it("lista número con enlace, bodega, alcance, estado, quién y cuándo en Bogotá y los totales del cerrado", async () => {
    responder({
      data: {
        total: 2,
        posicion: 0,
        limite: 50,
        items: [
          conteo(),
          conteo({
            id: "k2",
            numero: 6,
            estado: "CERRADO",
            cuenta: "Tienda Uno",
            filtro_cuenta_id: "c1",
            totales: { PRESENTE: 10, NO_ENCONTRADO: 2, FUERA_DE_INVENTARIO: 1, MOVIDO: 0, NO_IDENTIFICADO: 3, FUERA_DEL_FILTRO: 0 },
          }),
        ],
      },
    });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Conteos de inventario" });
    const encabezados = within(tabla).getAllByRole("columnheader").map((th) => th.textContent);
    expect(encabezados).toEqual(["Número", "Bodega", "Alcance", "Estado", "Abierto por", "Abierto en", "Totales del reporte"]);
    const [, abierta, cerrada] = within(tabla).getAllByRole("row");
    expect(within(abierta).getByRole("link", { name: "7" })).toHaveAttribute("href", "/consola/bodega/conteos/k1");
    expect(within(abierta).getByText("Toda la bodega")).toBeInTheDocument();
    expect(within(abierta).getByText("Abierto")).toBeInTheDocument();
    expect(within(abierta).getByText("Ana Bodega")).toBeInTheDocument();
    expect(within(abierta).getByText("2026-12-10 10:00")).toBeInTheDocument();
    expect(within(cerrada).getByText("Cuenta: Tienda Uno")).toBeInTheDocument();
    expect(within(cerrada).getByText("10 presentes · 2 no encontrados · 1 fuera de inventario")).toBeInTheDocument();
  });

  it("el filtro de estado va en la URL y a la API; uno desconocido no llega", async () => {
    responder();
    abrir("/consola/bodega/conteos?estado=OTRO");
    await screen.findByRole("table", { name: "Conteos de inventario" });
    expect(consultasConteos()[0].estado).toBeUndefined();
    await userEvent.click(screen.getByRole("combobox", { name: "Estado" }));
    await userEvent.click(await screen.findByRole("option", { name: "Cerrado" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toContain("estado=CERRADO"));
    await waitFor(() => expect(consultasConteos().at(-1)).toMatchObject({ estado: "CERRADO", posicion: 0 }));
  });

  it("vacío: «Aún no hay conteos»", async () => {
    responder({ data: { total: 0, posicion: 0, limite: 50, items: [] } });
    abrir();
    expect(await screen.findByText("Aún no hay conteos")).toBeInTheDocument();
  });

  it("error con «Reintentar» vuelve a consultar", async () => {
    let falla = true;
    responder(() => (falla ? { data: undefined, error: { title: "ERROR" }, response: { status: 500 } } : { data: { total: 1, posicion: 0, limite: 50, items: [conteo()] } }));
    abrir();
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar los conteos/);
    falla = false;
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("table", { name: "Conteos de inventario" })).toBeInTheDocument();
  });

  it("sin inventario.contar no se ofrece «Abrir conteo»", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Conteos de inventario" });
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: "Abrir conteo" })).not.toBeInTheDocument();
  });

  it("abre toda la bodega (la principal preseleccionada) con clave y navega al conteo", async () => {
    permisos = ["inventario.contar"];
    responder();
    POST.mockResolvedValue({ data: conteo({ id: "k9" }), response: new Response() });
    abrir();
    const dialogo = await abrirDialogo();
    await waitFor(() => expect(within(dialogo).getByRole("combobox", { name: "Bodega" })).toHaveTextContent("Bodega Apartadó"));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Abrir conteo" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toBe("/consola/bodega/conteos/k9"));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/inventario/conteos");
    expect(opciones.body).toEqual({ bodega_id: "bod1", filtro_cuenta_id: null, filtro_zona_id: null });
    expect(opciones.params.header["Idempotency-Key"]).toMatch(/[0-9a-f-]{36}/);
  });

  it("abre por cuenta: exige elegir la cuenta y manda solo ese filtro", async () => {
    permisos = ["inventario.contar"];
    responder();
    POST.mockResolvedValue({ data: conteo({ id: "k9" }), response: new Response() });
    abrir();
    const dialogo = await abrirDialogo();
    await userEvent.click(within(dialogo).getByRole("radio", { name: /Una cuenta/ }));
    const boton = within(dialogo).getByRole("button", { name: "Abrir conteo" });
    expect(boton).toBeDisabled();
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Cuenta" }));
    await userEvent.click(await screen.findByRole("option", { name: "Tienda Uno" }));
    await waitFor(() => expect(boton).toBeEnabled());
    await userEvent.click(boton);
    await waitFor(() => expect(POST).toHaveBeenCalled());
    expect(POST.mock.calls[0][1].body).toEqual({ bodega_id: "bod1", filtro_cuenta_id: "c1", filtro_zona_id: null });
  });

  it("abrir por cuenta sin cuentas cargadas avisa y deja reintentar (ME-03)", async () => {
    permisos = ["inventario.contar"];
    cuentasInventario = { data: undefined, error: { title: "ERROR" }, response: { status: 500 } };
    responder();
    abrir();
    const dialogo = await abrirDialogo();
    await userEvent.click(within(dialogo).getByRole("radio", { name: /Una cuenta/ }));
    expect(await within(dialogo).findByText("No pudimos cargar las cuentas.")).toBeInTheDocument();
    cuentasInventario = { data: CUENTAS };
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reintentar" }));
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Cuenta" }));
    expect(await screen.findByRole("option", { name: "Tienda Uno" })).toBeInTheDocument();
  });

  it("abre por zona en otra bodega", async () => {
    permisos = ["inventario.contar"];
    responder();
    POST.mockResolvedValue({ data: conteo({ id: "k9" }), response: new Response() });
    abrir();
    const dialogo = await abrirDialogo();
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Bodega" }));
    await userEvent.click(await screen.findByRole("option", { name: "Bodega Turbo" }));
    await userEvent.click(within(dialogo).getByRole("radio", { name: /Una zona/ }));
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Zona" }));
    await userEvent.click(await screen.findByRole("option", { name: "Zona A" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Abrir conteo" }));
    await waitFor(() => expect(POST).toHaveBeenCalled());
    expect(POST.mock.calls[0][1].body).toEqual({ bodega_id: "bod2", filtro_cuenta_id: null, filtro_zona_id: "z1" });
  });

  it("409 CONTEO_YA_ABIERTO muestra el texto y lleva a los conteos abiertos", async () => {
    permisos = ["inventario.contar"];
    responder();
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "CONTEO_YA_ABIERTO", detail: "Ya hay un conteo abierto" },
      response: new Response(null, { status: 409 }),
    });
    abrir();
    const dialogo = await abrirDialogo();
    await waitFor(() => expect(within(dialogo).getByRole("button", { name: "Abrir conteo" })).toBeEnabled());
    await userEvent.click(within(dialogo).getByRole("button", { name: "Abrir conteo" }));
    expect(await within(dialogo).findByText("Ya hay un conteo abierto de esta bodega con los mismos filtros.")).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Ver los conteos abiertos" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toContain("estado=ABIERTO"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("409 con el id del conteo abierto enlaza directo a él", async () => {
    permisos = ["inventario.contar"];
    responder();
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "CONTEO_YA_ABIERTO", detail: "Ya hay un conteo abierto", extra: { conteo_id: "k1" } },
      response: new Response(null, { status: 409 }),
    });
    abrir();
    const dialogo = await abrirDialogo();
    await waitFor(() => expect(within(dialogo).getByRole("button", { name: "Abrir conteo" })).toBeEnabled());
    await userEvent.click(within(dialogo).getByRole("button", { name: "Abrir conteo" }));
    expect(await within(dialogo).findByRole("link", { name: "Ir al conteo abierto" })).toHaveAttribute("href", "/consola/bodega/conteos/k1");
  });

  it("sin conexión «Abrir conteo» queda deshabilitado con aviso", async () => {
    permisos = ["inventario.contar"];
    responder();
    abrir();
    const boton = await screen.findByRole("button", { name: "Abrir conteo" });
    act(() => onlineManager.setOnline(false));
    expect(boton).toBeDisabled();
    expect(screen.getByText(/no están disponibles sin conexión/)).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder();
    abrir();
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});
