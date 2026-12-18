import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { Conflictos, DetalleConflicto } from "./Conflictos";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

function conflicto(extra: Record<string, unknown> = {}) {
  return {
    id: "k1",
    tipo: "ENTREGA",
    motivo: "YA_EN_BODEGA",
    envio_id: "e1",
    guia: "LUCG-0001",
    bultos: [{ bulto_id: "b1", codigo_mostrado: "LUCG-0001-1", estado: "DEVUELTO_BODEGA" }],
    repartidor_nombre: "Ana Ruiz",
    hoja_ruta_id: "h1",
    hora_dispositivo: "2026-12-17T15:00:00Z",
    hora_servidor: "2026-12-17T18:00:00Z",
    ultimo_en: "2026-12-17T18:05:00Z",
    veces: 2,
    estado: "ABIERTO",
    resuelto_en: null,
    // La API calcula qué acciones proceden: una entrega abierta se puede aplicar o descartar.
    acciones_permitidas: ["APLICAR", "DESCARTAR"],
    ...extra,
  };
}

const NOVEDAD = conflicto({
  id: "k2",
  tipo: "NOVEDAD",
  motivo: "HOJA_CERRADA",
  envio_id: "e2",
  guia: "LUCG-0002",
  bultos: [{ bulto_id: "b2", codigo_mostrado: "LUCG-0002-1", estado: "EN_RUTA" }],
  veces: 1,
  acciones_permitidas: ["DESCARTAR"],
});

function detalle(extra: Record<string, unknown> = {}) {
  return {
    ...conflicto(),
    dispositivo_id: "d1",
    receptor_tipo: "TITULAR",
    receptor_nombre: "Luz Pérez",
    documento: "******4321",
    causa: null,
    causa_nombre: null,
    nota: null,
    fecha_acordada: null,
    recaudo: "45000",
    observaciones: "Portería",
    mapa: "https://maps.example/?q=7.88,-76.63",
    precision_m: 12,
    marca_ubicacion: null,
    evidencias: [
      { id: "f1", clase: "FOTO", subida: true, url: "https://firmada.example/f1", expira_en_segundos: 300 },
      { id: "f2", clase: "FOTO", subida: false, url: null },
      { id: "f3", clase: "FIRMA", subida: true, url: "https://firmada.example/f3", expira_en_segundos: 300 },
    ],
    evidencias_pendientes: 2,
    avisos: [{ bulto_id: "b1", codigo: "EN_BODEGA", estado: "DEVUELTO_BODEGA" }],
    resuelto_por_nombre: null,
    motivo_resolucion: null,
    ...extra,
  };
}

let permisos: string[] = [];

function responder({
  lista = () => ({ data: [conflicto(), NOVEDAD] }),
  ficha = () => ({ data: detalle() }),
}: { lista?: () => unknown; ficha?: () => unknown } = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/conflictos") return lista();
    if (ruta === "/api/v1/conflictos/{conflicto_id}") return ficha();
    return { data: {} };
  });
}

const consultasPedidas = () =>
  GET.mock.calls.filter((c) => c[0] === "/api/v1/conflictos").map((c) => c[1].params.query);

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{l.pathname + l.search}</output>;
}

function abrir(ruta = "/consola/rutas/conflictos") {
  return renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/rutas/conflictos" element={<Conflictos />} />
        <Route path="/consola/rutas/conflictos/:id" element={<DetalleConflicto />} />
        <Route path="/consola/envios/:id" element={<p>Detalle del envío</p>} />
      </Routes>
      <Ubicacion />
    </>,
    { ruta },
  );
}

const fila = (tabla: HTMLElement, guia: string) => within(tabla).getByRole("link", { name: guia }).closest("tr")!;
const botones = (tabla: HTMLElement, guia: string) =>
  within(fila(tabla, guia))
    .queryAllByRole("button")
    .map((b) => b.textContent);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = ["conflictos.ver"];
  act(() => onlineManager.setOnline(true));
});

afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Conflictos: bandeja (D-04, D-06)", () => {
  it("cada fila muestra guía con enlace, tipo, motivo en palabras simples, repartidor, hora del teléfono y veces", async () => {
    responder();
    abrir("/consola/rutas/conflictos?cuenta=imile");
    const tabla = await screen.findByRole("table", { name: "Conflictos" });
    const celdas = within(fila(tabla, "LUCG-0001"))
      .getAllByRole("cell")
      .map((c) => c.textContent);
    expect(celdas).toEqual([
      "LUCG-0001",
      "Entrega",
      "El paquete ya estaba de vuelta en bodega.",
      "Ana Ruiz",
      "2026-12-17 10:00",
      "2",
      "Ver detalle",
    ]);
    expect(within(tabla).getByRole("link", { name: "LUCG-0001" })).toHaveAttribute("href", "/consola/envios/e1?cuenta=imile");
    expect(within(tabla).getByRole("link", { name: "Ver detalle LUCG-0001" })).toHaveAttribute(
      "href",
      "/consola/rutas/conflictos/k1?cuenta=imile",
    );
  });

  it("sin filtros pide los abiertos (el estado por defecto de la API) y el selector dice «Abierto»", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Conflictos" });
    expect(consultasPedidas()).toEqual([{}]);
    expect(screen.getByRole("combobox", { name: "Estado" })).toHaveTextContent("Abierto");
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
  });

  it("?estado=DESCARTADO lista los descartados; elegir otro estado actualiza la URL", async () => {
    responder();
    abrir("/consola/rutas/conflictos?estado=DESCARTADO");
    await screen.findByRole("table", { name: "Conflictos" });
    expect(consultasPedidas()).toEqual([{ estado: "DESCARTADO" }]);

    await userEvent.click(screen.getByRole("combobox", { name: "Estado" }));
    await userEvent.click(await screen.findByRole("option", { name: "Aplicado" }));
    await waitFor(() => expect(consultasPedidas()).toContainEqual({ estado: "APLICADO" }));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("estado=APLICADO");

    await userEvent.click(screen.getByRole("combobox", { name: "Estado" }));
    await userEvent.click(await screen.findByRole("option", { name: "Abierto" }));
    await waitFor(() => expect(screen.getByTestId("ubicacion")).toHaveTextContent(/^\/consola\/rutas\/conflictos$/));
  });

  it("?hoja= y ?envio= filtran por hoja de ruta y por envío; «Limpiar filtros» los quita", async () => {
    responder();
    abrir("/consola/rutas/conflictos?hoja=h1&envio=e1");
    await screen.findByRole("table", { name: "Conflictos" });
    expect(consultasPedidas()).toEqual([{ hoja_ruta_id: "h1", envio_id: "e1" }]);
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    await waitFor(() => expect(consultasPedidas()).toContainEqual({}));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent(/^\/consola\/rutas\/conflictos$/);
  });

  it("un estado desconocido en la URL no llega a la API", async () => {
    responder();
    abrir("/consola/rutas/conflictos?estado=BORRADO");
    await screen.findByRole("table", { name: "Conflictos" });
    expect(consultasPedidas()).toEqual([{}]);
  });

  it("con conflictos.resolver: ENTREGA ofrece «Aplicar» y «Descartar», NOVEDAD solo «Descartar» (acciones_permitidas)", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Conflictos" });
    await waitFor(() => expect(botones(tabla, "LUCG-0001")).toEqual(["Aplicar", "Descartar"]));
    expect(botones(tabla, "LUCG-0002")).toEqual(["Descartar"]);
  });

  it("el navegador no deduce acciones: una ENTREGA sin APLICAR permitido solo ofrece «Descartar»", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder({ lista: () => ({ data: [conflicto({ acciones_permitidas: ["DESCARTAR"] })] }) });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Conflictos" });
    await within(tabla).findByRole("button", { name: "Descartar LUCG-0001" });
    expect(within(tabla).queryByRole("button", { name: "Aplicar LUCG-0001" })).not.toBeInTheDocument();
  });

  it("descartar desde la lista pide el motivo y muestra el éxito sobre la tabla", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder();
    POST.mockResolvedValue({
      data: { conflicto_id: "k2", estado: "DESCARTADO", accion: "DESCARTAR", bultos: [], avisos: [], recaudo_cobrado: false },
      response: new Response(),
    });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Conflictos" });
    await userEvent.click(await within(tabla).findByRole("button", { name: "Descartar LUCG-0002" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "La hoja se cerró a tiempo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Descartar" }));
    expect(await screen.findByText("Se descartó el conflicto del envío LUCG-0002.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    const [ruta, opciones] = POST.mock.calls[0]!;
    expect(ruta).toBe("/api/v1/conflictos/{conflicto_id}/resolucion");
    expect(opciones.params.path).toEqual({ conflicto_id: "k2" });
    expect(opciones.body).toEqual({ accion: "DESCARTAR", motivo: "La hoja se cerró a tiempo" });
  });

  it("sin conflictos.resolver no hay columna de acciones ni botones", async () => {
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Conflictos" });
    await waitFor(() => expect(GET.mock.calls.some(([r]) => r === "/api/v1/yo")).toBe(true));
    expect(within(tabla).queryByRole("columnheader", { name: "Acciones" })).not.toBeInTheDocument();
    expect(within(tabla).queryByRole("button")).not.toBeInTheDocument();
  });

  it("sin red los botones quedan deshabilitados", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Conflictos" });
    const aplicar = await within(tabla).findByRole("button", { name: "Aplicar LUCG-0001" });
    expect(aplicar).toBeEnabled();
    act(() => onlineManager.setOnline(false));
    await waitFor(() => expect(aplicar).toBeDisabled());
    expect(within(tabla).getByRole("button", { name: "Descartar LUCG-0002" })).toBeDisabled();
  });

  it("sin conflictos muestra el vacío con instrucción; con filtros, el vacío de filtros", async () => {
    responder({ lista: () => ({ data: [] }) });
    const { unmount } = abrir();
    expect(await screen.findByText("No hay conflictos abiertos.")).toBeInTheDocument();
    expect(screen.getByText("Cuando el sistema no acepte algo que subió un repartidor, aparece aquí.")).toBeInTheDocument();
    unmount();
    abrir("/consola/rutas/conflictos?estado=APLICADO");
    expect(await screen.findByText("Ningún conflicto coincide")).toBeInTheDocument();
  });

  it("un error muestra «Reintentar» y vuelve a pedir", async () => {
    let fallar = true;
    responder({
      lista: () =>
        fallar ? { data: undefined, error: { title: "ERROR" }, response: new Response(null, { status: 500 }) } : { data: [conflicto()] },
    });
    abrir();
    const reintentar = await screen.findByRole("button", { name: "Reintentar" });
    fallar = false;
    await userEvent.click(reintentar);
    expect(await screen.findByRole("table", { name: "Conflictos" })).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder();
    abrir();
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});

