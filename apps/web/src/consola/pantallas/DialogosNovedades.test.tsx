import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DialogoIntentoExtra, DialogoReintentar, DialogoReprogramar } from "./DialogosNovedades";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const NOVEDAD = { envio_id: "e1", guia: "LUCG-0001", reprogramar_hasta: "2026-12-21" as string | null };
const OK = { data: { envio_id: "e1", decision: "REPROGRAMAR", bultos: [] }, response: new Response() };
const rechazo = (title: string, status = 409, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...extra },
  response: new Response(null, { status }),
});

let alCerrar = vi.fn();
let alDecidir = vi.fn();
const props = () => ({ novedad: NOVEDAD, abierto: true, alCerrar, alDecidir });

const claves = () => POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  alCerrar = vi.fn();
  alDecidir = vi.fn();
  act(() => onlineManager.setOnline(true));
});

afterEach(() => act(() => onlineManager.setOnline(true)));

describe("DialogoReprogramar (D-08)", () => {
  it("sin fecha no deja enviar; con fecha manda REPROGRAMAR con la fecha acordada", async () => {
    POST.mockResolvedValue(OK);
    renderConConsulta(<DialogoReprogramar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByRole("button", { name: "Reprogramar" })).toBeDisabled();
    fireEvent.change(within(dialogo).getByLabelText("Fecha acordada"), { target: { value: "2026-12-20" } });
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reprogramar" }));
    expect(POST.mock.calls[0]![1].body).toEqual({ envio_id: "e1", decision: "REPROGRAMAR", fecha_acordada: "2026-12-20" });
    expect(alDecidir).toHaveBeenCalledWith("El envío LUCG-0001 quedó reprogramado.");
  });

  it("FECHA_ACORDADA_INVALIDA se muestra junto al campo de la fecha", async () => {
    POST.mockResolvedValue(rechazo("FECHA_ACORDADA_INVALIDA", 422));
    renderConConsulta(<DialogoReprogramar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    const campo = within(dialogo).getByLabelText("Fecha acordada");
    fireEvent.change(campo, { target: { value: "2027-02-01" } });
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reprogramar" }));
    expect(await within(dialogo).findByText("La fecha acordada debe estar entre hoy y los próximos 7 días.")).toBeInTheDocument();
    expect(campo).toHaveAttribute("aria-invalid", "true");
    expect(within(dialogo).queryByRole("alert")).not.toBeInTheDocument();
    expect(alDecidir).not.toHaveBeenCalled();
  });

  it("al reprogramar, el selector llega hasta reprogramar_hasta de la fila (D-15)", () => {
    renderConConsulta(<DialogoReprogramar {...props()} />);
    expect(within(screen.getByRole("dialog")).getByLabelText("Fecha acordada")).toHaveAttribute("max", "2026-12-21");
  });

  it("al reprogramar sin reprogramar_hasta no hay selector: dice que no queda fecha y no deja enviar", () => {
    renderConConsulta(<DialogoReprogramar {...props()} novedad={{ ...NOVEDAD, reprogramar_hasta: null }} />);
    const dialogo = screen.getByRole("dialog");
    expect(
      within(dialogo).getByText("No queda fecha dentro de la ventana; autoriza un intento extra o devuelve."),
    ).toBeInTheDocument();
    expect(within(dialogo).queryByLabelText("Fecha acordada")).not.toBeInTheDocument();
    expect(within(dialogo).getByRole("button", { name: "Reprogramar" })).toBeDisabled();
  });

  it("al reprogramar, si la API igual rechaza FECHA_FUERA_DE_VENTANA el error sale junto al campo y max no cambia", async () => {
    POST.mockResolvedValue(rechazo("FECHA_FUERA_DE_VENTANA", 409, { extra: { ventana_vence: "2026-12-19" } }));
    renderConConsulta(<DialogoReprogramar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    const campo = within(dialogo).getByLabelText("Fecha acordada");
    fireEvent.change(campo, { target: { value: "2026-12-21" } });
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reprogramar" }));
    expect(
      await within(dialogo).findByText(
        "La fecha acordada queda fuera de la ventana de intentos, que vence el 19 dic 2026. Elige una fecha hasta ese día.",
      ),
    ).toBeInTheDocument();
    expect(campo).toHaveAttribute("aria-invalid", "true");
    expect(campo).toHaveAttribute("max", "2026-12-21");
    expect(alDecidir).not.toHaveBeenCalled();
  });
});

describe("DialogoIntentoExtra (D-06)", () => {
  it("reintentar los mismos datos reusa la clave; otro motivo es otra intención", async () => {
    POST.mockResolvedValueOnce(rechazo("ERROR", 500)).mockResolvedValueOnce(rechazo("ERROR", 500)).mockResolvedValue(OK);
    renderConConsulta(<DialogoIntentoExtra {...props()} />);
    const dialogo = screen.getByRole("dialog");
    const boton = within(dialogo).getByRole("button", { name: "Autorizar intento extra" });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Cliente pidió otra visita");
    await userEvent.click(boton);
    await within(dialogo).findByText(/No pudimos registrar la decisión/);
    await userEvent.click(boton);
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), " hoy");
    await userEvent.click(boton);
    const [primera, segunda, tercera] = claves();
    expect(segunda).toBe(primera);
    expect(tercera).not.toBe(primera);
    expect(alDecidir).toHaveBeenCalledWith("Intento extra autorizado para el envío LUCG-0001.");
  });

  it("el motivo de solo espacios cuenta como vacío y el campo limita a 500 caracteres", async () => {
    renderConConsulta(<DialogoIntentoExtra {...props()} />);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByLabelText("Motivo")).toHaveAttribute("maxlength", "500");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "   ");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Autorizar intento extra" }));
    expect(within(dialogo).getByText("Escribe el motivo del intento extra.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });
});

describe("DialogoReintentar", () => {
  it("confirma y manda REINTENTAR sin motivo ni fecha", async () => {
    POST.mockResolvedValue(OK);
    renderConConsulta(<DialogoReintentar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    expect(dialogo).toHaveTextContent("El envío LUCG-0001 vuelve a quedar disponible");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reintentar" }));
    expect(POST.mock.calls[0]![1].body).toEqual({ envio_id: "e1", decision: "REINTENTAR" });
    expect(alDecidir).toHaveBeenCalledWith("El envío LUCG-0001 quedó disponible para asignar.");
  });

  it("NO_REINTENTABLE y SIN_NOVEDAD muestran su texto", async () => {
    POST.mockResolvedValueOnce(rechazo("NO_REINTENTABLE")).mockResolvedValueOnce(rechazo("SIN_NOVEDAD"));
    renderConConsulta(<DialogoReintentar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reintentar" }));
    expect(await within(dialogo).findByText("El envío sigue con el repartidor: se decide cuando vuelva a bodega.")).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reintentar" }));
    expect(await within(dialogo).findByText("El envío ya no tiene una novedad que decidir. Revisa la lista.")).toBeInTheDocument();
  });

  it("sin conexión avisa y no deja decidir; «Cancelar» cierra", async () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(<DialogoReintentar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByText("Las decisiones sobre novedades necesitan conexión.")).toBeInTheDocument();
    expect(within(dialogo).getByRole("button", { name: "Reintentar" })).toBeDisabled();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(alCerrar).toHaveBeenCalled();
  });

  it("cerrado no monta nada", () => {
    renderConConsulta(<DialogoReintentar {...props()} abierto={false} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
