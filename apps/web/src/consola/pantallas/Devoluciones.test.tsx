import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { Devoluciones, EstadoLoteInsignia } from "./Devoluciones";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const COORDINADOR = ["devoluciones.ver", "devoluciones.decidir", "devoluciones.armar", "devoluciones.confirmar"];
const BODEGA = ["devoluciones.ver", "devoluciones.armar"];

function porDevolver(extra: Record<string, unknown> = {}) {
  return {
    envio_id: "e1",
    guia: "LUCG-0001",
    referencia: "REF-9",
    cuenta_id: "c1",
    cuenta: "IMILE",
    bultos: 2,
    motivo: "Bulto dañado",
    decidido_por_nombre: "Carla",
    decidido_en: "2026-12-20T15:00:00Z",
    lote: { id: "l7", numero: 7 },
    acciones_devolucion: ["CANCELAR"],
    estado_operativo: "EN_BODEGA",
    estado_nombre: "En bodega",
    grupo_panel: "en-inventario",
    grupo_nombre: "En inventario",
    ...extra,
  };
}

function lote(extra: Record<string, unknown> = {}) {
  return {
    id: "l7",
    numero: 7,
    cuenta_id: "c1",
    cuenta: "IMILE",
    estado: "CON_DIFERENCIAS",
    referencia_aliado: "RET-55",
    abierto_en: "2026-12-19T15:00:00Z",
    cerrado_en: "2026-12-20T15:00:00Z",
    salida_en: null,
    bultos: 20,
    diferencias: 1,
    ...extra,
  };
}

let permisos: string[];
let envios: unknown[];
let lotes: unknown[];
let fallo403: boolean;

const pagina = (items: unknown[]) => ({ data: { items, total: items.length, posicion: 0, limite: 50 } });
const prohibido = () => ({ data: undefined, error: { title: "PERMISO_DENEGADO" }, response: { status: 403 } });
const consultas = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1].params.query);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = COORDINADOR;
  envios = [porDevolver()];
  lotes = [lote()];
  fallo403 = false;
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/devoluciones") return fallo403 ? prohibido() : pagina(envios);
    if (ruta === "/api/v1/devoluciones/lotes") return pagina(lotes);
    if (ruta === "/api/v1/devoluciones/cuentas") return { data: [{ id: "c1", nombre: "IMILE", envios_por_devolver: 1 }] };
    if (ruta === "/api/v1/devoluciones/motivos") {
      return { data: [{ valor: "CATALOGO:DANADO", codigo: "DANADO", nombre: "Bulto dañado", exige_observacion: false }] };
    }
    if (ruta === "/api/v1/devoluciones/envios/{envio_id}/propuesta") return { data: { lote: { id: "l7", numero: 7 } } };
    return { data: {} };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}

function abrir(ruta = "/consola/bodega/devoluciones") {
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/bodega/devoluciones" element={<Devoluciones />} />
        <Route path="*" element={null} />
      </Routes>
    </>,
    { ruta },
  );
}

const ubicacion = () => screen.getByTestId("ubicacion").textContent;
const tabla = () => screen.findByRole("table");
const titulos = () => screen.getAllByRole("tab").map((t) => t.textContent);

