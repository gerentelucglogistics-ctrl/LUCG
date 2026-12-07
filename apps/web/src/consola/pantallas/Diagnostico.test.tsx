import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Diagnostico from "./Diagnostico";

vi.mock("../../lib", () => ({
  api: {
    GET: async (ruta: string) =>
      ruta === "/api/v1/yo"
        ? { data: { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg" } }
        : { data: { status: "ok", version: "1.2.3" } },
    POST: vi.fn(),
  },
  supabase: { auth: { signOut: vi.fn() } },
}));

describe("Diagnostico", () => {
  it("muestra la versión de la API y el perfil de /yo", async () => {
    renderConConsulta(<Diagnostico />, { ruta: "/consola/diagnostico" });
    await waitFor(() => expect(screen.getByTestId("api-version")).toHaveTextContent("ok · 1.2.3"));
    expect(await screen.findByTestId("yo-usuario")).toHaveTextContent("ana");
    expect(screen.getByTestId("yo-rol-db")).toHaveTextContent("lucg_api");
    expect(screen.getByTestId("yo-org-tipo")).toHaveTextContent("lucg");
    expect(screen.getByRole("button", { name: "Salir" })).toBeInTheDocument();
  });
});
