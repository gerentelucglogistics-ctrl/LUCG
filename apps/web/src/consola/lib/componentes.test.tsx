import { CargaArchivo, Pestanas } from "@lucg/ui";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { FileCheck } from "lucide-react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { CamposModalidad, type ValoresModalidad } from "./CamposModalidad";
import { EstadoConsulta, ListaPaginada, PieFormulario } from "./componentes";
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

describe("EstadoConsulta con datos y un refresco fallido (4.3)", () => {
  const pintar = (error: ErrorApi) =>
    renderConConsulta(
      <EstadoConsulta consulta={{ data: "datos", isError: true, error, refetch: vi.fn() }} queCargar="las cuentas">
        {(d) => <p>{d}</p>}
      </EstadoConsulta>,
    );
  const AVISO = "No pudimos actualizar las cuentas. Lo que ves puede estar desactualizado.";

  it("conserva el contenido, avisa y deja reintentar", () => {
    pintar(new ErrorApi(500, "X"));
    expect(screen.getByText("datos")).toBeInTheDocument();
    expect(screen.getByText(AVISO)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it.each([
    ["403", new ErrorApi(403, "SIN_PERMISO")],
    ["404", new ErrorApi(404, "NO_ENCONTRADO")],
    ["sin conector", new ErrorApi(409, "CUENTA_SIN_CONECTOR")],
  ])("%s sí reemplaza el contenido", (_caso, error) => {
    pintar(error);
    expect(screen.queryByText("datos")).not.toBeInTheDocument();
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

describe("Ajustes de componentes compartidos (4.1)", () => {
  const pie = (textoVolver?: string) => (
    <PieFormulario alCerrar={vi.fn()} alGuardar={vi.fn()} habilitado ocupado={false} textoGuardar="Guardar" textoVolver={textoVolver} />
  );

  it("PieFormulario sin textoVolver muestra «Cancelar»", () => {
    renderConConsulta(pie());
    expect(screen.getByRole("button", { name: "Cancelar" })).toBeInTheDocument();
  });

  it("PieFormulario con textoVolver lo usa en lugar de «Cancelar»", () => {
    renderConConsulta(pie("Volver"));
    expect(screen.getByRole("button", { name: "Volver" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Cancelar" })).not.toBeInTheDocument();
  });

  it("CargaArchivo sin icono conserva el de hoja de cálculo", () => {
    const { container } = renderConConsulta(<CargaArchivo alElegir={vi.fn()} />);
    expect(container.querySelector("svg.lucide-file-spreadsheet")).toBeInTheDocument();
  });

  it("CargaArchivo con icono usa ese", () => {
    const { container } = renderConConsulta(<CargaArchivo alElegir={vi.fn()} icono={FileCheck} />);
    expect(container.querySelector("svg.lucide-file-check")).toBeInTheDocument();
    expect(container.querySelector("svg.lucide-file-spreadsheet")).not.toBeInTheDocument();
  });

  it("Pestanas se desplaza en horizontal sin partir los títulos", () => {
    const titulos = ["Pendientes", "Vencidos", "Vencidos en devolución", "Entregados tarde"];
    renderConConsulta(
      <Pestanas valor="0" alCambiar={vi.fn()} pestanas={titulos.map((titulo, i) => ({ valor: String(i), titulo, contenido: null }))} />,
    );
    expect(screen.getByRole("tablist")).toHaveClass("overflow-x-auto");
    for (const titulo of titulos) expect(screen.getByRole("tab", { name: titulo })).toHaveClass("whitespace-nowrap", "shrink-0");
  });
});

describe("ListaPaginada con ancho mínimo (4.4)", () => {
  const pintar = (props: { desplazable?: boolean; anchoMinimo?: string }) =>
    renderConConsulta(
      <ListaPaginada
        consulta={{
          data: { items: [{ id: "a" }], total: 1, posicion: 0, limite: 20 },
          isError: false,
          refetch: vi.fn(),
        }}
        etiqueta="Filas"
        vacio={{ titulo: "Vacío", instruccion: "Nada" }}
        columnas={[{ clave: "id", titulo: "Id", celda: (f) => f.id }]}
        claveFila={(f) => f.id}
        alPaginar={vi.fn()}
        {...props}
      />,
    );

  it("entrega el ancho mínimo a la tabla desplazable", () => {
    pintar({ desplazable: true, anchoMinimo: "min-w-[72rem]" });
    expect(screen.getByRole("table")).toHaveClass("min-w-[72rem]");
  });

  it("sin él la tabla no lleva ancho mínimo", () => {
    pintar({ desplazable: true });
    expect(screen.getByRole("table").className).not.toContain("min-w-");
  });
});
