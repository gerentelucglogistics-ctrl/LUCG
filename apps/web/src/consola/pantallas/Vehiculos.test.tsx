import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { Vehiculos } from "./Vehiculos";
import fuente from "./Vehiculos.tsx?raw";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
  },
}));

const CATALOGOS = {
  tipos: [
    { codigo: "MOTO", nombre: "Moto" },
    { codigo: "CARRO", nombre: "Carro" },
  ],
  categorias: [
    { codigo: "A2", nombre: "A2" },
    { codigo: "B1", nombre: "B1" },
  ],
};
const REPARTIDORES = [
  { id: "r1", nombre: "Ana Ruiz", activo: true, documentos: [], municipios: [] },
  { id: "r2", nombre: "Luis Mena", activo: true, documentos: [], municipios: [] },
];

function vehiculo(extra: Record<string, unknown> = {}) {
  return {
    id: "v1",
    placa: "ABC12D",
    tipo: "MOTO",
    capacidad: 40,
    propietario_tipo: "REPARTIDOR",
    propietario_repartidor_id: "r1",
    propietario_nombre: "Ana Ruiz",
    categoria_licencia_requerida: "A2",
    soat_vence: "2026-12-01",
    soat_estado: "VENCIDO",
    rtm_vence: "2027-06-30",
    rtm_estado: "VIGENTE",
    activo: true,
    conductores: [
      { repartidor_id: "r1", nombre: "Ana Ruiz", por_defecto: true },
      { repartidor_id: "r2", nombre: "Luis Mena", por_defecto: false },
    ],
    ...extra,
  };
}

let permisos: string[] = [];

function responder(lista: unknown = { data: [vehiculo()] }, extra: Record<string, unknown> = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta in extra) return extra[ruta];
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/vehiculos") return typeof lista === "function" ? lista() : lista;
    if (ruta === "/api/v1/vehiculos/catalogos") return { data: CATALOGOS };
    if (ruta === "/api/v1/repartidores") return { data: REPARTIDORES };
    return { data: {} };
  });
}

const consultas = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/vehiculos").map((c) => c[1].params.query);

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}

function abrir(ruta = "/consola/rutas/vehiculos") {
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/rutas/vehiculos" element={<Vehiculos />} />
      </Routes>
    </>,
    { ruta },
  );
}

