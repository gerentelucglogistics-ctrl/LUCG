import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Equivalencias from "./Equivalencias";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const REPARTIDORES = [
  { id: "r1", nombre: "Ana Pérez", tipo_documento: "CC", numero_documento: "1", activo: true, sin_documento: false },
  { id: "r2", nombre: "Luis Gómez", tipo_documento: null, numero_documento: null, activo: true, sin_documento: true },
  { id: "r3", nombre: "Inactivo Uno", tipo_documento: null, numero_documento: null, activo: false, sin_documento: true },
];
const CONTEOS = { PENDIENTE: 2, CONFIRMADA: 1, NO_LIQUIDABLE: 0 };

function eq(id: string, extra: object = {}) {
  return {
    id,
    cuenta_id: "c1",
    da: `da ${id}`,
    entregas: 7,
    estado: "PENDIENTE",
    repartidor_id: null,
    sugerencia: { repartidor_id: "r1", nombre: "Ana Pérez", distancia: 2 },
    motivo: null,
    confirmado_por: null,
    confirmado_en: null,
    ...extra,
  };
}
const pagina = (items: object[]) => ({ total: items.length, posicion: 0, limite: 50, conteos: CONTEOS, items });

let pendientes: object[];
let confirmadas: object[];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  pendientes = [eq("e1"), eq("e2", { sugerencia: null })];
  confirmadas = [eq("e3", { estado: "CONFIRMADA", repartidor_id: "r2", sugerencia: null })];
  GET.mockImplementation(async (ruta: string, op?: { params?: { query?: { estado?: string } } }) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/repartidores") return { data: REPARTIDORES };
    if (ruta === "/api/v1/equivalencias") {
      return { data: pagina(op?.params?.query?.estado === "CONFIRMADA" ? confirmadas : pendientes) };
    }
    return { data: {} };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

async function elegir(etiqueta: string, texto: string) {
  const dialogo = screen.getByRole("dialog");
  await userEvent.click(within(dialogo).getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: texto }));
}

const fila = (id: string) => screen.getAllByTestId(`equivalencia-${id}`)[0]!;

