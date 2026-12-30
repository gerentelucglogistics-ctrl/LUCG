import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DialogoCorregirPeso, type EnvioDelPeso } from "./DialogoCorregirPeso";

const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { POST: (...a: unknown[]) => POST(...a) }, supabase: {} }));

const RUTA = "/api/v1/bodega/pesos";
const ENVIO: EnvioDelPeso = { id: "e1", guia: "LUCG-0001", peso: "4.000", origen: "DECLARADO", bultos: 1 };
const salida = (precio: unknown = null) => ({
  data: { envio_id: "e1", guia_lucg: "LUCG-0001", peso_kg: "7.200", precio },
  response: new Response(),
});
const rechazo = (status: number, title: string) => ({ error: { title }, response: { status } });

const alCerrar = vi.fn();
const alGuardado = vi.fn();
const pintar = (cambios: Partial<EnvioDelPeso> = {}) =>
  renderConConsulta(<DialogoCorregirPeso envio={{ ...ENVIO, ...cambios }} alCerrar={alCerrar} alGuardado={alGuardado} />);
const campo = () => screen.getByRole("textbox", { name: "Peso total (kg)" });
const guardar = () => screen.getByRole("button", { name: "Guardar peso" });
async function escribir(valor: string) {
  await userEvent.clear(campo());
  if (valor) await userEvent.type(campo(), valor);
}

beforeEach(() => {
  POST.mockReset();
  alCerrar.mockReset();
  alGuardado.mockReset();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("DialogoCorregirPeso", () => {
  it("muestra la guía y el peso actual, sin hablar de precio ni de tarifa (T-5.1-50)", () => {
    pintar();
    const dialogo = screen.getByRole("dialog", { name: "Corregir peso" });
    expect(dialogo).toHaveAccessibleDescription("Guía LUCG-0001");
    expect(campo()).toHaveValue("4");
    expect(screen.getByText("Peso actual: 4 kg, declarado.")).toBeInTheDocument();
    expect(screen.queryByText(/bultos juntos/)).not.toBeInTheDocument();
    expect(dialogo).not.toHaveTextContent(/precio|tarifa/i);
  });

  it("sin peso el campo empieza vacío y lo dice", () => {
    pintar({ peso: null, origen: null });
    expect(campo()).toHaveValue("");
    expect(screen.getByText("Sin peso registrado.")).toBeInTheDocument();
  });

  it("con varios bultos pide pesarlos juntos", () => {
    pintar({ bultos: 3 });
    expect(screen.getByText("Pesa los 3 bultos juntos o suma sus pesos.")).toBeInTheDocument();
  });

  it("«7,2» viaja como texto, con clave, y sin precio solo dice el peso", async () => {
    POST.mockResolvedValue(salida());
    pintar();
    await escribir("7,2");
    await userEvent.click(guardar());
    await waitFor(() => expect(alGuardado).toHaveBeenCalled());
    const [ruta, pedido] = POST.mock.calls[0];
    expect(ruta).toBe(RUTA);
    expect(pedido.body).toEqual({ envio_id: "e1", peso: "7,2" });
    expect(pedido.params.header["Idempotency-Key"]).toEqual(expect.any(String));
    expect(alGuardado.mock.calls[0][0]).toBe("Peso guardado: 7,2 kg.");
  });

  it("si la API manda el precio, el resultado lo dice", async () => {
    POST.mockResolvedValue(salida({ anterior: 8000, nuevo: 9500, en_lista_confirmada: false }));
    pintar();
    await escribir("7,2");
    await userEvent.click(guardar());
    await waitFor(() => expect(alGuardado).toHaveBeenCalled());
    expect(alGuardado.mock.calls[0][0]).toBe("Peso guardado: 7,2 kg. Precio: $ 8.000 → $ 9.500.");
  });

  it("vacío no viaja: la falta sale junto al campo", async () => {
    pintar({ peso: null, origen: null });
    await userEvent.click(guardar());
    expect(campo()).toHaveAccessibleDescription(/Escribe un peso mayor que 0, por ejemplo 4,5\./);
    expect(POST).not.toHaveBeenCalled();
  });

  it("PESO_INVALIDO sale junto al campo y conserva lo escrito", async () => {
    POST.mockResolvedValue(rechazo(422, "PESO_INVALIDO"));
    pintar();
    await escribir("4.500");
    await userEvent.click(guardar());
    await waitFor(() => expect(campo()).toHaveAttribute("aria-invalid", "true"));
    expect(campo()).toHaveAccessibleDescription(/Escribe un peso mayor que 0/);
    expect(campo()).toHaveValue("4.500");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(alGuardado).not.toHaveBeenCalled();
  });

  it("un fallo conserva el peso y reintentar usa la misma clave", async () => {
    POST.mockResolvedValueOnce(rechazo(500, "ERROR")).mockResolvedValueOnce(salida());
    pintar();
    await escribir("7,2");
    await userEvent.click(guardar());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos guardar el peso. Revisa la conexión e inténtalo de nuevo.",
    );
    expect(campo()).toHaveValue("7,2");
    await userEvent.click(guardar());
    await waitFor(() => expect(alGuardado).toHaveBeenCalled());
    const [primera, segunda] = POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(segunda).toBe(primera);
  });

  it("mientras guarda el botón queda ocupado y no se envía dos veces", async () => {
    POST.mockReturnValue(new Promise(() => {}));
    pintar();
    await userEvent.click(guardar());
    await waitFor(() => expect(guardar()).toBeDisabled());
    await userEvent.click(guardar());
    expect(POST).toHaveBeenCalledTimes(1);
  });

  it("mientras guarda no se puede cerrar: el peso pudo quedar guardado", async () => {
    let responder: (r: unknown) => void = () => undefined;
    POST.mockReturnValue(new Promise((r) => (responder = r)));
    pintar();
    await escribir("7,2");
    await userEvent.click(guardar());
    await waitFor(() => expect(screen.getByRole("button", { name: "Cancelar" })).toBeDisabled());
    await userEvent.keyboard("{Escape}");
    expect(alCerrar).not.toHaveBeenCalled();
    responder(salida());
    await waitFor(() => expect(alGuardado).toHaveBeenCalled());
  });

  it("sin conexión no deja guardar y lo avisa; «Cancelar» cierra", async () => {
    act(() => onlineManager.setOnline(false));
    pintar();
    expect(guardar()).toBeDisabled();
    expect(screen.getByText(/no están disponibles sin conexión/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(alCerrar).toHaveBeenCalled();
  });
});
