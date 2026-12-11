import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Conteo from "./Conteo";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

let lectorCamara: ((r: { texto: string; ms: number }) => void) | undefined;
vi.mock("../lib/escaner", () => ({
  iniciarEscaneo: vi.fn(async (_v: HTMLVideoElement, alLeer: (r: { texto: string; ms: number }) => void) => {
    lectorCamara = alLeer;
    return () => undefined;
  }),
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({ data: undefined, error: { title }, response: new Response(null, { status }) });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const DETALLE = "/api/v1/inventario/conteos/{conteo_id}";
const LEER = "/api/v1/inventario/conteos/{conteo_id}/lecturas";
const CERRAR = "/api/v1/inventario/conteos/{conteo_id}/cierre";
const ANULAR = "/api/v1/inventario/conteos/{conteo_id}/anulacion";
const PDF = "/api/v1/inventario/conteos/{conteo_id}/pdf";
const HUELLA = "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789";

function ficha(extra: Record<string, unknown> = {}) {
  return {
    id: "k1",
    numero: 7,
    bodega_id: "bod1",
    bodega: "Bodega Apartadó",
    filtro_cuenta_id: null,
    cuenta: null,
    filtro_zona_id: "z1",
    zona: "Zona A",
    estado: "ABIERTO",
    abierto_por: "u1",
    abierto_por_nombre: "Ana Bodega",
    abierto_en: "2026-12-10T15:00:00Z",
    cerrado_en: null,
    anulado_en: null,
    totales: null,
    motivo_anulacion: null,
    leidos: 3,
    ultimas: [
      {
        id: "l1",
        codigo_leido: "LUCG-000100-1",
        resultado: "IDENTIFICADO",
        envio_id: "e0",
        bulto_id: "b0",
        guia_lucg: "LUCG-000100",
        leido_en: "2026-12-10T15:05:00Z",
        hora_dispositivo: "2026-12-10T15:05:00Z",
      },
    ],
    contenido: null,
    huella: null,
    ...extra,
  };
}

function renglon(grupo: string, extra: Record<string, unknown> = {}) {
  return {
    grupo,
    bulto_id: `b-${grupo}`,
    envio_id: `e-${grupo}`,
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    guia_lucg: `G-${grupo}`,
    codigo_mostrado: `C-${grupo}`,
    estado: "RECIBIDO_BODEGA",
    custodia_tipo: "BODEGA",
    custodia_id: null,
    zona: "Zona A",
    codigo_leido: null,
    veces: null,
    ...extra,
  };
}

const CERRADO = ficha({
  estado: "CERRADO",
  cerrado_en: "2026-12-10T17:30:00Z",
  huella: HUELLA,
  contenido: {
    version: 1,
    conteo: { numero: 7, abierto_por_nombre: "Ana Bodega", cerrado_por_nombre: "Carlos Coordinador" },
    totales: { PRESENTE: 10, NO_ENCONTRADO: 2, FUERA_DE_INVENTARIO: 1, MOVIDO: 0, NO_IDENTIFICADO: 3, FUERA_DEL_FILTRO: 4 },
    renglones: [
      renglon("PRESENTE"),
      renglon("NO_ENCONTRADO"),
      renglon("FUERA_DE_INVENTARIO", { estado: "EN_RUTA", custodia_tipo: "REPARTIDOR" }),
      renglon("NO_IDENTIFICADO", { bulto_id: null, envio_id: null, cuenta: null, guia_lucg: null, codigo_mostrado: null, codigo_leido: "XYZ-999", veces: 2 }),
    ],
  },
  no_encontrados_actuales: [{ bulto_id: "b-NO_ENCONTRADO", estado: "RECIBIDO_BODEGA", movimiento_posterior: false, retenible: true }],
});

let permisos: string[] = [];

function responder(detalle: unknown = ok(ficha())) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === DETALLE) return detalle;
    if (ruta === PDF) return ok({ url: "https://firmada/conteo.pdf", expira_en_segundos: 300 });
    if (ruta === "/api/v1/bodega/motivos-bloqueo") return ok([{ codigo: "RETENIDO_POR_CUENTA", nombre: "Retenido por la cuenta", seleccionable: true }]);
    return ok({});
  });
}