describe("Conflictos: detalle (D-06, D-07, D-09)", () => {
  it("muestra el documento tal como llega, el receptor, el cobro, las fotos firmadas y cuántas faltan", async () => {
    responder();
    abrir("/consola/rutas/conflictos/k1?cuenta=imile");
    expect(await screen.findByRole("heading", { name: "Conflicto del envío LUCG-0001" })).toBeInTheDocument();
    expect(screen.getByText("******4321")).toBeInTheDocument();
    expect(screen.getByText("TITULAR · Luz Pérez")).toBeInTheDocument();
    expect(screen.getByText("$ 45.000")).toBeInTheDocument();
    expect(screen.getByText("Portería")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver foto 1" })).toHaveAttribute("href", "https://firmada.example/f1");
    expect(screen.getByRole("link", { name: "Ver firma" })).toHaveAttribute("href", "https://firmada.example/f3");
    expect(screen.queryByRole("link", { name: "Ver foto 2" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver punto en el mapa" })).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText("Faltan 2 fotos por subir")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a conflictos" })).toHaveAttribute("href", "/consola/rutas/conflictos?cuenta=imile");
    const [ruta, opciones] = GET.mock.calls.find((c) => c[0] === "/api/v1/conflictos/{conflicto_id}")!;
    expect(ruta).toBe("/api/v1/conflictos/{conflicto_id}");
    expect(opciones.params.path).toEqual({ conflicto_id: "k1" });
  });

  it("con una sola foto pendiente dice «Falta 1 foto por subir»; sin pendientes no dice nada", async () => {
    responder({ ficha: () => ({ data: detalle({ evidencias_pendientes: 1 }) }) });
    const { unmount } = abrir("/consola/rutas/conflictos/k1");
    expect(await screen.findByText("Falta 1 foto por subir")).toBeInTheDocument();
    unmount();
    responder({ ficha: () => ({ data: detalle({ evidencias_pendientes: 0 }) }) });
    abrir("/consola/rutas/conflictos/k1");
    await screen.findByRole("heading", { name: "Conflicto del envío LUCG-0001" });
    expect(screen.queryByText(/por subir/)).not.toBeInTheDocument();
  });

  it("muestra los avisos por bulto con el código del bulto y el estado de hoy de cada bulto", async () => {
    responder();
    abrir("/consola/rutas/conflictos/k1");
    const avisos = await screen.findByRole("group", { name: "Para tener en cuenta" });
    expect(within(avisos).getByText("El bulto LUCG-0001-1 ya volvió a bodega.")).toBeInTheDocument();
    expect(screen.getByText("LUCG-0001-1")).toBeInTheDocument();
    expect(screen.getByText(/Devuelto a bodega/)).toBeInTheDocument();
  });

  it("los avisos SIN_RELACION y TELEFONO_REVOCADO se muestran sin quitar Aplicar ni Descartar", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder({
      ficha: () => ({
        data: detalle({
          motivo: "TELEFONO_DESACTIVADO",
          acciones_permitidas: ["APLICAR", "DESCARTAR"],
          avisos: [
            { bulto_id: "b1", codigo: "TELEFONO_REVOCADO", estado: "EN_RUTA" },
            { bulto_id: "b1", codigo: "SIN_RELACION", estado: "EN_RUTA" },
          ],
        }),
      }),
    });
    abrir("/consola/rutas/conflictos/k1");
    const avisos = await screen.findByRole("group", { name: "Para tener en cuenta" });
    expect(within(avisos).getByText("El teléfono estaba desactivado cuando se reportó.")).toBeInTheDocument();
    expect(within(avisos).getByText("Este repartidor no tenía el bulto LUCG-0001-1 asignado.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Aplicar LUCG-0001" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Descartar LUCG-0001" })).toBeEnabled();
  });

  it("los botones del detalle salen de acciones_permitidas y solo con conflictos.resolver", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder({ ficha: () => ({ data: detalle({ acciones_permitidas: ["DESCARTAR"] }) }) });
    abrir("/consola/rutas/conflictos/k1");
    expect(await screen.findByRole("button", { name: "Descartar LUCG-0001" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aplicar LUCG-0001" })).not.toBeInTheDocument();
  });

  it("un conflicto resuelto muestra quién, cuándo y el motivo, sin botones", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder({
      ficha: () => ({
        data: detalle({
          estado: "DESCARTADO",
          acciones_permitidas: [],
          resuelto_en: "2026-12-18T14:00:00Z",
          resuelto_por_nombre: "Carla Gómez",
          motivo_resolucion: "El paquete ya se entregó por otra ruta",
        }),
      }),
    });
    abrir("/consola/rutas/conflictos/k1");
    expect(await screen.findByText("Carla Gómez")).toBeInTheDocument();
    expect(screen.getByText("El paquete ya se entregó por otra ruta")).toBeInTheDocument();
    expect(screen.getByText("Descartado")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /LUCG-0001/ })).not.toBeInTheDocument();
  });

  it("aplicar desde el detalle cierra el diálogo y muestra el éxito con el aviso de recaudo", async () => {
    permisos = ["conflictos.ver", "conflictos.resolver"];
    responder();
    POST.mockResolvedValue({
      data: {
        conflicto_id: "k1",
        estado: "APLICADO",
        accion: "APLICAR",
        bultos: [],
        avisos: [],
        recaudo_cobrado: true,
        aviso_recaudo: "Se registró el cobro de $ 45.000.",
      },
      response: new Response(),
    });
    abrir("/consola/rutas/conflictos/k1");
    await userEvent.click(await screen.findByRole("button", { name: "Aplicar LUCG-0001" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Confirmado con el cliente");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    expect(await screen.findByText("Se aplicó la entrega del envío LUCG-0001.")).toBeInTheDocument();
    expect(screen.getByText("Se registró el cobro de $ 45.000.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("un error del detalle muestra «Reintentar»", async () => {
    responder({ ficha: () => ({ data: undefined, error: { title: "ERROR" }, response: new Response(null, { status: 500 }) }) });
    abrir("/consola/rutas/conflictos/k1");
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });
});
