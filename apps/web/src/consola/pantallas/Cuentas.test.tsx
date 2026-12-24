import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Cuentas from "./Cuentas";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
}));

const base = { contrato_vigente: true, clausula_transmision: null, usa_conector: false };
const IMILE = { ...base, id: "c1", nombre: "IMILE", tipo: "ALIADO", estado: "ACTIVA", clausula_pendiente: true, usa_conector: true };
const TIENDA = { ...base, id: "c2", nombre: "Tienda Norte", tipo: "TIENDA", estado: "INACTIVA", clausula_pendiente: false };
const OPCIONES = { modalidades: ["SERVICIO_PROPIO", "SUBCONTRATISTA"] };

function responder(cuentas: unknown[] = [IMILE, TIENDA]) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: cuentas };
    if (ruta === "/api/v1/cuentas/contratos/opciones") return { data: OPCIONES };
    return { data: {} };
  });
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  responder();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

/** Texto de la celda de una cuenta bajo una columna de la tabla. */
function celda(nombre: string, columna: string) {
  const tabla = screen.getByRole("table", { name: "Cuentas" });
  const titulos = within(tabla).getAllByRole("columnheader").map((t) => t.textContent);
  const fila = within(tabla).getByRole("link", { name: nombre }).closest("tr")!;
  return within(fila).getAllByRole("cell")[titulos.indexOf(columna)]!.textContent;
}

