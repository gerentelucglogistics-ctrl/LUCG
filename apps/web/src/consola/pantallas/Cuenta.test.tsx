import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Cuenta from "./Cuenta";

const GET = vi.fn();
const PATCH = vi.fn();
const PUT = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
    PUT: (...a: unknown[]) => PUT(...a),
  },
}));

const ALIADA = {
  id: "c1",
  nombre: "IMILE",
  tipo: "ALIADO",
  estado: "ACTIVA",
  contrato_vigente: true,
  clausula_transmision: null,
  clausula_pendiente: true,
  nit: "900111222",
  contacto: { nombre: "Ana", telefono: "300", correo: "ana@imile.test" },
  contrato: null,
};

function renderFicha() {
  return renderConConsulta(
    <Routes>
      <Route path="/consola/cuentas/:id" element={<Cuenta />} />
    </Routes>,
    { ruta: "/consola/cuentas/c1" },
  );
}

beforeEach(() => {
  GET.mockReset();
  PATCH.mockReset();
  PUT.mockReset();
  GET.mockResolvedValue({ data: ALIADA });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Ficha de cuenta", () => {
  it("muestra la pestaña Datos con nombre, NIT y contacto", async () => {
    renderFicha();
    expect(await screen.findByRole("heading", { name: "IMILE" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Datos" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Contratos" })).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre")).toHaveValue("IMILE");
    expect(screen.getByLabelText("NIT")).toHaveValue("900111222");
    expect(screen.getByLabelText("Correo de contacto")).toHaveValue("ana@imile.test");
  });

  it("el PATCH lleva solo lo que cambió", async () => {
    PATCH.mockResolvedValue({ data: ALIADA });
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    const guardar = screen.getByRole("button", { name: "Guardar datos" });
    expect(guardar).toBeDisabled();
    const nit = screen.getByLabelText("NIT");
    await userEvent.clear(nit);
    await userEvent.type(nit, "900333444");
    await userEvent.click(guardar);
    expect(PATCH).toHaveBeenCalledWith(
      "/api/v1/cuentas/{cuenta_id}",
      expect.objectContaining({ body: { nit: "900333444" }, params: expect.objectContaining({ path: { cuenta_id: "c1" } }) }),
    );
    expect(await screen.findByText("Datos guardados.")).toBeInTheDocument();
  });

  it("un aliado sin cláusula muestra el aviso y registra versión y fecha de firma", async () => {
    PUT.mockResolvedValue({ data: ALIADA });
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    expect(screen.getAllByText("Falta cláusula de transmisión").length).toBeGreaterThan(0);
    const registrar = screen.getByRole("button", { name: "Registrar cláusula" });
    expect(registrar).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Versión"), "v1");
    await userEvent.type(screen.getByLabelText("Firmada el"), "2026-11-30");
    await userEvent.click(registrar);
    expect(PUT).toHaveBeenCalledWith(
      "/api/v1/cuentas/{cuenta_id}/clausula-transmision",
      expect.objectContaining({ body: { version: "v1", firmada_el: "2026-11-30" } }),
    );
    expect(await screen.findByText("Cláusula registrada.")).toBeInTheDocument();
  });

  it("un aliado con cláusula muestra su versión y fecha, sin formulario", async () => {
    GET.mockResolvedValue({
      data: { ...ALIADA, clausula_pendiente: false, clausula_transmision: { version: "v2", firmada_el: "2026-10-01" } },
    });
    renderFicha();
    expect(await screen.findByText("Versión v2, firmada el 2026-10-01.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar cláusula" })).toBeNull();
  });

  it("una cuenta que no es aliado no muestra la cláusula", async () => {
    GET.mockResolvedValue({ data: { ...ALIADA, tipo: "DIRECTO", clausula_pendiente: false } });
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    expect(screen.queryByText("Cláusula de transmisión")).toBeNull();
  });

  it("404 muestra «No encontramos esa cuenta» con enlace para volver", async () => {
    GET.mockResolvedValue({ error: { title: "CUENTA_NO_ENCONTRADA" }, response: { status: 404 } });
    renderFicha();
    expect(await screen.findByText("No encontramos esa cuenta")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a cuentas" })).toHaveAttribute("href", "/consola/cuentas");
  });

  it("403 muestra «Sin permiso»", async () => {
    GET.mockResolvedValue({ error: { title: "PERMISO" }, response: { status: 403 } });
    renderFicha();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión deshabilita guardar", async () => {
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    await userEvent.type(screen.getByLabelText("Nombre"), " SA");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findAllByText("Las acciones no están disponibles sin conexión.")).not.toHaveLength(0);
    expect(screen.getByRole("button", { name: "Guardar datos" })).toBeDisabled();
  });
});
