import type { components } from "@lucg/api-client";
import { onlineManager } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TarjetaPrecio } from "./TarjetaPrecio";

vi.mock("../../lib", () => ({ api: {}, supabase: {} }));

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

const alAsignar = vi.fn();
const pintar = (cambios: Partial<Precio> = {}, base = PRECIO, ruta = "/") =>
  render(
    <MemoryRouter initialEntries={[ruta]}>
      <TarjetaPrecio precio={{ ...base, ...cambios }} guia="LUCG-0001" alAsignar={alAsignar} />
    </MemoryRouter>,
  );
type Cambio = Precio["historial"][number];
const cambio = (c: Partial<Cambio>): Cambio => ({
  causa: "INICIAL",
  antes: null,
  despues: 8000,
  peso: null,
  destino: null,
  devolucion: null,
  motivo: null,
  autor: null,
  creado_en: "2027-01-05T15:00:00Z",
  ...c,
});
const entradas = () =>
  within(screen.getByRole("list", { name: "Historial del precio" }))
    .getAllByRole("listitem")
    .map((li) => li.textContent);
afterEach(() => act(() => onlineManager.setOnline(true)));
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

  it("nombra la tarifa usada y enlaza a su detalle", () => {
    pintar();
    expect(screen.getByRole("link", { name: "De la cuenta, desde el 1 ene 2027 · TURBO" })).toHaveAttribute(
      "href",
      "/consola/tarifas/t1",
    );
  });

  it("explica el redondeo del kilo empezado", () => {
    pintar({ redondeo: { peso_kg: "7.200", exceso_kg: "2.200", cobrados: 3 } });
    expect(screen.getByText("Pesa 7,2 kg: 2,2 kg por encima de los incluidos se cobran como 3.")).toBeInTheDocument();
  });

  it.each([
    ["con cobro", "DEVOLUCION_COBRADA", 4000, ["Se devolvió: el precio de la entrega no se cobra.", "Devolución: $ 4.000"]],
    ["sin cobro", "DEVOLUCION_SIN_COBRO", null, ["Se devolvió: el precio de la entrega no se cobra.", "Devolución: no se cobra"]],
    ["parcial", "ENTREGA_PARCIAL", null, ["Se cobra la entrega; la devolución no se cobra aparte."]],
  ] as const)("devuelto %s (D-13, D-20)", (_caso, caso, valor, lineas) => {
    pintar({ devolucion: { caso, valor } });
    for (const linea of lineas) expect(screen.getByText(linea)).toBeInTheDocument();
  });

  it("en una lista confirmada enlaza al mes", () => {
    pintar({ lista: { periodo: "2026-11", cuenta_id: "c1" } });
    expect(
      screen.getByRole("link", { name: "En la lista de facturables de noviembre de 2026. El precio ya no cambia." }),
    ).toHaveAttribute("href", "/consola/reportes/facturables?cuenta_id=c1&periodo=2026-11");
  });

  it("el enlace a la lista conserva la cuenta del encabezado", () => {
    pintar({ lista: { periodo: "2026-11", cuenta_id: "c1" } }, PRECIO, "/?cuenta=c2");
    expect(screen.getByRole("link", { name: /En la lista de facturables/ })).toHaveAttribute(
      "href",
      "/consola/reportes/facturables?cuenta=c2&cuenta_id=c1&periodo=2026-11",
    );
  });

  it("con una sola entrada no hay historial", () => {
    pintar({ historial: [cambio({})] });
    expect(screen.queryByRole("heading", { name: "Historial del precio" })).not.toBeInTheDocument();
  });

  it("dice qué cambió, de cuánto a cuánto, quién y por qué, en el orden de la API (D-07, D-21)", () => {
    pintar({
      historial: [
        cambio({ causa: "LLEGADA", antes: 9000, despues: null }),
        cambio({ causa: "DESTINO", antes: 8000, despues: 9000 }),
        cambio({ causa: "ASIGNACION", despues: 8000, motivo: "Acordado con la cuenta", autor: "Ana Pérez" }),
        cambio({ causa: "CORRECCION", antes: 30000, despues: 3000, motivo: "Valor mal digitado\nen la carga" }),
        cambio({ causa: "PESO", antes: 8000, despues: 9500, peso: { antes: "4.000", despues: "7.200" } }),
        cambio({ causa: "INICIAL", despues: 8000 }),
      ],
    });
    expect(screen.getByRole("heading", { level: 3, name: "Historial del precio" })).toBeInTheDocument();
    const [llegada, destino, asignacion, correccion, peso, inicial] = entradas();
    expect(llegada).toContain("Llegó la llegada a bodega: de $ 9.000 → a sin tarifa");
    expect(destino).toContain("Cambiaron los bultos: de $ 8.000 → a $ 9.000");
    expect(asignacion).toContain("Tarifa asignada: $ 8.000");
    expect(asignacion).toContain("Acordado con la cuenta");
    expect(asignacion).toContain("Ana Pérez · 2027-01-05 10:00");
    expect(correccion).toContain("Tarifa corregida: de $ 30.000 → a $ 3.000");
    expect(peso).toContain("Peso corregido, de 4 kg a 7,2 kg: de $ 8.000 → a $ 9.500");
    expect(inicial).toContain("Precio inicial: $ 8.000");
    // El motivo, completo y en sus líneas.
    expect(screen.getByText(/Valor mal digitado/)).toHaveClass("whitespace-pre-wrap", "break-words");
  });

  it("el cambio de lo que se cobra por devolver va en su línea", () => {
    pintar({
      historial: [
        cambio({ causa: "CORRECCION", antes: 8000, despues: 8000, devolucion: { antes: 4000, despues: null } }),
        cambio({}),
      ],
    });
    expect(entradas()[0]).toContain("Devolución: de $ 4.000 → a no se cobra");
  });

  it("ofrece «Asignar tarifa» solo si la API la permite, y no sin conexión", async () => {
    const { unmount } = pintar({}, SIN_TARIFA);
    expect(screen.queryByRole("button", { name: /Asignar tarifa/ })).not.toBeInTheDocument();
    unmount();
    pintar({ motivo: "ANTERIOR_A_LA_TARIFA", acciones_permitidas: ["ASIGNAR"] }, SIN_TARIFA);
    expect(screen.getByText("Aceptado antes de la primera tarifa")).toBeInTheDocument();
    const boton = screen.getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" });
    await userEvent.click(boton);
    expect(alAsignar).toHaveBeenCalled();
    act(() => onlineManager.setOnline(false));
    expect(boton).toBeDisabled();
  });
});
