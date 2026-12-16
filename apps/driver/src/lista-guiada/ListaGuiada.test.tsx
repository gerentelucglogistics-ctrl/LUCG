import "fake-indexeddb/auto";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";
import { horaBogota } from "../hoja/formato";

const reenviarUltimos = vi.fn();
vi.mock("../cola/sync", () => ({ reenviarUltimos: (n: number) => reenviarUltimos(n) }));

import ListaGuiada from "./ListaGuiada";
import { PASOS_3_2, contarRecepciones, marcarPaso, pasosHechos } from "./pasos";

function almacenamiento(s: Partial<StorageManager> | undefined) {
  Object.defineProperty(navigator, "storage", { value: s, configurable: true });
}

function montar() {
  return render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ListaGuiada />
    </MemoryRouter>,
  );
}

const evento = (id: string, tipo: string) => ({
  id,
  usuario_id: "U1",
  tipo,
  fecha: "2026-12-16",
  seq: 1,
  hora_dispositivo: new Date().toISOString(),
  payload: {},
  guia: "LUCG000000123",
  codigo_mostrado: "LUCG000000123-01",
  intentos: 0,
});

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.eventos_enviados.clear(), db.pasos_prueba.clear()]);
  localStorage.clear();
  reenviarUltimos.mockReset();
  almacenamiento({ persist: async () => true, persisted: async () => true, estimate: async () => ({ usage: 1048576 }) });
});

afterEach(() => {
  almacenamiento(undefined);
});

describe("pasos de 3.2", () => {
  it("son 8, en el orden de la prueba humana", () => {
    expect(PASOS_3_2).toEqual(["modo_avion", "cinco_recepciones", "cierre_forzado", "reapertura", "reconexion", "todo_subido", "reenvio", "persist"]);
  });

  it("marcarPaso guarda el paso con su hora y pasosHechos devuelve el último registro", async () => {
    await marcarPaso("modo_avion");
    await marcarPaso("persist", { persistente: true });
    await db.pasos_prueba.add({ id: "viejo", paso: "diez_entregas", hecho_en: new Date().toISOString(), datos: {} });
    const hechos = await pasosHechos();
    expect(Object.keys(hechos).sort()).toEqual(["modo_avion", "persist"]);
    expect(hechos.persist?.datos).toEqual({ persistente: true });
    expect(hechos.modo_avion?.hecho_en).toMatch(/Z$/);
  });

  it("contarRecepciones cuenta solo CUSTODIA_REPARTIDOR en pendientes y enviados", async () => {
    await db.eventos_pendientes.bulkAdd([
      { ...evento("p1", "CUSTODIA_REPARTIDOR"), estado: "pendiente" },
      { ...evento("p2", "INTENTO_EXITOSO"), estado: "pendiente" },
      { ...evento("p3", "RECEPCION"), estado: "pendiente" },
    ]);
    await db.eventos_enviados.bulkAdd([
      { ...evento("e1", "CUSTODIA_REPARTIDOR"), estado: "aceptado", enviado_en: new Date().toISOString() },
      { ...evento("e2", "INTENTO_PARCIAL"), estado: "duplicado", enviado_en: new Date().toISOString() },
    ]);
    expect(await contarRecepciones()).toBe(2);
  });
});

describe("ListaGuiada", () => {
  it("muestra los 8 pasos, marca el siguiente con su hora de Bogotá y lo guarda en pasos_prueba", async () => {
    const { container } = montar();
    expect(container.querySelector("[data-prototipo]")).not.toBeNull();
    const lista = await screen.findByRole("list", { name: "Pasos de la prueba" });
    expect(lista.querySelectorAll(":scope > li")).toHaveLength(8);

    await userEvent.click(await screen.findByRole("button", { name: "Marcar paso como hecho" }));
    await waitFor(async () => expect(await db.pasos_prueba.where("paso").equals("modo_avion").count()).toBe(1));
    const [fila] = await db.pasos_prueba.toArray();
    expect(await screen.findByText(`Activar modo avión · ${horaBogota(fila.hecho_en)}`)).toBeInTheDocument();
  });

  it("muestra el resultado de persist() y las recepciones del teléfono", async () => {
    await db.eventos_pendientes.add({ ...evento("p1", "CUSTODIA_REPARTIDOR"), estado: "pendiente" });
    montar();
    expect(await screen.findByText("Almacenamiento persistente")).toBeInTheDocument();
    expect(screen.getByText("Sí")).toBeInTheDocument();
    expect(await screen.findByText("Recepciones en el teléfono: 1 de 5")).toBeInTheDocument();
  });

  it("«Reenviar lo último» llama reenviarUltimos(5) y muestra el conteo por resultado", async () => {
    reenviarUltimos.mockResolvedValue({ aceptado: 0, duplicado: 5, rechazado: 0 });
    montar();
    await userEvent.click(await screen.findByRole("button", { name: "Reenviar lo último" }));
    expect(reenviarUltimos).toHaveBeenCalledWith(5);
    expect(await screen.findByText("Resultado: 5 duplicado · 0 aceptado · 0 rechazado")).toBeInTheDocument();
  });

  it("sin red al reenviar avisa y deja intentar de nuevo", async () => {
    reenviarUltimos.mockRejectedValue(new TypeError("Failed to fetch"));
    montar();
    await userEvent.click(await screen.findByRole("button", { name: "Reenviar lo último" }));
    expect(await screen.findByText("No hay señal. Intenta de nuevo cuando tengas red.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reenviar lo último" })).toBeEnabled();
  });

  it("si no puede leer el teléfono muestra el error con «Reintentar»", async () => {
    almacenamiento({
      persist: () => {
        throw new Error("sin permiso");
      },
    });
    montar();
    const reintentar = await screen.findByRole("button", { name: "Reintentar" });
    almacenamiento({ persist: async () => false, persisted: async () => false });
    await userEvent.click(reintentar);
    expect(await screen.findByText("Almacenamiento persistente")).toBeInTheDocument();
    expect(screen.getByText("No")).toBeInTheDocument();
  });
});
