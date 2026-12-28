import { onlineManager } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CajaAvance, type Avance } from "./AvanceDias";

vi.mock("../../lib", () => ({ api: {}, supabase: {} }));

const alPedirInicio = vi.fn();

beforeEach(() => alPedirInicio.mockReset());
afterEach(() => act(() => onlineManager.setOnline(true)));

/** En curso con 6 de 10, del 18 al 23 de diciembre. */
function avance(extra: Partial<Avance> = {}): Avance {
  return {
    situacion: "EN_CURSO",
    numero: 6,
    meta: 10,
    inicio: "2026-12-18",
    casillas: [18, 19, 20, 21, 22, 23].map((d, i) => ({ numero: i + 1, dia: `2026-12-${d}` })),
    reinicio: null,
    aviso: null,
    completado_el: null,
    acciones_permitidas: ["CAMBIAR_INICIO"],
    ...extra,
  };
}

function pintar(a: Avance) {
  render(
    <MemoryRouter>
      <CajaAvance avance={a} conCuenta="?cuenta=c1" alPedirInicio={alPedirInicio} />
    </MemoryRouter>,
  );
}

const avisoDe = (rol: "status" | "alert") => screen.getByRole(rol);

describe("avance de los diez días", () => {
  it("sin inicio: lo dice, ofrece «Registrar inicio» y no hay casillas", async () => {
    pintar(avance({ situacion: "SIN_INICIO", numero: 0, inicio: null, casillas: [], acciones_permitidas: ["REGISTRAR_INICIO"] }));
    expect(
      screen.getByText("Los diez días aún no empiezan. Empiezan cuando todos los repartidores usan la app."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
    expect(screen.queryByText("0 de 10")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Registrar inicio" }));
    expect(alPedirInicio).toHaveBeenCalledWith("REGISTRAR_INICIO");
  });

  it("sin la acción de la API no ofrece registrar ni cambiar el inicio", () => {
    pintar(avance({ situacion: "SIN_INICIO", inicio: null, casillas: [], acciones_permitidas: [] }));
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("en curso: cifra, diez casillas y el inicio con «Cambiar inicio»", async () => {
    pintar(avance());
    expect(screen.getByText("6 de 10")).toHaveClass("text-2xl", "tabular-nums");
    const lista = screen.getByRole("list", { name: "Avance: 6 de 10 días" });
    expect(lista).toHaveClass("grid-cols-5", "lg:grid-cols-10");
    const casillas = within(lista).getAllByRole("listitem");
    expect(casillas).toHaveLength(10);

    const completa = within(casillas[2]!).getByRole("link", { name: "Día 3, 20 dic 2026, completo" });
    expect(completa).toHaveAttribute("href", "/consola/imile/cruce/2026-12-20?cuenta=c1");
    expect(completa).toHaveTextContent(/^20 dic$/);

    expect(within(casillas[6]!).queryByRole("link")).not.toBeInTheDocument();
    expect(within(casillas[6]!).getByText("7")).toHaveAttribute("aria-hidden", "true");
    expect(within(casillas[6]!).getByText("Día 7, pendiente")).toHaveClass("sr-only");

    expect(screen.getByText("Inicio: 18 dic 2026")).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.queryByText(/Volvió a empezar/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cambiar inicio" }));
    expect(alPedirInicio).toHaveBeenCalledWith("CAMBIAR_INICIO");
  });

  it("volvió a empezar: explica el último reinicio", () => {
    pintar(avance({ reinicio: { error: "2027-01-13", corregido_el: "2027-01-14", vuelve_a_empezar: "2027-01-15" } }));
    expect(
      screen.getByText(
        "Volvió a empezar el 15 ene 2027. El error de la plataforma del 13 ene 2027 se corrigió el 14 ene 2027.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("list", { name: "Avance: 6 de 10 días" })).toBeInTheDocument();
  });

  it("con un día sin causa: aviso de alerta con su enlace", () => {
    pintar(avance({ aviso: { tipo: "POR_EXPLICAR", dia: "2027-01-15", cantidad: 3, falta_reconteo: false } }));
    expect(avisoDe("status")).toHaveTextContent(
      "El 15 ene 2027 tiene 3 diferencias sin causa. Los días no avanzan hasta explicarlas.",
    );
    const enlace = screen.getByRole("link", { name: "Ver el día 15 ene 2027" });
    expect(enlace).toHaveTextContent("Ver el día");
    expect(enlace).toHaveAttribute("href", "/consola/imile/cruce/2027-01-15?cuenta=c1");
  });

  it("con error sin corregir: aviso de error", () => {
    pintar(avance({ aviso: { tipo: "ERROR_PLATAFORMA", dia: "2027-01-13", cantidad: null, falta_reconteo: false } }));
    expect(avisoDe("alert")).toHaveTextContent(
      "Hay un error de la plataforma sin corregir, del 13 ene 2027. Los días vuelven a empezar cuando se corrija.",
    );
    expect(screen.getByRole("link", { name: "Ver el día 13 ene 2027" })).toBeInTheDocument();
  });

  it.each([
    [false, "Faltan archivos de IMILE del 15 ene 2027. El avance puede cambiar cuando se carguen."],
    [true, "Falta el reconteo del 15 ene 2027. El avance puede cambiar cuando se haga."],
  ])("con un día en espera (falta el reconteo: %s)", (falta_reconteo, texto) => {
    pintar(avance({ aviso: { tipo: "EN_ESPERA", dia: "2027-01-15", cantidad: null, falta_reconteo } }));
    expect(avisoDe("status")).toHaveTextContent(texto);
    expect(screen.getByRole("link", { name: "Ver el día 15 ene 2027" })).toBeInTheDocument();
  });

  const completos: Partial<Avance> = { situacion: "COMPLETO", numero: 23, completado_el: "2027-01-28" };

  it("completos: la caja se reduce a dos líneas, sin casillas ni inicio", () => {
    pintar(avance(completos));
    expect(avisoDe("status")).toHaveTextContent("Diez días seguidos completos el 28 ene 2027.");
    expect(screen.getByText("Días seguidos hoy: 23")).toBeInTheDocument();
    expect(screen.queryByRole("list")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByText(/Inicio:/)).not.toBeInTheDocument();
  });

  it("completo con un error posterior: el logro sigue y el día tiene su aviso", () => {
    pintar(
      avance({
        ...completos,
        numero: 0,
        aviso: { tipo: "ERROR_PLATAFORMA", dia: "2027-02-02", cantidad: null, falta_reconteo: false },
      }),
    );
    expect(screen.getByText("Diez días seguidos completos el 28 ene 2027.")).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("sin corregir, del 2 feb 2027");
  });

  it("sin conexión deshabilita el inicio y lo dice", () => {
    act(() => onlineManager.setOnline(false));
    pintar(avance());
    expect(screen.getByRole("button", { name: "Cambiar inicio" })).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});
