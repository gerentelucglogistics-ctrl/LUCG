import "fake-indexeddb/auto";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { borrarDatosLocales } from "../cola/ruta";
import { db, type EventoPendiente } from "../db";
import { Salir } from "./Salir";

const simulado = vi.hoisted(() => ({ llamadas: [] as string[], signOut: vi.fn(), antesDeBorrar: null as null | (() => Promise<void>) }));

vi.mock("../lib", () => ({ supabase: { auth: { signOut: simulado.signOut } }, api: {} }));

vi.mock("../cola/ruta", async (original) => {
  const real = await original<typeof import("../cola/ruta")>();
  return {
    ...real,
    borrarDatosLocales: vi.fn(async () => {
      simulado.llamadas.push("borrarDatosLocales");
      await simulado.antesDeBorrar?.();
      return real.borrarDatosLocales();
    }),
  };
});

function item(n: number, extra: Partial<EventoPendiente> = {}): EventoPendiente {
  return { id: `e${n}`, usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-16", seq: n, hora_dispositivo: "2026-12-16T14:00:00.000Z", payload: {}, guia: "G", codigo_mostrado: "G-01", estado: "pendiente", intentos: 0, ...extra };
}

beforeEach(async () => {
  simulado.llamadas = [];
  simulado.antesDeBorrar = null;
  simulado.signOut.mockReset().mockImplementation(async () => {
    simulado.llamadas.push("signOut");
    return { error: null };
  });
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear(), db.meta.clear(), db.rutas.clear()]);
  await db.meta.bulkPut([
    { clave: "usuario_id", valor: "U1" },
    { clave: "dispositivo_id", valor: "D1" },
  ]);
  localStorage.setItem("lucg.dispositivo_id", "D1");
});

function montar() {
  const cliente = new QueryClient();
  return render(
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={["/"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Routes>
          <Route path="/" element={<Salir />} />
          <Route path="/ingreso" element={<p>Pantalla de ingreso</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const TEXTO_4 = "Tienes 4 recepciones sin subir. Conéctate y espera a que suban antes de salir.";

describe("Salir (D-04)", () => {
  it("con 3 pendientes y 1 rechazado no visto muestra el diálogo sin salir", async () => {
    await db.eventos_pendientes.bulkAdd([
      item(1),
      item(2),
      item(3, { estado: "enviando" }),
      item(4, { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: false }),
      item(5, { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: true }),
    ]);
    montar();
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    const dialogo = await screen.findByRole("dialog");
    expect(dialogo).toHaveTextContent(TEXTO_4);
    expect(screen.getAllByRole("button").filter((b) => dialogo.contains(b)).map((b) => b.textContent)).toEqual(["Entendido"]);
    expect(simulado.signOut).not.toHaveBeenCalled();
    expect(simulado.llamadas).toEqual([]);
    expect(await db.eventos_pendientes.count()).toBe(5);
  });

  it("con la cola vacía (o solo rechazados vistos) borra los datos locales, cierra la sesión local y va al ingreso", async () => {
    await db.eventos_pendientes.add(item(1, { estado: "rechazado", motivo: "LO_TIENE_OTRO", visto: true }));
    await db.rutas.put({ fecha: "2026-12-16", version: "v", generada_en: "x", descargada_en: "x", hoja: null, paradas: [] });
    montar();
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByText("Pantalla de ingreso")).toBeInTheDocument();
    expect(simulado.llamadas).toEqual(["borrarDatosLocales", "signOut"]);
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
    expect(await db.rutas.count()).toBe(0);
    expect(await db.meta.get("usuario_id")).toBeUndefined();
    expect((await db.meta.get("dispositivo_id"))?.valor).toBe("D1");
    expect(localStorage.getItem("lucg.dispositivo_id")).toBe("D1");
  });

  it("si borrarDatosLocales lanza HAY_PENDIENTES (carrera) no cierra la sesión y muestra el diálogo", async () => {
    // Entre el conteo y el borrado entra una recepción a la cola.
    simulado.antesDeBorrar = async () => {
      await db.eventos_pendientes.add(item(9));
    };
    montar();
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Tienes 1 recepción sin subir. Conéctate y espera a que suban antes de salir.");
    expect(simulado.llamadas).toEqual(["borrarDatosLocales"]);
    expect(simulado.signOut).not.toHaveBeenCalled();
    expect(screen.queryByText("Pantalla de ingreso")).toBeNull();
    expect((await db.meta.get("usuario_id"))?.valor).toBe("U1");
  });

  it("con fotos de una entrega ya subida por subir no sale y lo dice (WR-05)", async () => {
    const foto = (id: string, estado: "pendiente" | "rechazada" = "pendiente", usuario_id = "U1") => ({
      id,
      usuario_id,
      entrega_id: "ENT1",
      clase: "FOTO" as const,
      sha256: "ab",
      bytes: 1,
      datos: new ArrayBuffer(1),
      tipo: "image/jpeg" as const,
      estado,
    });
    await db.eventos_pendientes.add(item(1));
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2", "rechazada"), foto("F3", "pendiente", "U2")]);
    montar();
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent(
      "Tienes 1 recepción y 2 fotos sin subir. Conéctate y espera a que suban antes de salir.",
    );
    expect(simulado.llamadas).toEqual([]);
    expect(simulado.signOut).not.toHaveBeenCalled();
    expect(await db.fotos_pendientes.count()).toBe(3);
  });

  it("con pendientes y rechazos sin ver de otro usuario sí sale y esos ítems se quedan en la cola (CR-01)", async () => {
    await db.eventos_pendientes.bulkAdd([
      item(1, { usuario_id: "U2" }),
      item(2, { usuario_id: "U2", estado: "rechazado", motivo: "TELEFONO_DESACTIVADO", visto: false }),
    ]);
    montar();
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByText("Pantalla de ingreso")).toBeInTheDocument();
    expect(simulado.llamadas).toEqual(["borrarDatosLocales", "signOut"]);
    expect((await db.eventos_pendientes.toArray()).map((e) => e.usuario_id)).toEqual(["U2", "U2"]);
  });

  it("si el borrado lanza HAY_PENDIENTES pero al volver a contar ya no hay nada, muestra el fallo y no sale", async () => {
    vi.mocked(borrarDatosLocales).mockImplementationOnce(async () => {
      simulado.llamadas.push("borrarDatosLocales");
      throw new Error("HAY_PENDIENTES");
    });
    montar();
    await userEvent.setup().click(screen.getByRole("button", { name: "Salir" }));
    expect(await screen.findByText("No pudimos salir. Toca «Salir» de nuevo.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(simulado.signOut).not.toHaveBeenCalled();
  });

  it("«Entendido» cierra el diálogo", async () => {
    await db.eventos_pendientes.add(item(1));
    montar();
    const usuario = userEvent.setup();
    await usuario.click(screen.getByRole("button", { name: "Salir" }));
    await usuario.click(await screen.findByRole("button", { name: "Entendido" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(simulado.signOut).not.toHaveBeenCalled();
  });
});
