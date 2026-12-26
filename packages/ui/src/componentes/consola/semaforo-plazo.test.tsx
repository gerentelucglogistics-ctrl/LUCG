import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { InsigniaMarca, SemaforoPlazo, TarjetaIndicador } from "./index";

describe("SemaforoPlazo", () => {
  it("muestra nivel, fecha límite y tiempo restante", () => {
    render(<SemaforoPlazo nivel="alerta" fechaLimite="3 dic 2026, 23:59" tiempoRestante="quedan 5 h" />);
    expect(screen.getByText("Por vencer")).toBeInTheDocument();
    expect(screen.getByText("3 dic 2026, 23:59")).toBeInTheDocument();
    expect(screen.getByText("quedan 5 h")).toBeInTheDocument();
  });

  it.each([
    ["ok", "Dentro del plazo", "border-estado-ok"],
    ["alerta", "Por vencer", "border-estado-alerta"],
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

describe("SemaforoPlazo en la app y en las PQR", () => {
  const pintar = (extra: { tamano?: "consola" | "pwa"; textoNivel?: string }) =>
    render(<SemaforoPlazo nivel="error" fechaLimite="f" tiempoRestante="t" {...extra} />);

  it("por defecto usa el tamaño de la consola", () => {
    const { container } = pintar({});
    expect(container.firstElementChild?.getAttribute("class")).toContain("text-sm");
    expect(container.querySelector("svg")?.getAttribute("class")).toContain("size-4");
  });

  it("con tamano pwa usa text-base e ícono size-5", () => {
    const { container } = pintar({ tamano: "pwa" });
    const clases = container.firstElementChild?.getAttribute("class");
    expect(clases).toContain("text-base");
    expect(clases).not.toContain("text-sm");
    expect(container.querySelector("svg")?.getAttribute("class")).toContain("size-5");
  });

  it("textoNivel reemplaza el nombre del nivel", () => {
    pintar({ textoNivel: "Vencida" });
    expect(screen.getByText("Vencida")).toBeInTheDocument();
    expect(screen.queryByText("Vencido")).not.toBeInTheDocument();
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
