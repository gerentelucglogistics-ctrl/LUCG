import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ComponentProps } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import RevisionTarifa, { type CasoRevision } from "./RevisionTarifa";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

beforeEach(() => {
  GET.mockReset();
  GET.mockImplementation(async () => ({ data: { cuentas_que_la_usan: 3 } }));
});
afterEach(() => act(() => onlineManager.setOnline(true)));

// Montos ficticios.
const valores = (base: number) => [
  { campo: "BASE" as const, antes: null, despues: base },
  { campo: "BULTO_ADICIONAL" as const, antes: null, despues: 2000 },
  { campo: "KILO_ADICIONAL" as const, antes: null, despues: 0 },
  { campo: "KILOS_INCLUIDOS" as const, antes: null, despues: null },
  { campo: "DEVOLUCION" as const, antes: null, despues: null },
];
const BASE = { municipio: null, zona: null, tipo: "CAMBIADO" as const, valores: [{ campo: "BASE" as const, antes: 8000, despues: 8500 }] };
const efecto = (cambios: Partial<Extract<CasoRevision, { tipo: "corregir" }>["efecto"]> = {}) => ({
  envios: 42,
  total_antes: 1_260_000,
  total_despues: 126_000,
  congelados: 0,
  cambios: [{ ...BASE, valores: [{ campo: "BASE" as const, antes: 30000, despues: 3000 }] }],
  huella: "a".repeat(64),
  ...cambios,
});

function montar(caso: CasoRevision, props: Partial<ComponentProps<typeof RevisionTarifa>> = {}) {
  const alVolver = vi.fn();
  const alConfirmar = vi.fn();
  renderConConsulta(
    <RevisionTarifa
      caso={caso}
      general={false}
      ocupado={false}
      error={null}
      alVolver={alVolver}
      alConfirmar={alConfirmar}
      {...props}
    />,
  );
  return { alVolver, alConfirmar, dialogo: screen.getByRole("dialog") };
}

describe("revisión de la tarifa: los cinco casos", () => {
  it("primera de la cuenta: desde cuándo rige y todos los valores de cada destino", () => {
    const { dialogo } = montar({
      tipo: "primera",
      desde: "2027-01-01",
      destinos: [
        { clave: "todos", nombre: "Todos los destinos", valores: valores(8000) },
        { clave: "05837:", nombre: "Turbo", valores: valores(9000) },
      ],
    });
    expect(screen.getByRole("dialog", { name: "Guardar tarifa" })).toBe(dialogo);
    expect(dialogo).toHaveTextContent("Rige desde el 1 ene 2027. Los envíos que ya tienen precio no cambian.");
    for (const texto of [
      "Todos los destinos",
      "Precio base: $ 8.000",
      "Kilos incluidos: El peso no cambia el precio",
      "Kilo adicional: No se cobra",
      "Bulto adicional: $ 2.000",
      "Devolución: No se cobra",
      "Turbo",
      "Precio base: $ 9.000",
    ]) {
      expect(dialogo).toHaveTextContent(texto);
    }
    expect(within(dialogo).getByRole("button", { name: "Guardar tarifa" })).toBeEnabled();
  });

  it("siguiente: cierra la vigente y lista solo lo que cambia", () => {
    const { dialogo } = montar({ tipo: "siguiente", desde: "2027-02-01", cambios: [BASE] });
    expect(screen.getByRole("dialog", { name: "Programar tarifa" })).toBe(dialogo);
    expect(dialogo).toHaveTextContent(
      "La tarifa vigente se cierra el 31 ene 2027 y la nueva rige desde el 1 feb 2027. " +
        "Los envíos aceptados antes conservan su precio.",
    );
    expect(dialogo).toHaveTextContent("Todos los destinos · Precio base: de $ 8.000 → a $ 8.500");
    expect(dialogo).not.toHaveTextContent("Devolución");
    expect(within(dialogo).getByRole("button", { name: "Programar tarifa" })).toBeEnabled();
  });

  it("siguiente con una programada: cierra la programada y la vigente no cambia", () => {
    const { dialogo } = montar({ tipo: "conProgramada", programada: "2027-02-01", desde: "2027-03-01", cambios: [BASE] });
    expect(screen.getByRole("dialog", { name: "Programar tarifa" })).toBe(dialogo);
    expect(dialogo).toHaveTextContent(
      "La tarifa programada desde el 1 feb 2027 se cierra el 28 feb 2027 y la nueva rige desde el 1 mar 2027. " +
        "La vigente no cambia.",
    );
  });

  it("editar la programada: la fecha es un valor más y la anterior se cierra", () => {
    const { dialogo } = montar({
      tipo: "editar",
      fecha: { antes: "2027-02-01", despues: "2027-02-05" },
      hayAnterior: true,
      cambios: [],
    });
    expect(screen.getByRole("dialog", { name: "Guardar cambios" })).toBe(dialogo);
    expect(dialogo).toHaveTextContent("Vigente desde: de 1 feb 2027 → a 5 feb 2027");
    expect(dialogo).toHaveTextContent("La tarifa anterior se cierra el 4 feb 2027.");
    expect(within(dialogo).getByRole("button", { name: "Guardar cambios" })).toBeEnabled();
  });

  it.each([
    ["sin una anterior", { antes: "2027-02-01", despues: "2027-02-05" }, false],
    ["sin mover la fecha", null, true],
  ])("editar %s no habla de cerrar nada", (_, fecha, hayAnterior) => {
    const { dialogo } = montar({ tipo: "editar", fecha, hayAnterior, cambios: [BASE] });
    expect(dialogo).not.toHaveTextContent("se cierra");
  });

  it("una excepción nueva dice sus valores y una quitada solo que se quitó", () => {
    const { dialogo } = montar({
      tipo: "siguiente",
      desde: "2027-02-01",
      cambios: [
        { municipio: "Apartadó", zona: null, tipo: "NUEVO", valores: [{ campo: "BASE", antes: null, despues: 90000 }] },
        { municipio: "Turbo", zona: "Centro", tipo: "QUITADO", valores: [{ campo: "BASE", antes: 9000, despues: null }] },
      ],
    });
    expect(dialogo).toHaveTextContent("Apartadó: excepción nueva");
    expect(dialogo).toHaveTextContent("Precio base: $ 90.000");
    expect(dialogo).toHaveTextContent("Turbo · Centro: sin excepción");
    expect(dialogo).not.toHaveTextContent("$ 9.000");
  });
});

