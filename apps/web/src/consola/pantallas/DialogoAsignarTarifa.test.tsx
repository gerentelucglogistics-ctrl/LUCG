import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DialogoAsignarTarifa, type AlcanceAsignacion } from "./DialogoAsignarTarifa";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

// Montos ficticios.
const EFECTO = "/api/v1/tarifas/asignacion/efecto";
const ASIGNAR = "/api/v1/tarifas/asignacion";
const PROPIA = { id: "t1", general: false, vigente_desde: "2027-01-01", vigente_hasta: null, base: 8000 };
const GENERAL = { id: "t2", general: true, vigente_desde: "2027-02-01", vigente_hasta: null, base: 9000 };
const UNO: AlcanceAsignacion = {
  tipo: "UNO",
  envioId: "e1",
  cuentaId: "c1",
  guia: "LUCG-0001",
  aceptado: "2027-01-05",
  provisional: false,
  sinMunicipio: false,
};
const VARIOS: AlcanceAsignacion = { tipo: "VARIOS", cuentaId: "c1", cuenta: "Tienda Uno" };
const MOTIVO = "Acordado con la cuenta";

const ok = (data: unknown) => ({ data, response: new Response() });
const rechazo = (status: number, title: string) => ({ error: { title }, response: { status } });

/** Respuestas de POST por ruta, en orden; la última se repite. */
function postear(porRuta: Record<string, unknown[]>) {
  const colas = Object.fromEntries(Object.entries(porRuta).map(([k, v]) => [k, [...v]]));
  POST.mockImplementation(async (ruta: string) => {
    const cola = colas[ruta] ?? [];
    return cola.length > 1 ? cola.shift() : cola[0];
  });
}
const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);
const efecto = (total: number, huella = "h1", envios = 1) => ok({ envios, total, huella });

