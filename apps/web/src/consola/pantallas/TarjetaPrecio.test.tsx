import type { components } from "@lucg/api-client";
import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TarjetaPrecio } from "./TarjetaPrecio";

type Precio = components["schemas"]["PrecioEnvioOut"];

// Montos ficticios. Las cifras no cuadran a propósito (5 + 3 + 2 no da 11.500): la tarjeta muestra las de la API.
const PRECIO: Precio = {
  situacion: "CON_PRECIO",
  motivo: null,
  total: 11500,
  lineas: [
    { concepto: "BASE", cantidad: 1, unitario: 8000, subtotal: 5 },
    { concepto: "KILO_ADICIONAL", cantidad: 3, unitario: 500, subtotal: 3 },
    { concepto: "BULTO_ADICIONAL", cantidad: 2, unitario: 2000, subtotal: 2 },
  ],
  kilos_incluidos: 5,
  tarifa: { id: "t1", general: false, vigente_desde: "2027-01-01", destino: { municipio: "TURBO", zona: null } },
  aceptado_el: "2027-01-05",
  provisional: false,
  sin_peso: false,
  redondeo: null,
  devolucion: null,
  lista: null,
  acciones_permitidas: [],
  historial: [],
};
const SIN_TARIFA: Precio = { ...PRECIO, situacion: "SIN_TARIFA", total: null, lineas: [], kilos_incluidos: null, tarifa: null };

const pintar = (cambios: Partial<Precio> = {}, base = PRECIO) => render(<TarjetaPrecio precio={{ ...base, ...cambios }} />);
/** Pares «concepto, valor» del desglose, en orden. */
const desglose = () =>
  within(screen.getByTestId("desglose-precio"))
    .getAllByRole("term")
    .map((t) => [t.textContent, t.nextElementSibling?.textContent]);

describe("TarjetaPrecio", () => {
  it("con precio muestra el valor, la nota y el desglose tal como los da la API", () => {
    pintar();
    expect(screen.getByRole("heading", { level: 2, name: "Precio" })).toBeInTheDocument();
    expect(screen.getByTestId("valor-precio")).toHaveTextContent(/^\$ 11\.500$/);
    expect(screen.getByText("Antes de impuestos")).toBeInTheDocument();
    expect(desglose()).toEqual([
      ["Precio base, hasta 5 kg", "$ 5"],
      ["3 kilos adicionales × $ 500", "$ 3"],
      ["2 bultos adicionales × $ 2.000", "$ 2"],
      ["Total", "$ 11.500"],
    ]);
  });

  it("un kilo y un bulto van en singular", () => {
    pintar({
      lineas: [
        { concepto: "BASE", cantidad: 1, unitario: 8000, subtotal: 8000 },
        { concepto: "KILO_ADICIONAL", cantidad: 1, unitario: 500, subtotal: 500 },
        { concepto: "BULTO_ADICIONAL", cantidad: 1, unitario: 2000, subtotal: 2000 },
      ],
    });
    expect(desglose().map(([concepto]) => concepto)).toEqual([
      "Precio base, hasta 5 kg",
      "1 kilo adicional × $ 500",
      "1 bulto adicional × $ 2.000",
      "Total",
    ]);
  });

  it("solo con el base no inventa líneas en 0 ni kilos incluidos", () => {
    pintar({ total: 8000, lineas: [{ concepto: "BASE", cantidad: 1, unitario: 8000, subtotal: 8000 }], kilos_incluidos: null });
    expect(desglose()).toEqual([
      ["Precio base", "$ 8.000"],
      ["Total", "$ 8.000"],
    ]);
  });

  it.each([
    ["de la cuenta, un municipio", {}, "De la cuenta, desde el 1 ene 2027 · TURBO"],
    ["de la cuenta, una zona", { destino: { municipio: "TURBO", zona: "Zona Norte" } }, "De la cuenta, desde el 1 ene 2027 · TURBO, Zona Norte"],
    ["general, todos los destinos", { general: true, destino: { municipio: null, zona: null } }, "General, desde el 1 ene 2027 · Todos los destinos"],
    ["sin destino aplicado", { destino: null }, "De la cuenta, desde el 1 ene 2027"],
  ])("tarifa %s", (_caso, tarifa, texto) => {
    pintar({ tarifa: { ...PRECIO.tarifa!, ...tarifa } });
    expect(screen.getByText("Tarifa").nextElementSibling).toHaveTextContent(new RegExp(`^${texto}$`));
  });

  it("dice el día de aceptación, y si es provisional por qué", () => {
    const { unmount } = pintar();
    expect(screen.getByText("Aceptado el 5 ene 2027")).toBeInTheDocument();
    unmount();
    pintar({ provisional: true });
    expect(screen.getByText("Aceptado el 5 ene 2027, provisional: falta la llegada.")).toBeInTheDocument();
  });

  it("«Sin peso» solo si la API lo dice", () => {
    const { unmount } = pintar();
    expect(screen.queryByText("Sin peso")).not.toBeInTheDocument();
    unmount();
    pintar({ sin_peso: true });
    expect(screen.getByText("Sin peso")).toBeInTheDocument();
  });

  it("sin tarifa muestra «—» y la insignia, nunca un monto", () => {
    const { container } = pintar({}, SIN_TARIFA);
    expect(screen.getByTestId("valor-precio")).toHaveTextContent(/^—$/);
    expect(screen.getByText("Sin tarifa")).toBeInTheDocument();
    expect(screen.queryByTestId("desglose-precio")).not.toBeInTheDocument();
    expect(screen.queryByText("Antes de impuestos")).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent("$");
  });

  it("SIN_DESTINO explica el motivo", () => {
    pintar({ motivo: "SIN_DESTINO", tarifa: { ...PRECIO.tarifa!, destino: null } }, SIN_TARIFA);
    expect(screen.getByText("Sin tarifa")).toBeInTheDocument();
    expect(screen.getByText("El envío no tiene municipio")).toBeInTheDocument();
  });

  it("un aliado que no llega: «—» y cuándo se calcula, sin insignia", () => {
    const { container } = pintar({ situacion: "PRECIO_AL_LLEGAR", aceptado_el: null }, SIN_TARIFA);
    expect(screen.getByTestId("valor-precio")).toHaveTextContent(/^—$/);
    expect(screen.getByText("El precio se calcula cuando llegue a bodega.")).toBeInTheDocument();
    expect(screen.queryByText("Sin tarifa")).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent(/\$|Aceptado/);
  });

  it("un total de 0 es un precio, no «Sin tarifa»", () => {
    pintar({ total: 0, lineas: [] });
    expect(screen.getByTestId("valor-precio")).toHaveTextContent(/^\$ 0$/);
    expect(screen.queryByText("Sin tarifa")).not.toBeInTheDocument();
  });
});