async function elegir(etiqueta: string, opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

describe("Devoluciones: «Por devolver»", () => {
  it("muestra las columnas en el orden de la API y conserva la cuenta de trabajo en los enlaces", async () => {
    abrir("/consola/bodega/devoluciones?cuenta=c9");
    const t = await tabla();
    expect(within(t).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Guía", "Referencia", "Cuenta", "Bultos", "Motivo", "Decidido", "Estado", "Lote", "Acciones",
    ]);
    expect(within(t).getByRole("link", { name: "LUCG-0001" })).toHaveAttribute("href", "/consola/envios/e1?cuenta=c9");
    expect(within(t).getByRole("link", { name: "Lote N.º 7" })).toHaveAttribute(
      "href",
      "/consola/bodega/devoluciones/lotes/l7?cuenta=c9",
    );
    expect(within(t).getByText("2026-12-20 10:00 · Carla")).toBeInTheDocument();
    expect(within(t).getByText("En bodega")).toBeInTheDocument();
    expect(await within(t).findByRole("button", { name: "Cancelar devolución LUCG-0001" })).toBeInTheDocument();
  });

  it("los filtros viajan con cuenta_id y motivo, y cambiarlos borra la posición", async () => {
    abrir("/consola/bodega/devoluciones?posicion=50");
    await tabla();
    expect(consultas("/api/v1/devoluciones")[0]).toEqual({ posicion: 50, limite: 50 });
    await elegir("Cuenta", "IMILE");
    await waitFor(() => expect(ubicacion()).toBe("/consola/bodega/devoluciones?cuenta_id=c1"));
    await elegir("Motivo", "Bulto dañado");
    await waitFor(() =>
      expect(consultas("/api/v1/devoluciones").at(-1)).toMatchObject({ cuenta_id: "c1", motivo: "CATALOGO:DANADO", posicion: 0 }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    await waitFor(() => expect(ubicacion()).toBe("/consola/bodega/devoluciones"));
  });

  it("cancelar desde la fila pide el motivo y muestra el éxito", async () => {
    POST.mockResolvedValue({ data: { envio_id: "e1" }, response: new Response() });
    abrir();
    await userEvent.click(await within(await tabla()).findByRole("button", { name: "Cancelar devolución LUCG-0001" }));
    const dialogo = await screen.findByRole("alertdialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "La cuenta pidió entregarlo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cancelar devolución" }));
    expect(await screen.findByText("La devolución del envío LUCG-0001 se canceló.")).toBeInTheDocument();
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/devoluciones/envios/{envio_id}/cancelacion");
  });

  it("vacío para el coordinador: cómo se marcan", async () => {
    envios = [];
    abrir();
    expect(await screen.findByText("No hay envíos por devolver")).toBeInTheDocument();
    expect(
      await screen.findByText("Márcalos desde Novedades, Retenidos, el detalle del envío o la pestaña «Marcar envíos»."),
    ).toBeInTheDocument();
  });

  it("vacío para bodega: aparecen cuando el coordinador los marca", async () => {
    permisos = BODEGA;
    envios = [];
    abrir();
    expect(await screen.findByText("Aparecen aquí cuando el coordinador los marca.")).toBeInTheDocument();
  });

  it("vacío con filtros ofrece limpiarlos", async () => {
    envios = [];
    abrir("/consola/bodega/devoluciones?cuenta_id=c1");
    expect(await screen.findByText("Ningún envío coincide")).toBeInTheDocument();
    expect(screen.getByText("Cambia o limpia los filtros.")).toBeInTheDocument();
  });

  it.each([
    ["por-devolver", "/api/v1/devoluciones", "No hay envíos por devolver"],
    ["lotes", "/api/v1/devoluciones/lotes", "Aún no hay lotes de devolución"],
  ])("%s: si la página quedó vacía vuelve a la última con filas (M-03)", async (tab, ruta, vacio) => {
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (r: string, o?: { params: { query: { posicion: number } } }) => {
      if (r !== ruta) return base(r, o);
      const { posicion } = o!.params.query;
      const fila = tab === "lotes" ? lote() : porDevolver();
      return { data: { items: posicion === 0 ? [fila] : [], total: 50, posicion, limite: 50 } };
    });
    abrir(`/consola/bodega/devoluciones?tab=${tab}&posicion=150`);
    await tabla();
    expect(ubicacion()).toBe(`/consola/bodega/devoluciones?tab=${tab}`);
    expect(consultas(ruta).map((q) => q.posicion)).toEqual([150, 0]);
    expect(screen.queryByText(vacio)).not.toBeInTheDocument();
  });

  it("un motivo que ya nadie tiene sigue filtrando; con otra forma no llega a la API (L-05)", async () => {
    envios = [];
    abrir("/consola/bodega/devoluciones?motivo=INTENTO:REHUSADO");
    expect(await screen.findByText("Ningún envío coincide")).toBeInTheDocument();
    expect(consultas("/api/v1/devoluciones").every((q) => q.motivo === "INTENTO:REHUSADO")).toBe(true);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Motivo" })).toHaveTextContent("Motivo del filtro"));
    GET.mockClear();
    abrir("/consola/bodega/devoluciones?motivo=cualquiera");
    await waitFor(() => expect(consultas("/api/v1/devoluciones")).not.toHaveLength(0));
    expect(consultas("/api/v1/devoluciones")[0].motivo).toBeUndefined();
  });

  it("si no cargan los motivos lo dice, deja reintentar y conserva el filtro (L-05)", async () => {
    const base = GET.getMockImplementation()!;
    let falla = true;
    GET.mockImplementation(async (r: string, o?: unknown) =>
      falla && r === "/api/v1/devoluciones/motivos"
        ? { data: undefined, error: { title: "ERROR" }, response: { status: 500 } }
        : base(r, o),
    );
    abrir("/consola/bodega/devoluciones?motivo=CATALOGO:DANADO");
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent("No pudimos cargar los motivos.");
    expect(consultas("/api/v1/devoluciones").every((q) => q.motivo === "CATALOGO:DANADO")).toBe(true);
    falla = false;
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(screen.getByRole("combobox", { name: "Motivo" })).toHaveTextContent("Bulto dañado");
  });

  it("un 403 de lectura muestra «Sin permiso»", async () => {
    fallo403 = true;
    abrir();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });
});

describe("Devoluciones: quién ve qué (D-07)", () => {
  it("bodega: dos pestañas, «Abrir lote» y sin «Cancelar devolución»", async () => {
    permisos = BODEGA;
    abrir("/consola/bodega/devoluciones?tab=marcar");
    const t = await tabla();
    expect(await screen.findByRole("button", { name: "Abrir lote" })).toBeInTheDocument();
    expect(titulos()).toEqual(["Por devolver", "Lotes"]);
    expect(screen.getByRole("tab", { name: "Por devolver" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("button", { name: /Cancelar devolución/ })).not.toBeInTheDocument();
    expect(within(t).queryByRole("columnheader", { name: "Acciones" })).not.toBeInTheDocument();
  });

  it("sin devoluciones.armar no hay «Abrir lote»", async () => {
    permisos = ["devoluciones.ver"];
    abrir();
    await tabla();
    expect(screen.queryByRole("button", { name: "Abrir lote" })).not.toBeInTheDocument();
  });

  it("«Abrir lote» abre su diálogo", async () => {
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Abrir lote" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("Abrir lote de devolución");
  });
});

describe("Devoluciones: «Lotes»", () => {
  it("muestra las columnas y la fila entera abre el lote", async () => {
    abrir("/consola/bodega/devoluciones?tab=lotes&cuenta=c9");
    const t = await tabla();
    expect(within(t).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Número", "Cuenta", "Referencia de devolución", "Estado", "Bultos", "Cerrado", "Salida", "Diferencias",
    ]);
    expect(within(t).getByRole("link", { name: "7" })).toHaveAttribute(
      "href",
      "/consola/bodega/devoluciones/lotes/l7?cuenta=c9",
    );
    expect(within(t).getByText("Con diferencias")).toBeInTheDocument();
    await userEvent.click(within(t).getByText("RET-55"));
    expect(ubicacion()).toBe("/consola/bodega/devoluciones/lotes/l7?cuenta=c9");
  });

  it("filtra por estado y borra la posición; un estado desconocido no se envía", async () => {
    abrir("/consola/bodega/devoluciones?tab=lotes&estado=OTRO&posicion=50");
    await tabla();
    expect(consultas("/api/v1/devoluciones/lotes")[0]).toEqual({ posicion: 50, limite: 50 });
    await elegir("Estado", "Recibido");
    await waitFor(() =>
      expect(consultas("/api/v1/devoluciones/lotes").at(-1)).toMatchObject({ estado: "RECIBIDO", posicion: 0 }),
    );
  });

  it("vacío y vacío con filtros", async () => {
    lotes = [];
    abrir("/consola/bodega/devoluciones?tab=lotes");
    expect(await screen.findByText("Aún no hay lotes de devolución")).toBeInTheDocument();
    await elegir("Estado", "Anulado");
    expect(await screen.findByText("Ningún lote coincide")).toBeInTheDocument();
  });
});

describe("EstadoLoteInsignia", () => {
  it.each([
    ["ABIERTO", "Abierto", "bg-estado-info"],
    ["CERRADO", "Cerrado, sin salida", "bg-estado-alerta"],
    ["LISTO_PARA_RECOGER", "Listo para recoger", "bg-estado-alerta"],
    ["CON_SALIDA", "Con salida, sin recibo", "bg-estado-info"],
    ["CON_DIFERENCIAS", "Con diferencias", "bg-estado-error"],
    ["RECIBIDO", "Recibido", "bg-estado-ok"],
    ["SIN_RECIBO", "Terminado sin recibo", "bg-muted"],
    ["ANULADO", "Anulado", "bg-muted"],
  ] as const)("%s muestra «%s» con su punto", (estado, texto, punto) => {
    renderConConsulta(<EstadoLoteInsignia estado={estado} />);
    expect(screen.getByText(texto).querySelector("[aria-hidden]")).toHaveClass(punto);
  });
});