describe("Equivalencias", () => {
  it("lista los pendientes con sugerencia, distancia, entregas y los conteos de las pestañas", async () => {
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    expect((await screen.findAllByText("da e1")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Ana Pérez (distancia 2)").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin sugerencia").length).toBeGreaterThan(0);
    expect(screen.getByRole("tab", { name: "Pendientes (2)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Confirmadas (1)" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "No liquidables (0)" })).toBeInTheDocument();
    expect(GET).toHaveBeenCalledWith(
      "/api/v1/equivalencias",
      expect.objectContaining({ params: { query: expect.objectContaining({ cuenta_id: "c1", estado: "PENDIENTE" }) } }),
    );
  });

  it("Confirmar con la sugerencia manda el repartidor, avisa y vuelve a pedir la lista", async () => {
    POST.mockResolvedValue({ data: eq("e1", { estado: "CONFIRMADA", repartidor_id: "r1" }) });
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e1");
    const antes = GET.mock.calls.filter((c) => c[0] === "/api/v1/equivalencias").length;
    pendientes = [eq("e2", { sugerencia: null })];
    await userEvent.click(within(fila("e1")).getByRole("button", { name: "Confirmar" }));

    expect(POST).toHaveBeenCalledWith(
      "/api/v1/equivalencias/{equivalencia_id}/confirmar",
      expect.objectContaining({ params: { path: { equivalencia_id: "e1" } }, body: { repartidor_id: "r1" } }),
    );
    expect(await screen.findByText("Equivalencia confirmada. Los cargos se generan en unos segundos.")).toBeInTheDocument();
    await vi.waitFor(() => expect(screen.queryAllByText("da e1")).toHaveLength(0));
    expect(GET.mock.calls.filter((c) => c[0] === "/api/v1/equivalencias").length).toBeGreaterThan(antes);
  });

  it("sin sugerencia solo ofrece confirmar con otro y no liquidable", async () => {
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e2");
    const f = fila("e2");
    expect(within(f).queryByRole("button", { name: "Confirmar" })).toBeNull();
    expect(within(f).getByRole("button", { name: "Confirmar con otro repartidor" })).toBeInTheDocument();
    expect(within(f).getByRole("button", { name: "No liquidable" })).toBeInTheDocument();
  });

  it("Confirmar con otro repartidor ofrece solo los activos y manda el id elegido", async () => {
    POST.mockResolvedValue({ data: eq("e2", { estado: "CONFIRMADA", repartidor_id: "r2" }) });
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e2");
    await userEvent.click(within(fila("e2")).getByRole("button", { name: "Confirmar con otro repartidor" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Repartidor" }));
    expect(await screen.findByRole("option", { name: "Luis Gómez" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Inactivo Uno" })).toBeNull();
    await userEvent.click(screen.getByRole("option", { name: "Luis Gómez" }));
    await userEvent.click(screen.getByRole("button", { name: "Confirmar equivalencia" }));
    expect(POST).toHaveBeenCalledWith(
      "/api/v1/equivalencias/{equivalencia_id}/confirmar",
      expect.objectContaining({ body: { repartidor_id: "r2" } }),
    );
  });

  it("«Volver a equivalencias» descarta la elección: al abrir otra fila no queda nada elegido", async () => {
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e2");
    await userEvent.click(within(fila("e1")).getByRole("button", { name: "Confirmar con otro repartidor" }));
    await elegir("Repartidor", "Luis Gómez");
    expect(screen.getByRole("button", { name: "Confirmar equivalencia" })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Volver a equivalencias" }));
    await userEvent.click(within(fila("e2")).getByRole("button", { name: "Confirmar con otro repartidor" }));
    expect(await screen.findByRole("button", { name: "Confirmar equivalencia" })).toBeDisabled();
    expect(within(screen.getByRole("dialog")).getByRole("combobox", { name: "Repartidor" })).not.toHaveTextContent("Luis Gómez");
  });

  it("«Volver a equivalencias» al reasignar descarta la elección y el motivo", async () => {
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1&estado=CONFIRMADA" });
    expect((await screen.findAllByText("Luis Gómez")).length).toBeGreaterThan(0);
    await userEvent.click(within(fila("e3")).getByRole("button", { name: "Reasignar" }));
    await elegir("Repartidor", "Ana Pérez");
    await userEvent.type(within(screen.getByRole("dialog")).getByLabelText("Motivo"), "Era otra persona");
    await userEvent.click(screen.getByRole("button", { name: "Volver a equivalencias" }));
    await userEvent.click(within(fila("e3")).getByRole("button", { name: "Reasignar" }));
    const dialogo = await screen.findByRole("dialog");
    expect(within(dialogo).getByLabelText("Motivo")).toHaveValue("");
    expect(within(dialogo).getByRole("button", { name: "Reasignar" })).toBeDisabled();
  });

  it("No liquidable no deja confirmar con 9 caracteres y con 10 manda el motivo", async () => {
    POST.mockResolvedValue({ data: eq("e1", { estado: "NO_LIQUIDABLE" }) });
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e1");
    await userEvent.click(within(fila("e1")).getByRole("button", { name: "No liquidable" }));
    const dialogo = screen.getByRole("alertdialog");
    const confirmar = within(dialogo).getByRole("button", { name: "Marcar como no liquidable" });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "123456789");
    expect(confirmar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "0");
    expect(confirmar).toBeEnabled();
    await userEvent.click(confirmar);
    expect(POST).toHaveBeenCalledWith(
      "/api/v1/equivalencias/{equivalencia_id}/no-liquidable",
      expect.objectContaining({ params: { path: { equivalencia_id: "e1" } }, body: { motivo: "1234567890" } }),
    );
  });

  it("Reasignar en Confirmadas pide motivo y repartidor, o sin repartidor", async () => {
    POST.mockResolvedValue({ data: eq("e3", { estado: "CONFIRMADA", repartidor_id: null }) });
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1&estado=CONFIRMADA" });
    expect((await screen.findAllByText("Luis Gómez")).length).toBeGreaterThan(0);
    await userEvent.click(within(fila("e3")).getByRole("button", { name: "Reasignar" }));
    const dialogo = screen.getByRole("dialog");
    const boton = within(dialogo).getByRole("button", { name: "Reasignar" });
    expect(boton).toBeDisabled();
    await elegir("Repartidor", "Sin repartidor");
    expect(boton).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Era otra persona");
    expect(boton).toBeEnabled();
    await userEvent.click(boton);
    expect(POST).toHaveBeenCalledWith(
      "/api/v1/equivalencias/{equivalencia_id}/reasignar",
      expect.objectContaining({ body: { repartidor_id: null, motivo: "Era otra persona" } }),
    );
  });

  it("un 409 de la API se muestra con su detalle", async () => {
    POST.mockResolvedValue({
      error: { title: "EQUIVALENCIA_YA_CONFIRMADA", detail: "La equivalencia ya está confirmada: use reasignar" },
      response: { status: 409 },
    });
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e1");
    await userEvent.click(within(fila("e1")).getByRole("button", { name: "Confirmar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("La equivalencia ya está confirmada: use reasignar");
  });

  it("sin conexión deshabilita las acciones y lo explica", async () => {
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e1");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    for (const b of within(fila("e1")).getAllByRole("button")) expect(b).toBeDisabled();
  });

  it("nunca confirma sin un clic: cargar la lista no llama a ningún POST", async () => {
    renderConConsulta(<Equivalencias />, { ruta: "/?cuenta=c1" });
    await screen.findAllByText("da e1");
    expect(POST).not.toHaveBeenCalled();
  });
});
