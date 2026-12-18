import "fake-indexeddb/auto";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db, type EventoPendiente, type FotoPendiente } from "../db";
import { NoSePudoSubir } from "./NoSePudoSubir";
import { MOTIVO_DESCONOCIDO, textoMotivo } from "./textos";

// textos importa consultas, que crea el cliente de Supabase: aquí no hace falta.
vi.mock("../lib", () => ({ supabase: {}, api: {} }));

function item(n: number, extra: Partial<EventoPendiente> = {}): EventoPendiente {
  return {
    id: `e${n}`,
    usuario_id: "U1",
    tipo: "CUSTODIA_REPARTIDOR",
    fecha: "2026-12-16",
    seq: n,
    hora_dispositivo: "2026-12-16T14:00:00.000Z",
    payload: {},
    guia: `LUCG-${n}`,
    codigo_mostrado: `LUCG-${n}-01`,
    estado: "rechazado",
    intentos: 1,
    visto: false,
    ...extra,
  };
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

describe("textoMotivo (D-14)", () => {
  it("traduce los códigos conocidos y usa el texto por defecto para los demás", () => {
    expect(textoMotivo("NO_EN_TU_HOJA")).toBe("Este bulto ya no está en tu hoja");
    expect(textoMotivo("CODIGO_RARO")).toBe(MOTIVO_DESCONOCIDO);
    expect(textoMotivo(undefined)).toBe(MOTIVO_DESCONOCIDO);
    expect(textoMotivo("toString")).toBe(MOTIVO_DESCONOCIDO);
  });
});

describe("NoSePudoSubir (D-14, R43)", () => {
  it("lista los rechazados no vistos del usuario con guía, código y motivo", async () => {
    await db.eventos_pendientes.bulkAdd([
      item(1, { motivo: "NO_EN_TU_HOJA" }),
      item(2, { motivo: "CODIGO_RARO" }),
      item(3, { motivo: "LO_TIENE_OTRO", visto: true }),
      item(4, { motivo: "LO_TIENE_OTRO", usuario_id: "U2" }),
      item(5, { estado: "pendiente" }),
    ]);
    render(<NoSePudoSubir />);
    expect(await screen.findByText("Este bulto ya no está en tu hoja")).toBeInTheDocument();
    expect(screen.getByText(MOTIVO_DESCONOCIDO)).toBeInTheDocument();
    expect(screen.getByText("LUCG-1")).toBeInTheDocument();
    expect(screen.getByText("LUCG-1-01", { selector: "p" })).toBeInTheDocument();
    expect(screen.getAllByRole("alert")).toHaveLength(2);
    expect(screen.queryByText("Lo tiene otro repartidor")).toBeNull();
  });

  it("«Entendido» marca visto y lo quita de la lista, sin reenviarlo", async () => {
    await db.eventos_pendientes.bulkAdd([item(1, { motivo: "NO_EN_TU_HOJA" }), item(2, { motivo: "CODIGO_RARO" })]);
    render(<NoSePudoSubir />);
    const primero = (await screen.findByText("Este bulto ya no está en tu hoja")).closest("li");
    await userEvent.setup().click(within(primero as HTMLElement).getByRole("button", { name: /Entendido/ }));
    await waitFor(() => expect(screen.queryByText("Este bulto ya no está en tu hoja")).toBeNull());
    const fila = await db.eventos_pendientes.get("e1");
    expect(fila).toMatchObject({ estado: "rechazado", visto: true, intentos: 1 });
    expect(await db.eventos_pendientes.get("e2")).toMatchObject({ estado: "rechazado", visto: false });
    expect(screen.getByText(MOTIVO_DESCONOCIDO)).toBeInTheDocument();
  });

  it("sin rechazados muestra «No hay nada sin subir»", async () => {
    await db.eventos_pendientes.add(item(1, { estado: "pendiente" }));
    render(<NoSePudoSubir />);
    expect(await screen.findByText("No hay nada sin subir")).toBeInTheDocument();
  });

  it("PAYLOAD_INVALIDO usa el texto del tipo del ítem: entrega o recepción", async () => {
    await db.eventos_pendientes.bulkAdd([
      item(1, { tipo: "ENTREGA", motivo: "PAYLOAD_INVALIDO" }),
      item(2, { tipo: "CUSTODIA_REPARTIDOR", motivo: "PAYLOAD_INVALIDO" }),
    ]);
    render(<NoSePudoSubir />);
    expect(
      await screen.findByText("Un dato de la entrega quedó mal escrito (nombre, documento u observaciones). Regístrala otra vez"),
    ).toBeInTheDocument();
    expect(screen.getByText("La recepción llegó incompleta. Escanea el bulto de nuevo con señal")).toBeInTheDocument();
  });

  it("aparece sola cuando la sincronización rechaza algo (liveQuery)", async () => {
    render(<NoSePudoSubir />);
    expect(await screen.findByText("No hay nada sin subir")).toBeInTheDocument();
    await db.eventos_pendientes.add(item(7, { motivo: "TELEFONO_DESACTIVADO" }));
    expect(await screen.findByText("Este teléfono fue desactivado antes de subirlo")).toBeInTheDocument();
  });

  it("muestra las fotos y firmas que el servidor no aceptó; «Entendido» borra sus bytes (WR-04)", async () => {
    const foto = (id: string, extra: Partial<FotoPendiente> = {}): FotoPendiente => ({
      id,
      usuario_id: "U1",
      entrega_id: "ENT1",
      clase: "FOTO",
      sha256: "ab",
      bytes: 1,
      datos: new ArrayBuffer(1),
      tipo: "image/jpeg",
      estado: "rechazada",
      motivo: "EVIDENCIA_DISTINTA",
      guia: "LUCG-9",
      ...extra,
    });
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2", { clase: "FIRMA" }), foto("F3", { usuario_id: "U2" }), foto("F4", { estado: "pendiente" })]);
    render(<NoSePudoSubir />);
    expect(await screen.findByText("No pudimos subir esta foto de la entrega. Avisa al coordinador")).toBeInTheDocument();
    expect(screen.getByText("No pudimos subir la firma de esta entrega. Avisa al coordinador")).toBeInTheDocument();
    expect(screen.getAllByRole("alert")).toHaveLength(2);
    const primera = screen.getByText("No pudimos subir esta foto de la entrega. Avisa al coordinador").closest("li");
    await userEvent.setup().click(within(primera as HTMLElement).getByRole("button", { name: /Entendido/ }));
    await waitFor(() => expect(screen.queryByText("No pudimos subir esta foto de la entrega. Avisa al coordinador")).toBeNull());
    expect(await db.fotos_pendientes.get("F1")).toBeUndefined();
    expect((await db.fotos_pendientes.toCollection().primaryKeys()).sort()).toEqual(["F2", "F3", "F4"]);
  });

  describe("rechazo con conflicto (3.5, D-10)", () => {
    const foto = (id: string, entrega_id: string): FotoPendiente => ({
      id,
      usuario_id: "U1",
      entrega_id,
      clase: "FOTO",
      sha256: "ab",
      bytes: 1,
      datos: new ArrayBuffer(1),
      tipo: "image/jpeg",
      estado: "pendiente",
      guia: "LUCG-1",
    });

    it("con conflicto: alerta (no error) que dice que el coordinador lo revisa", async () => {
      await db.eventos_pendientes.add(item(1, { tipo: "NOVEDAD", motivo: "HOJA_CERRADA", conflicto: true }));
      render(<NoSePudoSubir />);
      const texto = await screen.findByText("El coordinador lo revisa. No tienes que hacer nada más.");
      const aviso = texto.closest("[role]");
      expect(aviso).toHaveAttribute("role", "status");
      expect(screen.queryByRole("alert")).toBeNull();
      expect(screen.getByText("LUCG-1")).toBeInTheDocument();
    });

    it("sin conflicto (o sin el campo) sigue como rechazo técnico: error y sin el texto del coordinador", async () => {
      await db.eventos_pendientes.bulkAdd([item(1, { motivo: "NO_EN_TU_HOJA", conflicto: false }), item(2, { motivo: "CODIGO_RARO" })]);
      render(<NoSePudoSubir />);
      expect(await screen.findByText("Este bulto ya no está en tu hoja")).toBeInTheDocument();
      expect(screen.getAllByRole("alert")).toHaveLength(2);
      expect(screen.queryByText("El coordinador lo revisa. No tienes que hacer nada más.")).toBeNull();
    });

    it("«Entendido» de un conflicto lo marca visto y no toca sus fotos, que siguen por subir (Pitfall 12)", async () => {
      await db.eventos_pendientes.add(item(1, { tipo: "ENTREGA", motivo: "YA_ENTREGADO", conflicto: true }));
      await db.fotos_pendientes.bulkAdd([foto("F1", "e1"), foto("F2", "e1")]);
      render(<NoSePudoSubir />);
      const texto = await screen.findByText("El coordinador lo revisa. No tienes que hacer nada más.");
      await userEvent.setup().click(within(texto.closest("li") as HTMLElement).getByRole("button", { name: /Entendido/ }));
      await waitFor(() => expect(screen.queryByText("El coordinador lo revisa. No tienes que hacer nada más.")).toBeNull());
      expect(await db.eventos_pendientes.get("e1")).toMatchObject({ estado: "rechazado", visto: true, conflicto: true });
      expect((await db.fotos_pendientes.toCollection().primaryKeys()).sort()).toEqual(["F1", "F2"]);
      expect(await screen.findByText("No hay nada sin subir")).toBeInTheDocument();
    });

    it("mezcla: el técnico y el de conflicto se ven cada uno con su aviso", async () => {
      await db.eventos_pendientes.bulkAdd([
        item(1, { motivo: "NO_EN_TU_HOJA" }),
        item(2, { tipo: "NOVEDAD", motivo: "HOJA_CERRADA", conflicto: true }),
      ]);
      render(<NoSePudoSubir />);
      expect(await screen.findByText("El coordinador lo revisa. No tienes que hacer nada más.")).toBeInTheDocument();
      expect(screen.getAllByRole("alert")).toHaveLength(1);
      expect(within(screen.getByRole("alert")).getByText("Este bulto ya no está en tu hoja")).toBeInTheDocument();
    });
  });
});