describe("revisión de la tarifa: corrección", () => {
  it("con 42 envíos: valores, cuántos cambian, el total y el historial, en ese orden", () => {
    const { dialogo } = montar({ tipo: "corregir", efecto: efecto() });
    expect(screen.getByRole("dialog", { name: "Corregir tarifa" })).toBe(dialogo);
    expect(dialogo.textContent).toMatch(
      /\$ 30\.000.*\$ 3\.000.*Cambia el precio de 42 envíos\..*Su total pasa de \$ 1\.260\.000 a \$ 126\.000\..*El precio anterior queda en el historial de cada envío\./,
    );
    expect(dialogo).not.toHaveTextContent("facturables");
    expect(within(dialogo).getByRole("button", { name: "Corregir y recalcular" })).toBeEnabled();
  });

  it("con 1 envío va en singular", () => {
    const { dialogo } = montar({ tipo: "corregir", efecto: efecto({ envios: 1, total_antes: 30000, total_despues: 3000 }) });
    expect(dialogo).toHaveTextContent("Cambia el precio de 1 envío.");
    expect(dialogo).toHaveTextContent("Su precio pasa de $ 30.000 a $ 3.000.");
  });

  it("con 0 envíos el botón dice «Corregir tarifa» y no habla de totales", () => {
    const { dialogo } = montar({ tipo: "corregir", efecto: efecto({ envios: 0, total_antes: 0, total_despues: 0 }) });
    expect(dialogo).toHaveTextContent("Ningún envío cambia de precio.");
    expect(dialogo).not.toHaveTextContent("Su total");
    expect(dialogo).not.toHaveTextContent("historial");
    expect(within(dialogo).getByRole("button", { name: "Corregir tarifa" })).toBeEnabled();
  });

  it("con 8 congelados lo dice", () => {
    const { dialogo } = montar({ tipo: "corregir", efecto: efecto({ congelados: 8 }) });
    expect(dialogo).toHaveTextContent("8 envíos no cambian: están en una lista de facturables confirmada.");
  });
});

describe("revisión de la tarifa: general, botones y estados", () => {
  it("en la general dice a cuántas cuentas aplica; en la de una cuenta no lo pide", async () => {
    montar({ tipo: "siguiente", desde: "2027-02-01", cambios: [BASE] }, { general: true });
    expect(await screen.findByText("Aplica a 3 cuentas sin tarifa propia.")).toBeInTheDocument();
  });

  it("la de una cuenta no consulta la general", () => {
    montar({ tipo: "siguiente", desde: "2027-02-01", cambios: [BASE] });
    expect(GET).not.toHaveBeenCalled();
  });

  it("«Volver» y la acción llaman a quien abrió el diálogo", async () => {
    const { alVolver, alConfirmar } = montar({ tipo: "siguiente", desde: "2027-02-01", cambios: [BASE] });
    await userEvent.click(screen.getByRole("button", { name: "Volver" }));
    await userEvent.click(screen.getByRole("button", { name: "Programar tarifa" }));
    expect(alVolver).toHaveBeenCalledOnce();
    expect(alConfirmar).toHaveBeenCalledOnce();
  });

  it("mientras guarda no se puede volver ni repetir", async () => {
    const { alVolver } = montar({ tipo: "corregir", efecto: efecto() }, { ocupado: true });
    expect(screen.getByRole("button", { name: "Volver" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Corregir y recalcular" })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    expect(alVolver).not.toHaveBeenCalled();
  });

  it("el fallo se lee dentro del diálogo y sin conexión la acción se deshabilita", () => {
    const { dialogo } = montar({ tipo: "corregir", efecto: efecto() }, { error: "No se pudo." });
    expect(within(dialogo).getByText("No se pudo.")).toBeInTheDocument();
    act(() => onlineManager.setOnline(false));
    expect(within(dialogo).getByRole("button", { name: "Corregir y recalcular" })).toBeDisabled();
  });
});
