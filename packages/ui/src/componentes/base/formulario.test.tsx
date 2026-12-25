import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AreaTexto, Boton, Campo, Casilla, GrupoOpciones, Selector } from "./index";

describe("Boton", () => {
  it("principal usa brand-700 y texto blanco", () => {
    render(<Boton>Guardar</Boton>);
    const b = screen.getByRole("button", { name: "Guardar" });
    expect(b.className).toContain("bg-brand-700");
    expect(b.className).toContain("text-white");
  });
  it("pwa-principal mide 48 px, 20 px, negrita y ancho completo", () => {
    render(<Boton tamano="pwa-principal">Entregar</Boton>);
    const c = screen.getByRole("button", { name: "Entregar" }).className;
    for (const k of ["h-tactil-pwa", "text-xl", "font-bold", "w-full"]) expect(c).toContain(k);
  });
  it("icono sin aria-label lanza error", () => {
    const spy = vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Boton tamano="icono-pwa">X</Boton>)).toThrow(/aria-label/);
    spy.mockRestore();
  });
  it("icono con aria-label funciona", () => {
    render(
      <Boton tamano="icono-consola" aria-label="Quitar">
        X
      </Boton>,
    );
    expect(screen.getByRole("button", { name: "Quitar" })).toBeInTheDocument();
  });
  it("ocupado deshabilita y marca aria-busy", () => {
    render(<Boton ocupado>Importando…</Boton>);
    const b = screen.getByRole("button");
    expect(b).toBeDisabled();
    expect(b).toHaveAttribute("aria-busy", "true");
  });
  it("tiene foco visible con token foco", () => {
    render(<Boton>Ok</Boton>);
    expect(screen.getByRole("button").className).toContain("focus-visible:outline-foco");
  });
});

describe("Campo", () => {
  it("asocia etiqueta visible", () => {
    render(<Campo etiqueta="Correo" />);
    expect(screen.getByLabelText("Correo")).toBeInTheDocument();
  });
  it("con error marca aria-invalid y aria-describedby", () => {
    render(<Campo etiqueta="Correo" error="Falta el correo" />);
    const i = screen.getByLabelText("Correo");
    expect(i).toHaveAttribute("aria-invalid", "true");
    const id = i.getAttribute("aria-describedby")!;
    expect(document.getElementById(id)).toHaveTextContent("Falta el correo");
  });
  it("AreaTexto asocia etiqueta", () => {
    render(<AreaTexto etiqueta="Motivo" ayuda="Mínimo 10" />);
    expect(screen.getByLabelText("Motivo")).toBeInTheDocument();
    expect(screen.getByText("Mínimo 10")).toBeInTheDocument();
  });
});

describe("Selector", () => {
  it("muestra la etiqueta y el valor", () => {
    render(
      <Selector etiqueta="Municipio" opciones={[{ valor: "a", texto: "Apartadó" }]} valor="a" alCambiar={() => {}} />,
    );
    expect(screen.getByLabelText("Municipio")).toHaveTextContent("Apartadó");
  });
  it("la lista abierta no pasa del espacio disponible: con muchas opciones se desplaza", async () => {
    Element.prototype.hasPointerCapture ??= () => false;
    Element.prototype.setPointerCapture ??= () => {};
    Element.prototype.releasePointerCapture ??= () => {};
    Element.prototype.scrollIntoView ??= () => {};
    const opciones = Array.from({ length: 30 }, (_, n) => ({ valor: String(n), texto: "Repartidor " + n }));
    render(<Selector etiqueta="Repartidor" opciones={opciones} valor="0" alCambiar={() => {}} />);
    await userEvent.click(screen.getByRole("combobox", { name: "Repartidor" }));
    expect(screen.getByRole("listbox").className).toContain("max-h-(--radix-select-content-available-height)");
  });
});

describe("GrupoOpciones", () => {
  const opciones = [
    { valor: "t", texto: "Titular" },
    { valor: "v", texto: "Vecino", detalle: "Del mismo piso" },
  ];
  it("clic llama alCambiar y la seleccionada tiene aria-checked", async () => {
    const alCambiar = vi.fn();
    render(<GrupoOpciones etiqueta="¿Quién recibe?" opciones={opciones} valor="t" alCambiar={alCambiar} />);
    expect(screen.getByRole("radio", { name: /Titular/ })).toHaveAttribute("aria-checked", "true");
    await userEvent.click(screen.getByRole("radio", { name: /Vecino/ }));
    expect(alCambiar).toHaveBeenCalledWith("v");
    expect(screen.getByText("Vecino").closest("label")!.className).toContain("min-h-tactil-pwa");
  });
});

describe("Casilla", () => {
  it("clic en la fila alterna", async () => {
    const alCambiar = vi.fn();
    render(<Casilla etiqueta="Bulto 1" marcada={false} alCambiar={alCambiar} />);
    await userEvent.click(screen.getByText("Bulto 1"));
    expect(alCambiar).toHaveBeenCalledWith(true);
  });

  it("asocia la ayuda y el error a la casilla", () => {
    render(<Casilla etiqueta="Envío" marcada={false} alCambiar={vi.fn()} ayuda="Sale a las 7:00" error="Falta" />);
    const casilla = screen.getByRole("checkbox", { name: "Envío" });
    expect(casilla).toHaveAccessibleDescription("Falta Sale a las 7:00");
    expect(casilla).toHaveAttribute("aria-invalid", "true");
  });

  it("sin ayuda ni error no describe ni marca nada", () => {
    render(<Casilla etiqueta="Envío" marcada={false} alCambiar={vi.fn()} />);
    const casilla = screen.getByRole("checkbox", { name: "Envío" });
    expect(casilla).not.toHaveAttribute("aria-describedby");
    expect(casilla).not.toHaveAttribute("aria-invalid");
  });
});
