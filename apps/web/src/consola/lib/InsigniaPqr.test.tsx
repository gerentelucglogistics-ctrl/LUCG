import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PlazoDePqr } from "./consultas";
import { EstadoPqrInsignia, PlazoPqr } from "./InsigniaPqr";

const plazo = (p: Partial<PlazoDePqr>): PlazoDePqr => ({
  vence_en: "2027-01-19",
  nivel: "ok",
  habiles: 8,
  resultado: null,
  ...p,
});

describe("PlazoPqr", () => {
  it.each([
    ["ok", 8, "Dentro del plazo", "quedan 8 días hábiles"],
    ["alerta", 1, "Por vencer", "queda 1 día hábil"],
    ["error", -2, "Vencida", "venció hace 2 días hábiles"],
  ] as const)("abierta en %s: nivel, límite y los días hábiles de la API", (nivel, habiles, texto, tiempo) => {
    render(<PlazoPqr plazo={plazo({ nivel, habiles })} />);
    expect(screen.getByText(texto)).toBeInTheDocument();
    expect(screen.getByText("Límite: 19 ene 2027")).toBeInTheDocument();
    expect(screen.getByText(tiempo)).toBeInTheDocument();
  });

  it.each([
    ["A_TIEMPO", "Respondida a tiempo"],
    ["FUERA_DE_PLAZO", "Respondida fuera del plazo"],
  ] as const)("cerrada %s: solo el resultado, sin semáforo", (resultado, texto) => {
    const { container } = render(<PlazoPqr plazo={plazo({ nivel: null, habiles: null, resultado })} />);
    expect(container).toHaveTextContent(new RegExp(`^${texto}$`));
    expect(container.querySelector("svg")).toBeNull();
  });
});

describe("EstadoPqrInsignia", () => {
  it.each([
    ["ABIERTA", "Abierta"],
    ["REABIERTA", "Reabierta"],
    ["CERRADA", "Cerrada"],
  ] as const)("%s dice su nombre en texto", (estado, texto) => {
    render(<EstadoPqrInsignia estado={estado} />);
    expect(screen.getByText(texto)).toBeInTheDocument();
  });
});
