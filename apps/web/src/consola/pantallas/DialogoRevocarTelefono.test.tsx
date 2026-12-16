import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import DialogoRevocarTelefono from "./DialogoRevocarTelefono";

const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: vi.fn(), POST: (...a: unknown[]) => POST(...a) },
}));

const ANA = { id: "r1", nombre: "Ana Pérez" };
const REVOCADO = {
  data: { id: "d1", repartidor_id: "r1", estado: "REVOCADO", motivo_revocacion: "COORDINADOR", revocado_en: "2026-12-16T13:00:00Z" },
};

function abrir() {
  const alCerrar = vi.fn();
  const alRevocado = vi.fn();
  renderConConsulta(<DialogoRevocarTelefono repartidor={ANA} alCerrar={alCerrar} alRevocado={alRevocado} />);
  return { alCerrar, alRevocado, motivo: screen.getByLabelText("Motivo"), revocar: screen.getByRole("button", { name: "Revocar" }) };
}

beforeEach(() => POST.mockReset());
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("DialogoRevocarTelefono", () => {
  it("explica el efecto con texto neutro", () => {
    abrir();
    expect(screen.getByText("El teléfono no podrá registrar nada nuevo. Lo que ya tenga sin subir se recibirá.")).toBeInTheDocument();
    expect(screen.getByText("Ana Pérez")).toBeInTheDocument();
  });

  it("no habilita «Revocar» con 9 caracteres y sí con 10", async () => {
    const { motivo, revocar } = abrir();
    await userEvent.type(motivo, "123456789");
    expect(revocar).toBeDisabled();
    await userEvent.type(motivo, "0");
    expect(revocar).toBeEnabled();
  });

  it("hace el POST con el motivo y la misma clave al reintentar", async () => {
    POST.mockResolvedValueOnce({ error: { title: "ERROR_RED" }, response: { status: 503 } }).mockResolvedValueOnce(REVOCADO);
    const { motivo, revocar, alRevocado } = abrir();
    await userEvent.type(motivo, "  Cambio de equipo  ");
    await userEvent.click(revocar);
    expect(await screen.findByRole("alert")).toHaveTextContent("No se pudo revocar el teléfono. Inténtalo de nuevo.");
    expect(alRevocado).not.toHaveBeenCalled();

    await userEvent.click(revocar);
    await vi.waitFor(() => expect(alRevocado).toHaveBeenCalledTimes(1));
    expect(POST).toHaveBeenCalledTimes(2);
    const [primera, segunda] = POST.mock.calls.map((c) => c[1]);
    expect(primera).toEqual({
      params: { path: { repartidor_id: "r1" }, header: { "Idempotency-Key": expect.any(String) } },
      body: { motivo: "Cambio de equipo" },
    });
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
  });

  it("un 409 SIN_TELEFONO_ACTIVO muestra su texto", async () => {
    POST.mockResolvedValue({
      error: { title: "SIN_TELEFONO_ACTIVO", detail: "No hay teléfono activo" },
      response: { status: 409 },
    });
    const { motivo, revocar, alRevocado } = abrir();
    await userEvent.type(motivo, "Perdió el equipo");
    await userEvent.click(revocar);
    expect(await screen.findByRole("alert")).toHaveTextContent("El repartidor ya no tiene un teléfono activo. Revisa la lista.");
    expect(alRevocado).not.toHaveBeenCalled();
  });

  it("sin conexión lo dice y no deja revocar", async () => {
    act(() => onlineManager.setOnline(false));
    const { motivo, revocar } = abrir();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    await userEvent.type(motivo, "Cambio de equipo");
    expect(revocar).toBeDisabled();
  });

  it("no usa lenguaje de sanción (PR-11)", () => {
    abrir();
    expect(screen.getByRole("dialog").textContent).not.toMatch(/sanci|falta|castigo/i);
  });
});