/** Respuestas de POST por ruta, en orden; un `Error` se lanza. */
function postear(porRuta: Record<string, unknown[]>) {
  const colas = Object.fromEntries(Object.entries(porRuta).map(([k, v]) => [k, [...v]]));
  POST.mockImplementation(async (ruta: string) => {
    const r = colas[ruta]?.shift();
    if (r instanceof Error) throw r;
    return r ?? ok({});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/bodega/conteos/:id" element={<Conteo />} />
    </Routes>,
    { ruta: "/consola/bodega/conteos/k1" },
  );
}

async function leer(codigo: string) {
  const campo = await screen.findByLabelText("Código del bulto o guía");
  await userEvent.type(campo, `${codigo}{Enter}`);
}

const lista = () => screen.getByRole("list", { name: "Últimas lecturas" });

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = [];
  lectorCamara = undefined;
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Conteo abierto", () => {
  it("muestra el contador de la API y las últimas lecturas guardadas, sin reporte ni pestañas", async () => {
    responder();
    abrir();
    expect(await screen.findByRole("heading", { name: "Conteo de inventario N.º 7" })).toBeInTheDocument();
    expect(screen.getByText("Zona: Zona A")).toBeInTheDocument();
    expect(screen.getByTestId("leidos")).toHaveTextContent("3");
    expect(screen.getByText("bultos leídos")).toBeInTheDocument();
    expect(within(lista()).getByText("LUCG-000100")).toBeInTheDocument();
    expect(within(lista()).getByText("Leído")).toBeInTheDocument();
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Descargar PDF" })).not.toBeInTheDocument();
  });

  it("cada lectura lleva su clave y la hora fijada al leer, y muestra su resultado; el contador sigue a la API", async () => {
    responder();
    postear({
      [LEER]: [
        ok({ resultado: "LEIDO", guia_lucg: "LUCG-000123", codigo_mostrado: "LUCG-000123-1", leidos: 4 }),
        ok({ resultado: "YA_LEIDO", guia_lucg: "LUCG-000123", codigo_mostrado: "LUCG-000123-1", leidos: 4 }),
        ok({ resultado: "NO_IDENTIFICADO", guia_lucg: null, codigo_mostrado: null, leidos: 4 }),
        ok({ resultado: "AMBIGUO", guia_lucg: null, codigo_mostrado: null, leidos: 4 }),
        ok({ resultado: "LEER_CODIGO_BULTO", guia_lucg: null, codigo_mostrado: null, leidos: 4 }),
      ],
    });
    abrir();
    for (const codigo of ["A-1", "A-1", "X-9", "AMB-1", "GUIA-2"]) await leer(codigo);
    await waitFor(() => expect(llamadas(LEER)).toHaveLength(5));
    await waitFor(() => expect(screen.getByTestId("leidos")).toHaveTextContent("4"));
    const l = within(lista());
    await waitFor(() => expect(l.getByText("Lea el rótulo o la etiqueta LUCG de la caja")).toBeInTheDocument());
    expect(l.getAllByText("Leído")).toHaveLength(2); // la de la sesión y la guardada
    expect(l.getByText("Ya leído")).toBeInTheDocument();
    expect(l.getByText("No identificado")).toBeInTheDocument();
    expect(l.getByText("Ambiguo")).toBeInTheDocument();
    const claves = llamadas(LEER).map((o) => o.params.header["Idempotency-Key"]);
    for (const c of claves) expect(c).toMatch(UUID);
    expect(new Set(claves).size).toBe(5);
    expect(llamadas(LEER)[0].body).toMatchObject({ codigo: "A-1", hora_dispositivo: expect.any(String) });
    expect(llamadas(LEER)[0].params.path).toEqual({ conteo_id: "k1" });
  });

  it("un fallo de red ofrece «Reintentar» con la misma clave y la misma hora", async () => {
    responder();
    postear({ [LEER]: [new TypeError("Failed to fetch"), ok({ resultado: "LEIDO", guia_lucg: "LUCG-000123", codigo_mostrado: null, leidos: 4 })] });
    abrir();
    await leer("A-1");
    await userEvent.click(await within(lista()).findByRole("button", { name: "Reintentar A-1" }));
    await waitFor(() => expect(llamadas(LEER)).toHaveLength(2));
    const [primera, segunda] = llamadas(LEER);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(segunda.body.hora_dispositivo).toBe(primera.body.hora_dispositivo);
    expect(await within(lista()).findByText("LUCG-000123")).toBeInTheDocument();
  });

  it("409 CONTEO_CERRADO deshabilita el lector y avisa que el conteo ya se cerró", async () => {
    responder();
    postear({ [LEER]: [falla("CONTEO_CERRADO", 409)] });
    abrir();
    await leer("A-1");
    expect(await screen.findByText(/El conteo ya se cerró\. El lector quedó deshabilitado/)).toBeInTheDocument();
    expect(screen.getByLabelText("Código del bulto o guía")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Usar cámara" })).toBeDisabled();
  });

  it("la cámara registra lo que lee", async () => {
    responder();
    postear({ [LEER]: [ok({ resultado: "LEIDO", guia_lucg: "LUCG-000555", codigo_mostrado: null, leidos: 4 })] });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Usar cámara" }));
    await waitFor(() => expect(lectorCamara).toBeDefined());
    act(() => lectorCamara!({ texto: "CAM-1", ms: 0 }));
    await waitFor(() => expect(llamadas(LEER)[0]?.body.codigo).toBe("CAM-1"));
    expect(await within(lista()).findByText("LUCG-000555")).toBeInTheDocument();
  });

  it("sin inventario.cerrar no se ofrece cerrar ni anular", async () => {
    responder();
    abrir();
    await screen.findByTestId("leidos");
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: "Cerrar conteo" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Anular" })).not.toBeInTheDocument();
  });

  it("con inventario.cerrar, «Cerrar conteo» pide confirmación y cierra con clave", async () => {
    permisos = ["inventario.contar", "inventario.cerrar"];
    responder();
    postear({ [CERRAR]: [ok(CERRADO)] });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Cerrar conteo" }));
    const dialogo = await screen.findByRole("alertdialog", { name: "Cerrar conteo" });
    expect(dialogo).toHaveTextContent("Al cerrar, el reporte queda congelado y no admite más lecturas.");
    expect(POST).not.toHaveBeenCalled();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cerrar conteo" }));
    await waitFor(() => expect(llamadas(CERRAR)).toHaveLength(1));
    expect(llamadas(CERRAR)[0].params.header["Idempotency-Key"]).toMatch(UUID);
    expect(llamadas(CERRAR)[0].params.path).toEqual({ conteo_id: "k1" });
  });

  it("«Anular» exige motivo y lo manda", async () => {
    permisos = ["inventario.cerrar"];
    responder();
    postear({ [ANULAR]: [ok(ficha({ estado: "ANULADO" }))] });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Anular" }));
    const dialogo = await screen.findByRole("alertdialog", { name: "Anular conteo" });
    const confirmar = within(dialogo).getByRole("button", { name: "Anular conteo" });
    expect(confirmar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText(/Motivo/), "Se abrió con la bodega equivocada");
    await userEvent.click(confirmar);
    await waitFor(() => expect(llamadas(ANULAR)).toHaveLength(1));
    expect(llamadas(ANULAR)[0].body).toEqual({ motivo: "Se abrió con la bodega equivocada" });
  });
});

