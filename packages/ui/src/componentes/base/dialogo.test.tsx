import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Boton, Dialogo, DialogoConfirmacion } from "./index";

function Ejemplo() {
  const [abierto, setAbierto] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setAbierto(true)}>
        Abrir
      </button>
      <Dialogo
        abierto={abierto}
        alCambiarAbierto={setAbierto}
        titulo="Salir"
        descripcion="Tienes registros sin enviar"
        pie={<Boton onClick={() => setAbierto(false)}>Seguir</Boton>}
      >
        <input aria-label="Dentro" />
      </Dialogo>
    </>
  );
}

describe("Dialogo", () => {
  it("abre con título, cierra con Escape y devuelve el foco al disparador", async () => {
    render(<Ejemplo />);
    const disparador = screen.getByRole("button", { name: "Abrir" });
    await userEvent.click(disparador);
    expect(screen.getByRole("dialog", { name: "Salir" })).toBeInTheDocument();
    expect(screen.getByRole("dialog").contains(document.activeElement)).toBe(true);
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(disparador).toHaveFocus();
  });

  it("tiene altura tope y se desplaza, para que el pie no quede fuera de una pantalla baja", async () => {
    render(<Ejemplo />);
    await userEvent.click(screen.getByRole("button", { name: "Abrir" }));
    expect(screen.getByRole("dialog")).toHaveClass("max-h-[calc(100dvh-2rem)]", "overflow-y-auto");
  });
});

describe("DialogoConfirmacion", () => {
  function montar(extra: { pideMotivo?: boolean; variante?: "principal" | "peligro" }, alConfirmar = vi.fn()) {
    render(
      <DialogoConfirmacion
        abierto
        alCambiarAbierto={() => {}}
        titulo="Cerrar el mes"
        cuerpo="Las cifras quedarán fijas."
        textoVolver="Volver al cierre"
        textoConfirmar="Cerrar mes"
        variante={extra.variante ?? "principal"}
        pideMotivo={extra.pideMotivo}
        alConfirmar={alConfirmar}
      />,
    );
    return alConfirmar;
  }

  it("con pideMotivo deshabilita Confirmar hasta 10 caracteres y entrega el motivo", async () => {
    const alConfirmar = montar({ pideMotivo: true });
    const confirmar = screen.getByRole("button", { name: "Cerrar mes" });
    expect(confirmar).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Motivo"), "corto");
    expect(confirmar).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Motivo"), " ya es largo");
    expect(confirmar).toBeEnabled();
    await userEvent.click(confirmar);
    expect(alConfirmar).toHaveBeenCalledWith("corto ya es largo");
  });

  it("espacios no cuentan como motivo", async () => {
    montar({ pideMotivo: true });
    await userEvent.type(screen.getByLabelText("Motivo"), "            ");
    expect(screen.getByRole("button", { name: "Cerrar mes" })).toBeDisabled();
  });

  it("sin pideMotivo confirma directo", async () => {
    const alConfirmar = montar({});
    expect(screen.queryByLabelText("Motivo")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar mes" }));
    expect(alConfirmar).toHaveBeenCalledTimes(1);
  });

  it("peligro pinta Confirmar con bg-estado-error", () => {
    montar({ variante: "peligro" });
    expect(screen.getByRole("button", { name: "Cerrar mes" }).className).toContain("bg-estado-error");
  });
});
