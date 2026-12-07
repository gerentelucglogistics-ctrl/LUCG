import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import { Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "./lib/prueba";
import Marco from "./Marco";

vi.mock("../lib", () => ({
  api: { GET: async () => ({ data: { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg" } }) },
  supabase: { auth: { signOut: vi.fn() } },
}));

const ui = (
  <Routes>
    <Route element={<Marco />}>
      <Route path="/consola/imile" element={<p>contenido</p>} />
    </Route>
  </Routes>
);

afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Marco", () => {
  it("muestra la navegación desde rutas.ts y el usuario de /yo", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Tablero IMILE" })).not.toHaveLength(0);
    expect(await screen.findByText("ana")).toBeInTheDocument();
    expect(screen.queryByText(/Sin conexión/)).not.toBeInTheDocument();
  });

  it("sin conexión muestra el aviso de datos desactualizados", async () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findByText(/Sin conexión\. Los datos pueden estar desactualizados/)).toBeInTheDocument();
  });
});
