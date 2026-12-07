import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "./lib/prueba";
import Marco from "./Marco";

const CUENTAS = [
  { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true },
  { id: "c2", nombre: "IMILE Norte", tipo: "ALIADO", contrato_vigente: true },
];
vi.mock("../lib", () => ({
  api: {
    GET: async (ruta: string) =>
      ruta === "/api/v1/cuentas"
        ? { data: CUENTAS }
        : { data: { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg" } },
  },
  supabase: { auth: { signOut: vi.fn() } },
}));

function Contenido() {
  const { pathname, search } = useLocation();
  return <p>{`contenido ${pathname}${search}`}</p>;
}

const ui = (
  <Routes>
    <Route element={<Marco />}>
      <Route path="/consola/imile" element={<Contenido />} />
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

  it("no lista en la navegación las rutas con parámetros", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Buscar envío" })).not.toHaveLength(0);
    expect(screen.queryByRole("link", { name: "Detalle de envío" })).not.toBeInTheDocument();
  });

  it("sin conexión muestra el aviso de datos desactualizados", async () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findByText(/Sin conexión\. Los datos pueden estar desactualizados/)).toBeInTheDocument();
  });

  it("cambiar de cuenta actualiza ?cuenta= y conserva la ruta y la página sin recargar", async () => {
    Element.prototype.hasPointerCapture = () => false;
    Element.prototype.scrollIntoView = () => undefined;
    renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c1&rango=3-5&posicion=50" });
    const selector = await screen.findByLabelText("Cuenta");
    expect(selector).toHaveTextContent("IMILE");
    await userEvent.click(selector);
    await userEvent.click(await screen.findByRole("option", { name: "IMILE Norte" }));
    expect(await screen.findByText("contenido /consola/imile?cuenta=c2&rango=3-5")).toBeInTheDocument();
  });
});