describe("Conteo cerrado", () => {
  it("encabezado con fechas en Bogotá, quién, huella abreviada y pestañas con las cifras de la API", async () => {
    responder(ok(CERRADO));
    abrir();
    expect(await screen.findByText("2026-12-10 12:30 · Carlos Coordinador")).toBeInTheDocument();
    expect(screen.getByText("2026-12-10 10:00 · Ana Bodega")).toBeInTheDocument();
    expect(screen.getByText(HUELLA.slice(0, 12))).toBeInTheDocument();
    const pestanas = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(pestanas).toEqual([
      "Presentes (10)",
      "No encontrados (2)",
      "Fuera de inventario (1)",
      "No identificados (3)",
      "Se movieron (0)",
      "Fuera del filtro (4)",
    ]);
    expect(screen.queryByLabelText("Código del bulto o guía")).not.toBeInTheDocument();
  });

  it("Fuera de inventario muestra estado y custodia actuales y enlaza al envío; No identificados, código y veces", async () => {
    responder(ok(CERRADO));
    abrir();
    await userEvent.click(await screen.findByRole("tab", { name: "Fuera de inventario (1)" }));
    const tabla = await screen.findByRole("table", { name: "Fuera de inventario" });
    expect(within(tabla).getAllByRole("columnheader").map((th) => th.textContent)).toEqual([
      "Guía",
      "Bulto",
      "Cuenta",
      "Estado actual",
      "Custodia actual",
    ]);
    expect(within(tabla).getByText("En ruta de entrega")).toBeInTheDocument();
    expect(within(tabla).getByText("Repartidor")).toBeInTheDocument();
    expect(within(tabla).getByRole("link", { name: "G-FUERA_DE_INVENTARIO" })).toHaveAttribute("href", "/consola/envios/e-FUERA_DE_INVENTARIO");

    await userEvent.click(screen.getByRole("tab", { name: "No identificados (3)" }));
    const noId = await screen.findByRole("table", { name: "No identificados" });
    expect(within(noId).getByText("XYZ-999")).toBeInTheDocument();
    expect(within(noId).getByText("2")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Se movieron (0)" }));
    expect(await screen.findByText("Ningún bulto se movió durante el conteo.")).toBeInTheDocument();
  });

  it("sin envios.bloquear, No encontrados no ofrece retener", async () => {
    responder(ok(CERRADO));
    abrir();
    await userEvent.click(await screen.findByRole("tab", { name: "No encontrados (2)" }));
    await screen.findByRole("table", { name: "No encontrados" });
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: /Retener como no ubicado/ })).not.toBeInTheDocument();
  });

  it("«Retener como no ubicado» abre el diálogo en modo no ubicado con el bulto y el conteo", async () => {
    permisos = ["envios.bloquear"];
    responder(ok(CERRADO));
    postear({ "/api/v1/bodega/bloqueos": [ok({ envio_id: "e-NO_ENCONTRADO", retenidos: 1, total_bultos: 1, eventos: [] })] });
    abrir();
    await userEvent.click(await screen.findByRole("tab", { name: "No encontrados (2)" }));
    await userEvent.click((await screen.findAllByRole("button", { name: "Retener como no ubicado C-NO_ENCONTRADO" }))[0]);
    const dialogo = await screen.findByRole("dialog", { name: "Retener bulto no ubicado" });
    await userEvent.click(within(dialogo).getByRole("button", { name: "Retener" }));
    await waitFor(() => expect(llamadas("/api/v1/bodega/bloqueos")).toHaveLength(1));
    expect(llamadas("/api/v1/bodega/bloqueos")[0].body).toMatchObject({
      bulto_id: "b-NO_ENCONTRADO",
      conteo_id: "k1",
      motivo: "NO_UBICADO",
    });
    await userEvent.click(await within(await screen.findByRole("dialog", { name: "Retenido" })).findByRole("button", { name: "Listo" }));
    expect(await screen.findByText("Bulto C-NO_ENCONTRADO retenido como no ubicado en conteo.")).toBeInTheDocument();
  });

  it("No encontrados ofrece retener solo lo que la API dice retenible hoy (ME-02)", async () => {
    permisos = ["envios.bloquear"];
    const contenido = CERRADO.contenido as unknown as { renglones: object[] };
    const noEncontrado = (id: string) => renglon("NO_ENCONTRADO", { bulto_id: id, codigo_mostrado: `C-${id}` });
    responder(
      ok({
        ...CERRADO,
        contenido: { ...contenido, renglones: [noEncontrado("b1"), noEncontrado("b2"), noEncontrado("b3"), noEncontrado("b4")] },
        no_encontrados_actuales: [
          { bulto_id: "b1", estado: "RECIBIDO_BODEGA", movimiento_posterior: false, retenible: true },
          { bulto_id: "b2", estado: "BLOQUEADO_BODEGA", movimiento_posterior: false, retenible: false },
          { bulto_id: "b3", estado: "DISPONIBLE_ASIGNACION", movimiento_posterior: true, retenible: false },
          { bulto_id: "b4", estado: "ASIGNADO", movimiento_posterior: false, retenible: false },
        ],
      }),
    );
    abrir();
    await userEvent.click(await screen.findByRole("tab", { name: "No encontrados (2)" }));
    const tabla = await screen.findByRole("table", { name: "No encontrados" });
    expect(await within(tabla).findByRole("button", { name: "Retener como no ubicado C-b1" })).toBeInTheDocument();
    expect(within(tabla).getAllByRole("button")).toHaveLength(1);
    expect(within(tabla).getByText("Retenido")).toBeInTheDocument();
    expect(within(tabla).getByText("Tuvo movimientos después del conteo")).toBeInTheDocument();
    expect(within(tabla).getByText("Asignado al repartidor")).toBeInTheDocument();
  });

  it("«Descargar PDF» pide la URL firmada y la abre en otra pestaña", async () => {
    const abrirVentana = vi.spyOn(window, "open").mockReturnValue(null);
    responder(ok(CERRADO));
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Descargar PDF" }));
    await waitFor(() => expect(abrirVentana).toHaveBeenCalledWith("https://firmada/conteo.pdf", "_blank", "noopener,noreferrer"));
    expect(GET.mock.calls.find((c) => c[0] === PDF)?.[1].params.path).toEqual({ conteo_id: "k1" });
    abrirVentana.mockRestore();
  });
});

describe("Conteo anulado o con error", () => {
  it("anulado: aviso con la fecha y el motivo, sin lector ni reporte", async () => {
    responder(ok(ficha({ estado: "ANULADO", anulado_en: "2026-12-10T16:00:00Z", motivo_anulacion: "Bodega equivocada" })));
    abrir();
    expect(await screen.findByText(/Conteo anulado el 2026-12-10 11:00/)).toBeInTheDocument();
    expect(screen.getByText("Motivo: Bodega equivocada")).toBeInTheDocument();
    expect(screen.queryByLabelText("Código del bulto o guía")).not.toBeInTheDocument();
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
  });

  it("INTEGRIDAD_CONTEO: aviso de error sin datos del reporte", async () => {
    responder(falla("INTEGRIDAD_CONTEO", 500));
    abrir();
    expect(await screen.findByText("El reporte del conteo no coincide con su huella. Avisa a soporte.")).toBeInTheDocument();
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
  });
});
