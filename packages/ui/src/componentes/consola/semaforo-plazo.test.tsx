import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { InsigniaMarca, SemaforoPlazo, TarjetaIndicador } from "./index";

describe("SemaforoPlazo", () => {
  it("muestra nivel, fecha límite y tiempo restante", () => {
    render(<SemaforoPlazo nivel="alerta" fechaLimite="3 dic 2026, 23:59" tiempoRestante="quedan 5 h" />);
    expect(screen.getByText("Próximo a vencer")).toBeInTheDocument();
    expect(screen.getByText("3 dic 2026, 23:59")).toBeInTheDocument();
    expect(screen.getByText("quedan 5 h")).toBeInTheDocument();
  });

  it.each([
    ["ok", "Dentro del plazo", "border-estado-ok"],
    ["alerta", "Próximo a vencer", "border-estado-alerta"],
    ["error", "Vencido", "border-estado-error"],
  ] as const)("nivel %s muestra su texto con ícono y el color solo en el borde", (nivel, texto, borde) => {
    const { container } = render(<SemaforoPlazo nivel={nivel} fechaLimite="f" tiempoRestante="t" />);
    const nombre = screen.getByText(texto);
    expect(nombre.className).toContain("text-ink");
    expect(container.querySelector("svg")).not.toBeNull();
    expect(container.firstElementChild?.className).toContain(borde);
    expect(container.firstElementChild?.className).toContain("border-l-4");
  });
});

describe("InsigniaMarca", () => {
  it("muestra el texto con ícono", () => {
    const { container } = render(<InsigniaMarca texto="Entrega urgente" />);
    expect(screen.getByText("Entrega urgente")).toBeInTheDocument();
    expect(container.querySelector("svg")).not.toBeNull();
  });
});

describe("TarjetaIndicador", () => {
  it("con href es un enlace con etiqueta y cifra", () => {
    render(<TarjetaIndicador etiqueta="Vencidos" cifra="12" href="/vencidos" />);
    const enlace = screen.getByRole("link", { name: /Vencidos/ });
    expect(enlace).toHaveAttribute("href", "/vencidos");
    expect(screen.getByText("12").className).toContain("tabular-nums");
  });
});
