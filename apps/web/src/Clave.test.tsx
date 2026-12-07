import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Clave from "./Clave";
import { renderConConsulta } from "./consola/lib/prueba";

const auth = vi.hoisted(() => ({ getSession: vi.fn(), updateUser: vi.fn() }));
vi.mock("./lib", () => ({ supabase: { auth } }));

const ui = (
  <Routes>
    <Route path="/clave" element={<Clave />} />
    <Route path="/consola" element={<p>consola</p>} />
    <Route path="/login" element={<p>inicio de sesión</p>} />
  </Routes>
);

async function escribir(clave: string, repetida: string) {
  await userEvent.type(await screen.findByLabelText("Clave nueva"), clave);
  await userEvent.type(screen.getByLabelText("Repite la clave"), repetida);
  await userEvent.click(screen.getByRole("button", { name: "Guardar clave" }));
}

beforeEach(() => {
  auth.getSession.mockReset().mockResolvedValue({ data: { session: { access_token: "t" } }, error: null });
  auth.updateUser.mockReset().mockResolvedValue({ data: { user: {} }, error: null });
});

describe("Clave", () => {
  it("con sesión y claves iguales guarda la clave y lleva a la consola", async () => {
    renderConConsulta(ui, { ruta: "/clave" });
    await escribir("Clave-segura-123", "Clave-segura-123");
    expect(await screen.findByText("consola")).toBeInTheDocument();
    expect(auth.updateUser).toHaveBeenCalledWith({ password: "Clave-segura-123" });
  });

  it("claves distintas muestran el aviso sin llamar a la API", async () => {
    renderConConsulta(ui, { ruta: "/clave" });
    await escribir("Clave-segura-123", "Otra-clave-456");
    expect(await screen.findByText("Las claves no coinciden")).toBeInTheDocument();
    expect(auth.updateUser).not.toHaveBeenCalled();
  });

  it("sin sesión avisa que el enlace venció y enlaza al inicio de sesión", async () => {
    auth.getSession.mockResolvedValue({ data: { session: null }, error: null });
    renderConConsulta(ui, { ruta: "/clave" });
    expect(await screen.findByText("El enlace venció o ya se usó. Pide uno nuevo.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /iniciar sesión/i })).toHaveAttribute("href", "/login");
    expect(screen.queryByLabelText("Clave nueva")).not.toBeInTheDocument();
  });

  it("un error de Supabase muestra el aviso genérico", async () => {
    auth.updateUser.mockResolvedValue({ data: { user: null }, error: { code: "weak_password", message: "Password is weak" } });
    renderConConsulta(ui, { ruta: "/clave" });
    await escribir("abc", "abc");
    expect(
      await screen.findByText("No pudimos guardar la clave. Revisa los requisitos e intenta de nuevo."),
    ).toBeInTheDocument();
    expect(screen.queryByText("consola")).not.toBeInTheDocument();
  });
});