const alCerrar = vi.fn();
const alAsignada = vi.fn();
function pintar(alcance: AlcanceAsignacion = UNO, opciones = [PROPIA]) {
  GET.mockResolvedValue(ok(opciones));
  return renderConConsulta(<DialogoAsignarTarifa alcance={alcance} alCerrar={alCerrar} alAsignada={alAsignada} />);
}
const boton = () => screen.getByRole("button", { name: "Asignar tarifa" });
const motivo = () => screen.getByRole("textbox", { name: "Motivo" });

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  alCerrar.mockReset();
  alAsignada.mockReset();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("DialogoAsignarTarifa", () => {
  it("con una sola opción viene elegida y muestra el precio que quedará antes de guardar (D-12)", async () => {
    postear({ [EFECTO]: [efecto(11500)] });
    pintar();
    expect(screen.getByText("Guía LUCG-0001, aceptada el 5 ene 2027.")).toBeInTheDocument();
    expect(await screen.findByText("Precio: $ 11.500")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Tarifa" })).toHaveTextContent("Desde el 1 ene 2027 · $ 8.000 base");
    expect(llamadas(EFECTO)[0].body).toEqual({ alcance: { envio_id: "e1" }, tarifa_id: "t1" });
    expect(screen.queryByText(/sin municipio/)).not.toBeInTheDocument();
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("con varias opciones hay que elegir; al elegir sale el efecto", async () => {
    postear({ [EFECTO]: [efecto(9000)] });
    pintar(UNO, [PROPIA, GENERAL]);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Tarifa" })).toBeEnabled());
    await userEvent.type(motivo(), MOTIVO);
    await userEvent.click(boton());
    expect(screen.getByRole("combobox", { name: "Tarifa" })).toHaveAccessibleDescription("Elige la tarifa.");
    expect(llamadas(EFECTO)).toHaveLength(0);
    await userEvent.click(screen.getByRole("combobox", { name: "Tarifa" }));
    await userEvent.click(await screen.findByRole("option", { name: "Tarifa general desde el 1 feb 2027 · $ 9.000 base" }));
    expect(await screen.findByText("Precio: $ 9.000")).toBeInTheDocument();
    expect(llamadas(EFECTO)[0].body.tarifa_id).toBe("t2");
  });

  it("varios: el número y el total son los del efecto y el alcance es la cuenta", async () => {
    postear({ [EFECTO]: [efecto(336000, "h9", 42)], [ASIGNAR]: [ok({ envios: 42, total: 336000 })] });
    pintar(VARIOS);
    expect(await screen.findByText("Total de los 42 envíos: $ 336.000")).toBeInTheDocument();
    expect(screen.getByText("Se asigna la misma tarifa a 42 envíos sin tarifa de Tienda Uno.")).toBeInTheDocument();
    expect(screen.getByText("A un envío sin municipio se le aplica el precio de todos los destinos.")).toBeInTheDocument();
    await userEvent.type(motivo(), MOTIVO);
    await userEvent.click(boton());
    await waitFor(() => expect(alAsignada).toHaveBeenCalledWith("Tarifa asignada a 42 envíos."));
    const [pedido] = llamadas(ASIGNAR);
    expect(pedido.body).toEqual({
      alcance: { cuenta_id: "c1", aviso: "SIN_TARIFA" },
      tarifa_id: "t1",
      motivo: MOTIVO,
      huella: "h9",
    });
    expect(pedido.params.header["Idempotency-Key"]).toEqual(expect.any(String));
  });

  it("varios: una tarifa que no le sirve a ninguno se dice y no se puede asignar", async () => {
    postear({ [EFECTO]: [efecto(0, "h0", 0)] });
    pintar(VARIOS);
    expect(await screen.findByText("Esta tarifa no se puede asignar a ninguno de estos envíos.")).toBeInTheDocument();
    expect(screen.queryByText(/0 envíos/)).not.toBeInTheDocument();
    await userEvent.type(motivo(), MOTIVO);
    expect(boton()).toBeDisabled();
  });

  it("un envío sin municipio lo advierte", async () => {
    postear({ [EFECTO]: [efecto(8000)] });
    pintar({ ...UNO, sinMunicipio: true });
    expect(screen.getByText("A un envío sin municipio se le aplica el precio de todos los destinos.")).toBeInTheDocument();
    expect(await screen.findByText("Precio: $ 8.000")).toBeInTheDocument();
  });

  it("el motivo corto sale junto al campo y no viaja", async () => {
    postear({ [EFECTO]: [efecto(8000)] });
    pintar();
    await screen.findByText("Precio: $ 8.000");
    await userEvent.type(motivo(), "corto");
    await userEvent.click(boton());
    expect(motivo()).toHaveAttribute("aria-invalid", "true");
    expect(motivo()).toHaveAccessibleDescription("Escribe al menos 10 caracteres.");
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("tras un fallo conserva tarifa y motivo, y reintentar usa la misma clave", async () => {
    postear({ [EFECTO]: [efecto(8000)], [ASIGNAR]: [rechazo(500, "ERROR"), ok({ envios: 1, total: 8000 })] });
    pintar();
    await screen.findByText("Precio: $ 8.000");
    await userEvent.type(motivo(), MOTIVO);
    await userEvent.click(boton());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos asignar la tarifa. Revisa la conexión e inténtalo de nuevo.",
    );
    expect(motivo()).toHaveValue(MOTIVO);
    expect(screen.getByRole("combobox", { name: "Tarifa" })).toHaveTextContent("Desde el 1 ene 2027");
    await userEvent.click(boton());
    await waitFor(() => expect(alAsignada).toHaveBeenCalledWith("Tarifa asignada a 1 envío."));
    const [primera, segunda] = llamadas(ASIGNAR).map((p) => p.params.header["Idempotency-Key"]);
    expect(segunda).toBe(primera);
  });

  it("EFECTO_CAMBIO vuelve a pedir el efecto y conserva el motivo", async () => {
    postear({
      [EFECTO]: [efecto(8000), efecto(9500, "h2")],
      [ASIGNAR]: [rechazo(409, "EFECTO_CAMBIO"), ok({ envios: 1, total: 9500 })],
    });
    pintar();
    await screen.findByText("Precio: $ 8.000");
    await userEvent.type(motivo(), MOTIVO);
    await userEvent.click(boton());
    expect(await screen.findByText("Precio: $ 9.500")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("Los envíos cambiaron mientras revisabas");
    expect(motivo()).toHaveValue(MOTIVO);
    await userEvent.click(boton());
    await waitFor(() => expect(alAsignada).toHaveBeenCalled());
    const [primera, segunda] = llamadas(ASIGNAR);
    expect(segunda.body.huella).toBe("h2");
    expect(segunda.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("si el efecto falla se dice y se puede reintentar", async () => {
    postear({ [EFECTO]: [rechazo(500, "ERROR"), efecto(8000)] });
    pintar();
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos asignar la tarifa.");
    expect(boton()).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Precio: $ 8.000")).toBeInTheDocument();
  });

  it("si las tarifas no cargan ofrece reintentar", async () => {
    postear({ [EFECTO]: [efecto(8000)] });
    GET.mockResolvedValue(rechazo(500, "ERROR"));
    renderConConsulta(<DialogoAsignarTarifa alcance={UNO} alCerrar={alCerrar} alAsignada={alAsignada} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar las tarifas.");
    GET.mockResolvedValue(ok([PROPIA]));
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Precio: $ 8.000")).toBeInTheDocument();
  });
});