async function elegir(combo: string, opcion: string, dentro: HTMLElement | Document = document) {
  await userEvent.click(within(dentro as HTMLElement).getByRole("combobox", { name: combo }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
  permisos = [];
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Vehículos", () => {
  it("muestra placa, tipo, propietario, documentos con ícono y texto, categoría, conductores y estado", async () => {
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Vehículos" });
    const fila = within(tabla).getAllByRole("row")[1];
    expect(within(fila).getByText("ABC12D")).toBeInTheDocument();
    expect(within(fila).getByText("MOTO")).toBeInTheDocument();
    expect(within(fila).getByText("Repartidor: Ana Ruiz")).toBeInTheDocument();
    expect(within(fila).getByText("SOAT vencido · 1 dic 2026")).toBeInTheDocument();
    expect(within(fila).getByText("RTM vigente · 30 jun 2027")).toBeInTheDocument();
    expect(within(fila).getByText("A2")).toBeInTheDocument();
    expect(within(fila).getByText("Ana Ruiz (por defecto), Luis Mena")).toBeInTheDocument();
    expect(within(fila).getByText("Activo")).toBeInTheDocument();
  });

  it("muestra el estado que da la API sin calcular fechas en el navegador (regla 5)", async () => {
    expect(fuente).not.toMatch(/new Date\(|differenceIn|addDays/);
    responder({ data: [vehiculo({ soat_estado: "SIN_FECHA", soat_vence: null, rtm_estado: "POR_VENCER" })] });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Vehículos" });
    expect(within(tabla).getByText("SOAT sin fecha")).toBeInTheDocument();
    expect(within(tabla).getByText("RTM por vencer · 30 jun 2027")).toBeInTheDocument();
  });

  it("los filtros van en la URL y a la API; un estado desconocido no llega a la API", async () => {
    responder();
    abrir("/consola/rutas/vehiculos?estado=roto");
    await screen.findByRole("table", { name: "Vehículos" });
    expect(consultas()[0]).toEqual({});
    await elegir("Estado", "Inactivos");
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toContain("estado=inactivo"));
    await waitFor(() => expect(consultas().at(-1)).toEqual({ estado: "inactivo" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "Documentos por vencer" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toContain("documentos=por_vencer"));
    await waitFor(() => expect(consultas().at(-1)).toEqual({ estado: "inactivo", documentos: "por_vencer" }));
  });

  it("sin vehiculos.editar no hay «Nuevo vehículo», «Editar» ni «Desactivar»", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Vehículos" });
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: "Nuevo vehículo" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Editar/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Desactivar/ })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descargar relación de vehículos" })).toBeInTheDocument();
  });

  it("el alta reintenta con la misma Idempotency-Key y un 409 PLACA_DUPLICADA va junto a la placa", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "PLACA_DUPLICADA", detail: "Ya existe un vehículo con esa placa" },
      response: new Response(null, { status: 409 }),
    });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Nuevo vehículo" }));
    const dialogo = await screen.findByRole("dialog", { name: "Nuevo vehículo" });
    await userEvent.type(within(dialogo).getByLabelText("Placa"), "abc12d");
    await elegir("Tipo de vehículo", "Moto", dialogo);
    await elegir("Categoría de licencia requerida", "A2", dialogo);
    await userEvent.type(within(dialogo).getByLabelText("Capacidad en bultos"), "40");
    await userEvent.type(within(dialogo).getByLabelText("Vencimiento del SOAT"), "2027-03-01");
    await elegir("Agregar conductor", "Luis Mena", dialogo);
    await userEvent.click(within(dialogo).getByRole("button", { name: "Agregar" }));
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Por defecto para Luis Mena" }));
    const guardar = within(dialogo).getByRole("button", { name: "Guardar" });
    await waitFor(() => expect(guardar).toBeEnabled());
    await userEvent.click(guardar);
    const placa = within(dialogo).getByLabelText("Placa");
    await waitFor(() => expect(placa).toHaveAccessibleDescription("Ya existe un vehículo con esa placa."));
    await userEvent.click(guardar);
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/vehiculos");
    expect(opciones.body).toEqual({
      placa: "abc12d",
      tipo: "MOTO",
      categoria_licencia_requerida: "A2",
      capacidad: 40,
      propietario_tipo: "LUCG",
      propietario_repartidor_id: null,
      propietario_nombre: null,
      soat_vence: "2027-03-01",
      rtm_vence: null,
      conductores: [{ repartidor_id: "r2", por_defecto: true }],
      activo: true,
    });
    const clave = opciones.params.header["Idempotency-Key"];
    expect(clave).toMatch(/^[0-9a-f-]{36}$/);
    expect(POST.mock.calls[1][1].params.header["Idempotency-Key"]).toBe(clave);
    // Con otra placa es otra intención: otra clave (WR-02).
    await userEvent.clear(placa);
    await userEvent.type(placa, "XYZ34E");
    await userEvent.click(guardar);
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(3));
    expect(POST.mock.calls[2][1].body.placa).toBe("XYZ34E");
    expect(POST.mock.calls[2][1].params.header["Idempotency-Key"]).not.toBe(clave);
  });

  it("cada apertura del diálogo usa una clave nueva", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    PATCH.mockResolvedValue({ data: vehiculo({ capacidad: 50 }), response: new Response() });
    abrir();
    for (const capacidad of ["50", "60"]) {
      await userEvent.click((await screen.findAllByRole("button", { name: "Editar ABC12D" }))[0]);
      const dialogo = await screen.findByRole("dialog", { name: "Editar vehículo" });
      const campo = within(dialogo).getByLabelText("Capacidad en bultos");
      await userEvent.clear(campo);
      await userEvent.type(campo, capacidad);
      await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    }
    expect(PATCH).toHaveBeenCalledTimes(2);
    const [a, b] = PATCH.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(a).not.toBe(b);
  });

  it("editar manda solo lo que cambió y el propietario completo", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    PATCH.mockResolvedValue({ data: vehiculo(), response: new Response() });
    abrir();
    await userEvent.click((await screen.findAllByRole("button", { name: "Editar ABC12D" }))[0]);
    const dialogo = await screen.findByRole("dialog", { name: "Editar vehículo" });
    await userEvent.click(within(dialogo).getByRole("radio", { name: "Proveedor" }));
    await userEvent.type(within(dialogo).getByLabelText("Nombre del proveedor"), "Motos del Golfo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Quitar a Luis Mena" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(PATCH).toHaveBeenCalled());
    const [ruta, opciones] = PATCH.mock.calls[0];
    expect(ruta).toBe("/api/v1/vehiculos/{vehiculo_id}");
    expect(opciones.params.path).toEqual({ vehiculo_id: "v1" });
    expect(opciones.body).toEqual({
      propietario_tipo: "PROVEEDOR",
      propietario_repartidor_id: null,
      propietario_nombre: "Motos del Golfo",
      conductores: [{ repartidor_id: "r1", por_defecto: true }],
    });
    expect(await screen.findByText("Vehículo actualizado.")).toBeInTheDocument();
  });

  it("un 409 POR_DEFECTO_DUPLICADO se muestra junto a los conductores", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    PATCH.mockResolvedValue({
      data: undefined,
      error: { title: "POR_DEFECTO_DUPLICADO" },
      response: new Response(null, { status: 409 }),
    });
    abrir();
    await userEvent.click((await screen.findAllByRole("button", { name: "Editar ABC12D" }))[0]);
    const dialogo = await screen.findByRole("dialog", { name: "Editar vehículo" });
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Por defecto para Luis Mena" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    const grupo = within(dialogo).getByRole("group", { name: "Conductores autorizados" });
    expect(await within(grupo).findByText("El repartidor ya tiene otro vehículo por defecto.")).toBeInTheDocument();
  });

  it("«Desactivar» pide confirmación antes de llamar a la API", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    PATCH.mockResolvedValue({ data: vehiculo({ activo: false }), response: new Response() });
    abrir();
    await userEvent.click((await screen.findAllByRole("button", { name: "Desactivar ABC12D" }))[0]);
    const confirmar = await screen.findByRole("alertdialog", { name: "Desactivar ABC12D" });
    expect(PATCH).not.toHaveBeenCalled();
    await userEvent.click(within(confirmar).getByRole("button", { name: "Volver" }));
    expect(PATCH).not.toHaveBeenCalled();
    await userEvent.click((await screen.findAllByRole("button", { name: "Desactivar ABC12D" }))[0]);
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Desactivar" }));
    await waitFor(() => expect(PATCH).toHaveBeenCalledOnce());
    expect(PATCH.mock.calls[0][1].body).toEqual({ activo: false });
    expect(PATCH.mock.calls[0][1].params.header["Idempotency-Key"]).toBeTruthy();
    expect(await screen.findByText("Vehículo ABC12D desactivado.")).toBeInTheDocument();
  });

  it("abrir otro diálogo mientras se desactiva no pierde el resultado (WR-10)", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    let responderPatch: (v: unknown) => void = () => undefined;
    PATCH.mockReturnValue(new Promise((r) => (responderPatch = r)));
    abrir();
    await userEvent.click((await screen.findAllByRole("button", { name: "Desactivar ABC12D" }))[0]);
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Desactivar" }));
    await waitFor(() => expect(PATCH).toHaveBeenCalledOnce());
    // Mientras la API responde, la fila no deja desactivar de nuevo ni editar ese vehículo.
    for (const b of screen.getAllByRole("button", { name: "Desactivar ABC12D" })) expect(b).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Editar ABC12D" })) expect(b).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Nuevo vehículo" }));
    await screen.findByRole("dialog", { name: "Nuevo vehículo" });
    responderPatch({
      data: undefined,
      error: { title: "HOJA_NO_ABIERTA", detail: "x" },
      response: new Response(null, { status: 409 }),
    });
    expect(await screen.findByText("La hoja de ruta ya no está abierta.")).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Nuevo vehículo" })).toBeInTheDocument();
  });

  describe("relación de vehículos", () => {
    const clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    beforeEach(() => {
      URL.createObjectURL = vi.fn(() => "blob:x");
      URL.revokeObjectURL = vi.fn();
      clic.mockClear();
    });

    it("«Descargar relación de vehículos» pide el XLSX con los filtros de la lista", async () => {
      responder(undefined, {
        "/api/v1/vehiculos/relacion.xlsx": { data: new Blob(["x"]), response: new Response(null) },
      });
      abrir("/consola/rutas/vehiculos?estado=activo&documentos=por_vencer");
      await userEvent.click(await screen.findByRole("button", { name: "Descargar relación de vehículos" }));
      await waitFor(() => expect(clic).toHaveBeenCalledOnce());
      const [, opciones] = GET.mock.calls.find((c) => c[0] === "/api/v1/vehiculos/relacion.xlsx")!;
      expect(opciones.parseAs).toBe("blob");
      expect(opciones.params.query).toEqual({ estado: "activo", documentos: "por_vencer" });
    });
  });

  it("cargando muestra el estado de carga", async () => {
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/vehiculos" ? new Promise(() => undefined) : { data: [] }));
    abrir();
    expect(await screen.findByText("Cargando…")).toBeInTheDocument();
  });

  it("vacío sin filtros pide registrar el primer vehículo", async () => {
    responder({ data: [] });
    abrir();
    expect(await screen.findByText("Aún no hay vehículos")).toBeInTheDocument();
  });

  it("vacío con filtros ofrece limpiarlos", async () => {
    responder({ data: [] });
    abrir("/consola/rutas/vehiculos?documentos=por_vencer");
    expect(await screen.findByText("Ningún vehículo coincide")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Limpiar filtros" })[1]);
    await waitFor(() => expect(screen.getByTestId("ubicacion").textContent).toBe("/consola/rutas/vehiculos"));
  });

  it("error con «Reintentar» vuelve a consultar", async () => {
    let falla = true;
    responder(() => (falla ? { data: undefined, error: { title: "ERROR" }, response: { status: 500 } } : { data: [vehiculo()] }));
    abrir();
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar los vehículos/);
    falla = false;
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("table", { name: "Vehículos" })).toBeInTheDocument();
  });

  it("sin conexión las escrituras y la descarga quedan deshabilitadas", async () => {
    permisos = ["vehiculos.editar"];
    responder();
    abrir();
    await screen.findAllByRole("button", { name: "Editar ABC12D" });
    act(() => onlineManager.setOnline(false));
    expect(screen.getByRole("button", { name: "Nuevo vehículo" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Editar ABC12D" })) expect(b).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Desactivar ABC12D" })) expect(b).toBeDisabled();
    expect(screen.getByRole("button", { name: "Descargar relación de vehículos" })).toBeDisabled();
    expect(screen.getByText(/no están disponibles sin conexión/)).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder();
    abrir();
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});
