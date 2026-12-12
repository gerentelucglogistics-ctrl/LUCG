import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

describe("entorno de pruebas de componentes", () => {
  it("las pruebas .tsx corren en jsdom y montan componentes React", () => {
    render(<button type="button">Entrar</button>);
    expect(screen.getByRole("button", { name: "Entrar" })).toBeInTheDocument();
  });
});