describe("Cuentas", () => {
  it("lista nombre, tipo, estado y la insignia de cláusula faltante con icono y texto", async () => {
    renderConConsulta(<Cuentas />);
    expect((await screen.findAllByText("IMILE")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Tienda").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Inactiva").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Falta cláusula de transmisión").length).toBeGreaterThan(0);
  });

  it("«Usa conector IMILE» sigue el dato de la API, no el nombre ni el tipo (D-02)", async () => {
    responder([
      { ...IMILE, id: "c3", nombre: "IMILE Directa", tipo: "DIRECTO", usa_conector: false },
      { ...IMILE, id: "c4", nombre: "Otra aliada", usa_conector: true },
    ]);
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("Otra aliada");
    expect(celda("IMILE Directa", "Usa conector IMILE")).toBe("No");
    expect(celda("Otra aliada", "Usa conector IMILE")).toBe("Sí");
  });

  it("sin usa_conector en la respuesta la celda muestra «—», nunca «No» (D-17)", async () => {
    responder([{ ...IMILE, usa_conector: undefined }]);
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("IMILE");
    expect(celda("IMILE", "Usa conector IMILE")).toBe("—");
  });

  it.each([
    ["/", "/consola/cuentas/c1"],
    ["/?cuenta=c1", "/consola/cuentas/c1?cuenta=c1"],
  ])("desde %s el enlace de la fila es %s (D-16)", async (ruta, href) => {
    renderConConsulta(<Cuentas />, { ruta });
    await screen.findAllByText("IMILE");
    for (const enlace of screen.getAllByRole("link", { name: "IMILE" })) expect(enlace).toHaveAttribute("href", href);
  });

  it("filtros tipo y estado viajan a la API desde la URL", async () => {
    renderConConsulta(<Cuentas />, { ruta: "/?tipo=ALIADO&estado=ACTIVA" });
    await screen.findAllByText("IMILE");
    expect(GET).toHaveBeenCalledWith("/api/v1/cuentas", { params: { query: { tipo: "ALIADO", estado: "ACTIVA" } } });
    expect(screen.getByRole("combobox", { name: "Tipo" })).toHaveTextContent("Aliado");
    expect(screen.getByRole("combobox", { name: "Estado" })).toHaveTextContent("Activa");
  });

  it("cargando muestra el esqueleto", () => {
    GET.mockReturnValue(new Promise(() => {}));
    renderConConsulta(<Cuentas />);
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("vacío invita a crear la primera cuenta", async () => {
    responder([]);
    renderConConsulta(<Cuentas />);
    expect(await screen.findByText("Crea la primera cuenta con “Nueva cuenta”.")).toBeInTheDocument();
  });

  it("error con Reintentar", async () => {
    GET.mockResolvedValue({ error: { title: "X" }, response: { status: 500 } });
    renderConConsulta(<Cuentas />);
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("403 muestra «Sin permiso»", async () => {
    GET.mockResolvedValue({ error: { title: "PERMISO" }, response: { status: 403 } });
    renderConConsulta(<Cuentas />);
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión deshabilita las escrituras y lo explica", async () => {
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("IMILE");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nueva cuenta" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Desactivar IMILE" })) expect(b).toBeDisabled();
  });

  it("OCASIONAL: el contrato inicial es obligatorio y se manda sin reglas", async () => {
    POST.mockResolvedValue({ data: { ...IMILE, id: "c9" } });
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("IMILE");
    await userEvent.click(screen.getByRole("button", { name: "Nueva cuenta" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("radio", { name: "Ocasional" }));
    const casilla = within(dialogo).getByRole("checkbox", { name: "Crear con contrato inicial" });
    expect(casilla).toBeDisabled();
    expect(casilla).toBeChecked();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Casa Uno");
    const guardar = within(dialogo).getByRole("button", { name: "Crear cuenta" });
    expect(guardar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Vigente desde"), "2026-12-01");
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Modalidad legal" }));
    await userEvent.click(await screen.findByRole("option", { name: /propio/i }));
    await userEvent.click(guardar);

    const [ruta, args] = POST.mock.calls[0]!;
    expect(ruta).toBe("/api/v1/cuentas");
    expect(args.body.contrato_inicial).toEqual({
      vigente_desde: "2026-12-01",
      modalidad_legal: "SERVICIO_PROPIO",
      operador_responsable: undefined,
    });
    expect(args.body.contrato_inicial.reglas).toBeUndefined();
    expect(args.params.header["Idempotency-Key"]).toEqual(expect.any(String));
    expect(await screen.findByText("Cuenta creada.")).toBeInTheDocument();
  });

  it("DIRECTO: el contrato inicial es opcional y sin marcarlo no se manda", async () => {
    POST.mockResolvedValue({ data: { ...IMILE, id: "c9" } });
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("IMILE");
    await userEvent.click(screen.getByRole("button", { name: "Nueva cuenta" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("radio", { name: "Directo" }));
    expect(within(dialogo).getByRole("checkbox", { name: "Crear con contrato inicial" })).toBeEnabled();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Cuenta Directa");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Crear cuenta" }));
    expect(POST.mock.calls[0]![1].body).toEqual({
      tipo: "DIRECTO",
      nombre: "Cuenta Directa",
      nit: undefined,
      contacto: undefined,
      contrato_inicial: undefined,
    });
  });

  it("422 con operador_responsable.nit se muestra junto al NIT del operador", async () => {
    POST.mockResolvedValue({
      error: { detail: [{ loc: ["body", "contrato_inicial", "operador_responsable", "nit"], msg: "NIT inválido" }] },
      response: { status: 422 },
    });
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("IMILE");
    await userEvent.click(screen.getByRole("button", { name: "Nueva cuenta" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("radio", { name: "Ocasional" }));
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Casa Dos");
    await userEvent.type(within(dialogo).getByLabelText("Vigente desde"), "2026-12-01");
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Modalidad legal" }));
    await userEvent.click(await screen.findByRole("option", { name: /subcontratista/i }));
    await userEvent.type(within(dialogo).getByLabelText("Razón social del operador"), "Operador SAS");
    await userEvent.type(within(dialogo).getByLabelText("NIT del operador"), "123");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Crear cuenta" }));
    expect(await within(dialogo).findByText("NIT inválido")).toBeInTheDocument();
    expect(within(dialogo).getByLabelText("NIT del operador")).toHaveAccessibleDescription("NIT inválido");
  });

  it("desactivar pide motivo, explica el efecto y llama a la API", async () => {
    POST.mockResolvedValue({ data: { ...IMILE, estado: "INACTIVA" } });
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("IMILE");
    await userEvent.click(screen.getAllByRole("button", { name: "Desactivar IMILE" })[0]!);
    const dialogo = screen.getByRole("dialog");
    expect(
      within(dialogo).getByText(
        "La cuenta no podrá importar ni crear envíos nuevos. Lo que ya está en bodega o en ruta sigue. Sus usuarios perderán el acceso.",
      ),
    ).toBeInTheDocument();
    const confirmar = within(dialogo).getByRole("button", { name: "Desactivar" });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "corto");
    expect(confirmar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), " motivo largo");
    await userEvent.click(confirmar);
    expect(POST).toHaveBeenCalledWith(
      "/api/v1/cuentas/{cuenta_id}/desactivar",
      expect.objectContaining({ body: { motivo: "corto motivo largo" } }),
    );
    expect(await screen.findByText("Cuenta desactivada.")).toBeInTheDocument();
  });

  it("reactivar una cuenta inactiva llama a /reactivar", async () => {
    POST.mockResolvedValue({ data: TIENDA });
    renderConConsulta(<Cuentas />);
    await screen.findAllByText("Tienda Norte");
    await userEvent.click(screen.getAllByRole("button", { name: "Reactivar Tienda Norte" })[0]!);
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "se resolvió el pago");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reactivar" }));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/cuentas/{cuenta_id}/reactivar");
    expect(await screen.findByText("Cuenta reactivada.")).toBeInTheDocument();
  });
});
