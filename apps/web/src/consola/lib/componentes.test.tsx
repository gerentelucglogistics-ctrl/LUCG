import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { CamposModalidad, type ValoresModalidad } from "./CamposModalidad";
import { EstadoConsulta } from "./componentes";
import { ErrorApi } from "./errores";
import { renderConConsulta } from "./prueba";

vi.mock("../../lib", () => ({ api: {}, supabase: {} }));

describe("EstadoConsulta ante un 403", () => {
  it("muestra «No tienes permiso para ver esta pantalla.» y no el error con reintento", () => {
    const consulta = { data: undefined, isError: true, error: new ErrorApi(403, "SIN_PERMISO"), refetch: vi.fn() };
    renderConConsulta(
      <EstadoConsulta consulta={consulta} queCargar="las cuentas">
        {() => <p>datos</p>}
      </EstadoConsulta>,
    );
    expect(screen.getByText("No tienes permiso para ver esta pantalla.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("otro error sigue ofreciendo reintentar", () => {
    const consulta = { data: undefined, isError: true, error: new ErrorApi(500, "X"), refetch: vi.fn() };
    renderConConsulta(
      <EstadoConsulta consulta={consulta} queCargar="las cuentas">
        {() => <p>datos</p>}
      </EstadoConsulta>,
    );
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });
});

function Prueba({ inicial, campos }: { inicial: string; campos?: Record<string, string> }) {
  const [v, setV] = useState<ValoresModalidad>({ modalidad: inicial, razonSocial: "", nit: "" });
  return (
    <CamposModalidad
      valores={v}
      modalidades={["SUBCONTRATISTA", "SERVICIO_PROPIO"]}
      alCambiar={(c) => setV((a) => ({ ...a, ...c }))}
      campos={campos}
    />
  );
}

describe("CamposModalidad", () => {
  it("con SUBCONTRATISTA muestra razón social y NIT", () => {
    renderConConsulta(<Prueba inicial="SUBCONTRATISTA" />);
    expect(screen.getByLabelText("Razón social del operador")).toBeInTheDocument();
    expect(screen.getByLabelText("NIT del operador")).toBeInTheDocument();
  });

  it("con SERVICIO_PROPIO los oculta", () => {
    renderConConsulta(<Prueba inicial="SERVICIO_PROPIO" />);
    expect(screen.queryByLabelText("Razón social del operador")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("NIT del operador")).not.toBeInTheDocument();
  });

  it("muestra el error de campo recibido y deja escribir", async () => {
    renderConConsulta(<Prueba inicial="SUBCONTRATISTA" campos={{ "operador_responsable.nit": "NIT no válido" }} />);
    expect(screen.getByText("NIT no válido")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Razón social del operador"), "Operador SAS");
    expect(screen.getByLabelText("Razón social del operador")).toHaveValue("Operador SAS");
  });
});
