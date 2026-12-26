import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Pqr from "./Pqr";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
}));

const ID = "aaaaaaaa-1111-4111-8111-111111111111";
const ID_ENVIO = "bbbbbbbb-2222-4222-8222-222222222222";
const ID_CUENTA = "cccccccc-3333-4333-8333-333333333333";
const ID_PERSONA = "dddddddd-4444-4444-8444-444444444444";
const UUID = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}/i;

let contador = 0;
const movimiento = (tipo: string, extra: Record<string, unknown> = {}) => ({
  id: `eeeeeeee-5555-4555-8555-${String(++contador).padStart(12, "0")}`,
  tipo,
  texto: null,
  motivo: null,
  fecha: null,
  canal: null,
  vence_en: null,
  a_tiempo: null,
  antes: null,
  despues: null,
  tiene_adjunto: false,
  actor_nombre: "Coordinadora Prueba",
  registrado_en: "2026-12-20T15:00:00Z",
  ...extra,
});

const ficha = (extra: Record<string, unknown> = {}) => ({
  id: ID,
  numero: 12,
  estado: "ABIERTA",
  version: 1,
  clase: "PETICION",
  motivo_reclamo: null,
  descripcion: "Pide saber del envío",
  valor_declarado: null,
  nombre: "Persona Prueba",
  relacion: "DESTINATARIO",
  telefono: "3000000000",
  correo: null,
  canal: "WHATSAPP",
  recibida_en: "2026-12-20",
  inicio_plazo: "2026-12-20",
  creado_en: "2026-12-21T15:00:00Z",
  registrado_por_nombre: "Coordinadora Prueba",
  responsable: { id: ID_PERSONA, nombre: "Luis Prueba" },
  cuenta_id: ID_CUENTA,
  cuenta_nombre: "Tienda Uno",
  responde_aliado: false,
  envio: null,
  plazo: { vence_en: "2027-01-14", nivel: "ok", habiles: 10, resultado: null },
  acciones_permitidas: ["NOTA", "RESPONSABLE", "CORREGIR", "RESPONDER"],
  movimientos: [movimiento("REGISTRO")],
  ...extra,
});

const envioDePqr = {
  id: ID_ENVIO,
  guia_lucg: "LUCG-000123",
  estado_operativo: "ENTREGADO",
  estado_nombre: "Entregado",
  grupo_panel: "entregados",
  fecha_limite: "2026-12-18T22:00:00Z",
  nivel: null,
  calculado_en: "2026-12-26T12:00:00Z",
  bultos_siniestrables: [],
};

const envioFicha = (extra: Record<string, unknown> = {}) => ({
  ...envioDePqr,
  entregado_en: null,
  entregado_a_tiempo: null,
  ...extra,
});

let pqr: ReturnType<typeof ficha>;
let envio: unknown;
/** Lo que responde la ficha en vez de `pqr`. */
let fallo: { status: number; title: string } | null;

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  pqr = ficha();
  envio = envioFicha();
  fallo = null;
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/pqr/{pqr_id}") {
      return fallo
        ? { error: { title: fallo.title }, response: new Response(null, { status: fallo.status }) }
        : { data: pqr };
    }
    if (ruta === "/api/v1/envios/{envio_id}") return { data: envio };
    if (ruta === "/api/v1/cuentas") return { data: [{ id: ID_CUENTA, nombre: "Tienda Uno", tipo: "DIRECTO" }] };
    if (ruta === "/api/v1/pqr/responsables") return { data: [{ id: ID_PERSONA, nombre: "Luis Prueba" }] };
    if (ruta === "/api/v1/pqr/{pqr_id}/movimientos/{movimiento_id}/adjunto") {
      return { data: { url: "https://archivos.prueba/firmada", segundos: 60 } };
    }
    return { data: {} };
  });
});

afterEach(() => vi.restoreAllMocks());

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{JSON.stringify({ ruta: `${l.pathname}${l.search}`, estado: l.state })}</output>;
}

const montar = (state?: unknown) =>
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/pqr/:id" element={<Pqr />} />
        {/* Como el registro: llega al detalle con `state`. */}
        <Route path="/" element={<Navigate replace to={`/consola/pqr/${ID}?cuenta=c9`} state={state} />} />
      </Routes>
    </>,
    { ruta: state ? "/" : `/consola/pqr/${ID}?cuenta=c9` },
  );

const titulo = () => screen.findByRole("heading", { level: 1, name: "PQR N.º 12" });
const seccion = (nombre: string) => screen.getByRole("region", { name: nombre });
const dato = (etiqueta: string) => screen.getByText(etiqueta, { selector: "dt" }).nextElementSibling!;
const pedidos = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta);
const nota = () => screen.getByRole("textbox", { name: "Nota" });
const agregar = () => userEvent.click(screen.getByRole("button", { name: "Agregar nota" }));

describe("Detalle de la PQR: secciones y solicitud", () => {
  it("muestra las secciones en orden, sin «Envío» si no lo hay, y no pide el envío", async () => {
    montar();
    await titulo();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Solicitud",
      "Investigación",
      "Respuestas",
      "Historial",
    ]);
    expect(dato("Qué pide")).toHaveTextContent("Pide saber del envío");
    expect(dato("Quién la presenta")).toHaveTextContent("Persona Prueba · Destinatario");
    expect(dato("Contacto")).toHaveTextContent("3000000000");
    expect(dato("Canal")).toHaveTextContent("WhatsApp");
    expect(dato("Recibida")).toHaveTextContent("20 dic 2026");
    expect(dato("Registrada")).toHaveTextContent("21 dic 2026, 10:00");
    expect(dato("Registrada por")).toHaveTextContent("Coordinadora Prueba");
    expect(dato("Responsable")).toHaveTextContent("Luis Prueba");
    expect(dato("Cuenta")).toHaveTextContent("Tienda Uno");
    expect(screen.getByText("Abierta")).toBeInTheDocument();
    expect(screen.getByText("Límite: 14 ene 2027")).toBeInTheDocument();
    expect(screen.queryByText("Valor declarado")).not.toBeInTheDocument();
    expect(screen.queryByText("Responde el aliado")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a PQR" })).toHaveAttribute("href", "/consola/pqr?cuenta=c9");
    expect(document.title).toBe("PQR N.º 12");
    expect(pedidos("/api/v1/envios/{envio_id}")).toHaveLength(0);
  });

  it.each([
    ["120000.00", "$ 120.000"],
    ["120000.50", "$ 120.000,50"],
    [null, "No lo declaró"],
  ])("pérdida o daño con valor %s", async (valor, texto) => {
    pqr = ficha({ clase: "RECLAMO", motivo_reclamo: "PERDIDA", valor_declarado: valor });
    montar();
    await titulo();
    expect(dato("Valor declarado").textContent).toBe(texto);
    expect(dato("Qué pasó")).toHaveTextContent("Pérdida");
  });

  it("sin cuenta lo dice y de un aliado avisa quién responde", async () => {
    pqr = ficha({ cuenta_id: null, cuenta_nombre: null, responde_aliado: true });
    montar();
    await titulo();
    expect(dato("Cuenta")).toHaveTextContent("Sin cuenta");
    expect(screen.getByText("Responde el aliado")).toBeInTheDocument();
  });
});

describe("Detalle de la PQR: envío", () => {
  beforeEach(() => {
    pqr = ficha({ envio: envioDePqr });
  });

  it.each([
    [{ entregado_en: "2026-12-18T20:00:00Z", entregado_a_tiempo: true }, "Entregado a tiempo"],
    [{ entregado_en: "2026-12-19T03:00:00Z", entregado_a_tiempo: false }, "Entregado tarde · 5 h después del límite"],
    [{}, "—"],
    [{ fecha_limite: null }, "Sin plazo"],
  ])("plazo de entrega %j", async (extra, texto) => {
    envio = envioFicha(extra);
    montar();
    await titulo();
    const s = within(seccion("Envío"));
    await waitFor(() => expect(dato("Plazo de entrega").textContent).toBe(texto));
    expect(s.getByRole("link", { name: "LUCG-000123" })).toHaveAttribute("href", `/consola/envios/${ID_ENVIO}?cuenta=c9`);
    expect(s.getByText("Entregado", { selector: "span" })).toBeInTheDocument();
    expect(s.getByText("Tienda Uno")).toBeInTheDocument();
  });
});

describe("Detalle de la PQR: respuestas e historial", () => {
  const respuestas = () => [
    movimiento("RESPUESTA", {
      texto: "Se entregó el 18",
      fecha: "2026-12-22",
      canal: "CORREO",
      vence_en: "2027-01-14",
      a_tiempo: true,
      tiene_adjunto: true,
    }),
    movimiento("RESPUESTA", {
      texto: "Segunda respuesta",
      fecha: "2027-02-10",
      canal: "TELEFONO",
      vence_en: "2027-02-01",
      a_tiempo: false,
    }),
  ];

  it("cada respuesta dice si fue a tiempo con el plazo que regía", async () => {
    pqr = ficha({ movimientos: respuestas() });
    montar();
    await titulo();
    const [una, otra] = within(seccion("Respuestas")).getAllByRole("listitem");
    expect(una).toHaveTextContent("Se entregó el 18");
    expect(una).toHaveTextContent("22 dic 2026 · Correo · Coordinadora Prueba");
    expect(una).toHaveTextContent("A tiempo · Límite: 14 ene 2027");
    expect(otra).toHaveTextContent("Fuera del plazo · Límite: 1 feb 2027");
    expect(within(otra!).queryByRole("button", { name: "Ver adjunto" })).not.toBeInTheDocument();
  });

  it("«Ver adjunto» pide la URL y la abre en otra pestaña", async () => {
    const ventana = { opener: {}, location: { href: "" }, close: vi.fn() };
    const abrir = vi.spyOn(window, "open").mockReturnValue(ventana as unknown as Window);
    pqr = ficha({ movimientos: respuestas() });
    montar();
    await titulo();
    expect(pedidos("/api/v1/pqr/{pqr_id}/movimientos/{movimiento_id}/adjunto")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Ver adjunto" }));
    await waitFor(() => expect(ventana.location.href).toBe("https://archivos.prueba/firmada"));
    expect(abrir).toHaveBeenCalledWith("", "_blank");
    expect(ventana.opener).toBeNull();
  });

  it("si la URL falla lo dice y cierra la pestaña", async () => {
    const ventana = { opener: {}, location: { href: "" }, close: vi.fn() };
    vi.spyOn(window, "open").mockReturnValue(ventana as unknown as Window);
    pqr = ficha({ movimientos: respuestas() });
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/pqr/{pqr_id}"
        ? { data: pqr }
        : { error: { title: "X" }, response: new Response(null, { status: 500 }) },
    );
    montar();
    await titulo();
    await userEvent.click(screen.getByRole("button", { name: "Ver adjunto" }));
    expect(await screen.findByText("No pudimos abrir el adjunto. Inténtalo de nuevo.")).toBeInTheDocument();
    expect(ventana.close).toHaveBeenCalled();
  });

  it("el historial dice los cambios por nombre, sin ningún UUID en la pantalla", async () => {
    pqr = ficha({
      envio: envioDePqr,
      movimientos: [
        movimiento("REGISTRO"),
        movimiento("NOTA", { texto: "Se llamó a la bodega" }),
        movimiento("RESPONSABLE", { antes: { responsable_nombre: "Ana" }, despues: { responsable_nombre: "Luis" } }),
        movimiento("CORRECCION", {
          motivo: "La fecha estaba mal",
          antes: {
            clase: "PETICION",
            cuenta_nombre: "Tienda Uno",
            guia_lucg: "LUCG-000001",
            recibida_en: "2026-12-10",
            inicio_plazo: "2026-12-10",
          },
          despues: {
            clase: "QUEJA",
            cuenta_nombre: null,
            guia_lucg: "LUCG-000123",
            recibida_en: "2026-12-11",
            inicio_plazo: "2026-12-11",
          },
        }),
        movimiento("SINIESTRO", { despues: { bultos: ["BUL-1", "BUL-2"] } }),
        movimiento("REAPERTURA", { texto: "No está conforme", fecha: "2026-12-23", vence_en: "2027-01-19" }),
      ],
    });
    montar();
    await titulo();
    const h = seccion("Historial");
    expect(h).toHaveTextContent("Responsable: Ana → Luis");
    expect(h).toHaveTextContent("Clase: Petición → Queja");
    expect(h).toHaveTextContent("Cuenta: Tienda Uno → Sin cuenta");
    expect(h).toHaveTextContent("Envío: LUCG-000001 → LUCG-000123");
    expect(h).toHaveTextContent("Recibida: 10 dic 2026 → 11 dic 2026");
    expect(h).not.toHaveTextContent("Fecha en que recurrió: 10 dic");
    expect(h).toHaveTextContent("Fecha en que recurrió: 23 dic 2026");
    expect(h).toHaveTextContent("Motivo: La fecha estaba mal");
    expect(h).toHaveTextContent("Bultos: BUL-1, BUL-2");
    expect(h).toHaveTextContent("No está conforme");
    expect(h).not.toHaveTextContent("Se llamó a la bodega");
    expect(seccion("Investigación")).toHaveTextContent("Se llamó a la bodega");
    expect(document.body.textContent!.replace(screen.getByTestId("ubicacion").textContent!, "")).not.toMatch(UUID);
  });
});

describe("Detalle de la PQR: agregar una nota", () => {
  it("vacía, falta; con texto la manda, limpia el campo y otra igual lleva clave nueva", async () => {
    POST.mockImplementation(async () => ({ data: pqr }));
    montar();
    await titulo();
    expect(screen.getByText("Una nota no se edita ni se borra.")).toBeInTheDocument();
    await agregar();
    expect(screen.getByText("Escribe la nota.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    await userEvent.type(nota(), "  Se llamó  ");
    await agregar();
    await waitFor(() => expect(nota()).toHaveValue(""));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/pqr/{pqr_id}/notas");
    expect(POST.mock.calls[0]![1].body).toEqual({ texto: "Se llamó" });
    await userEvent.type(nota(), "Se llamó");
    await agregar();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    const [a, b] = POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(a).not.toBe(b);
  });

  it("si falla conserva lo escrito y repite con la misma clave", async () => {
    POST.mockRejectedValue(new TypeError("red"));
    montar();
    await titulo();
    fireEvent.change(nota(), { target: { value: "Se llamó" } });
    await agregar();
    expect(
      await screen.findByText("No pudimos registrar la nota. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(nota()).toHaveValue("Se llamó");
    await agregar();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    const [a, b] = POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(a).toBe(b);
  });

  it("si otra persona la cierra, lo escrito queda a la vista para copiarlo (4.3, M-2)", async () => {
    POST.mockImplementation(async () => {
      pqr = ficha({ estado: "CERRADA", acciones_permitidas: ["REABRIR"] });
      return { error: { title: "PQR_CERRADA" }, response: new Response(null, { status: 409 }) };
    });
    montar();
    await titulo();
    fireEvent.change(nota(), { target: { value: "Se llamó dos veces" } });
    await agregar();
    expect(await screen.findByText("La PQR ya no admite notas. Copia el texto si lo necesitas.")).toBeInTheDocument();
    expect(screen.getByText("La PQR ya está cerrada. Revisa cómo quedó.")).toBeInTheDocument();
    expect(nota()).toHaveValue("Se llamó dos veces");
    expect(nota()).toHaveAttribute("readonly");
    expect(screen.queryByRole("button", { name: "Agregar nota" })).not.toBeInTheDocument();
  });

  it("en una CERRADA no hay formulario", async () => {
    pqr = ficha({
      estado: "CERRADA",
      acciones_permitidas: ["REABRIR"],
      plazo: { vence_en: "2027-01-14", nivel: null, habiles: null, resultado: "A_TIEMPO" },
    });
    montar();
    await titulo();
    expect(screen.getByText("Respondida a tiempo")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Nota" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Agregar nota" })).not.toBeInTheDocument();
  });
});

describe("Detalle de la PQR: estados y aviso del registro", () => {
  it("404 dice que no la encontramos y deja volver", async () => {
    fallo = { status: 404, title: "PQR_NO_ENCONTRADA" };
    montar();
    expect(await screen.findByText("No encontramos esa PQR.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a PQR" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("403 es «Sin permiso»", async () => {
    fallo = { status: 403, title: "PROHIBIDO" };
    montar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("cargando y luego error con reintento", async () => {
    fallo = { status: 500, title: "X" };
    montar();
    expect(screen.getByText("Cargando…")).toBeInTheDocument();
    expect(
      await screen.findByText("No pudimos cargar la PQR. Revisa la conexión y toca «Reintentar»."),
    ).toBeInTheDocument();
    fallo = null;
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await titulo()).toBeInTheDocument();
  });

  it("el aviso del registro llega por state y se quita de la historia", async () => {
    montar({ pqrRegistrada: { numero: 12, venceEn: "2027-01-14" } });
    await titulo();
    expect(screen.getByText("PQR N.º 12 registrada. Se responde hasta el 14 ene 2027.")).toBeInTheDocument();
    expect(JSON.parse(screen.getByTestId("ubicacion").textContent!)).toEqual({
      ruta: `/consola/pqr/${ID}?cuenta=c9`,
      estado: null,
    });
  });
});

describe("Detalle de la PQR: cambiar responsable y corregir datos", () => {
  const abrir = (nombre: string) => userEvent.click(screen.getByRole("button", { name: nombre }));
  const dialogo = () => within(screen.getByRole("dialog"));
  const h1 = () => screen.getByRole("heading", { level: 1 });

  it("los botones salen solo si la API permite la acción", async () => {
    pqr = ficha({ acciones_permitidas: [] });
    montar();
    await titulo();
    for (const nombre of ["Cambiar responsable", "Corregir datos", "Agregar nota"]) {
      expect(screen.queryByRole("button", { name: nombre })).not.toBeInTheDocument();
    }
  });

  it("al cerrar, el foco vuelve al botón", async () => {
    montar();
    await titulo();
    for (const nombre of ["Corregir datos", "Cambiar responsable"]) {
      await abrir(nombre);
      await userEvent.click(dialogo().getByRole("button", { name: "Volver" }));
      await waitFor(() => expect(screen.getByRole("button", { name: nombre })).toHaveFocus());
    }
  });

  it("al guardar avisa; si el botón ya no existe, el foco pasa al h1", async () => {
    POST.mockImplementation(async () => {
      pqr = ficha({ version: 2, acciones_permitidas: ["REABRIR"] });
      return { data: pqr };
    });
    montar();
    await titulo();
    await abrir("Corregir datos");
    fireEvent.change(dialogo().getByRole("textbox", { name: "Motivo" }), { target: { value: "Estaba mal escrita" } });
    await userEvent.click(dialogo().getByRole("button", { name: "Guardar corrección" }));
    expect(await screen.findByText("Datos corregidos. Se responde hasta el 14 ene 2027.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(h1()).toHaveFocus());
  });

  it("409 PQR_CAMBIADA: recarga el detalle, conserva lo escrito y el siguiente intento lleva la versión nueva", async () => {
    POST.mockImplementationOnce(async () => {
      pqr = ficha({ version: 2, recibida_en: "2026-12-19", inicio_plazo: "2026-12-19" });
      return { error: { title: "PQR_CAMBIADA" }, response: new Response(null, { status: 409 }) };
    });
    POST.mockImplementation(async () => ({ data: pqr }));
    montar();
    await titulo();
    await abrir("Corregir datos");
    const motivo = () => dialogo().getByRole("textbox", { name: "Motivo" });
    fireEvent.change(motivo(), { target: { value: "Estaba mal escrita" } });
    await userEvent.click(dialogo().getByRole("button", { name: "Guardar corrección" }));
    expect(
      await dialogo().findByText("Otra persona cambió esta PQR. Revisa cómo quedó antes de seguir."),
    ).toBeInTheDocument();
    expect(motivo()).toHaveValue("Estaba mal escrita");
    // Lo que no se tocó sigue a la ficha recargada: no se pisa el cambio de la otra persona.
    await waitFor(() => expect(dialogo().getByLabelText("Fecha en que se recibió")).toHaveValue("2026-12-19"));
    await userEvent.click(dialogo().getByRole("button", { name: "Guardar corrección" }));
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(POST.mock.calls[1]![1].body).toMatchObject({ version: 2, fecha: "2026-12-19" });
  });
});

describe("Detalle de la PQR: responder y reabrir", () => {
  const dialogo = () => within(screen.getByRole("dialog"));
  const cerrada = () =>
    ficha({
      estado: "CERRADA",
      version: 2,
      acciones_permitidas: ["REABRIR"],
      plazo: { vence_en: "2027-01-14", nivel: null, habiles: null, resultado: "A_TIEMPO" },
      movimientos: [movimiento("RESPUESTA", { texto: "Se entregó", fecha: "2026-12-22", canal: "CORREO" })],
    });

  it("tras responder avisa el cierre y aparece «Reabrir PQR»", async () => {
    POST.mockImplementation(async () => {
      pqr = cerrada();
      return { data: pqr };
    });
    montar();
    await titulo();
    expect(screen.queryByRole("button", { name: "Reabrir PQR" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Registrar respuesta" }));
    fireEvent.change(dialogo().getByRole("textbox", { name: "Respuesta" }), { target: { value: "Se entregó" } });
    fireEvent.change(dialogo().getByLabelText("Fecha de la respuesta"), { target: { value: "2026-12-22" } });
    await userEvent.click(dialogo().getByRole("combobox", { name: "Canal" }));
    await userEvent.click(await screen.findByRole("option", { name: "Correo" }));
    await userEvent.click(dialogo().getByRole("button", { name: "Registrar y cerrar" }));
    expect(await screen.findByText("Respuesta registrada. La PQR quedó cerrada.")).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Reabrir PQR" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar respuesta" })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
  });

  it("reabrir avisa la fecha nueva", async () => {
    pqr = cerrada();
    POST.mockImplementation(async () => {
      pqr = ficha({ estado: "REABIERTA", version: 3, plazo: { ...ficha().plazo, vence_en: "2027-01-19" } });
      return { data: pqr };
    });
    montar();
    await titulo();
    await userEvent.click(screen.getByRole("button", { name: "Reabrir PQR" }));
    fireEvent.change(dialogo().getByLabelText("Fecha en que recurrió"), { target: { value: "2026-12-23" } });
    fireEvent.change(dialogo().getByRole("textbox", { name: "Qué pide" }), { target: { value: "No está conforme" } });
    await userEvent.click(dialogo().getByRole("button", { name: "Reabrir PQR" }));
    expect(await screen.findByText("PQR reabierta. Se responde hasta el 19 ene 2027.")).toBeInTheDocument();
  });
});

describe("Detalle de la PQR: declarar siniestro", () => {
  const dialogo = () => within(screen.getByRole("dialog"));
  const reclamo = (bultos: { id: string; codigo: string }[], acciones: string[]) =>
    ficha({
      clase: "RECLAMO",
      motivo_reclamo: "PERDIDA",
      envio: { ...envioDePqr, estado_nombre: "En ruta", bultos_siniestrables: bultos },
      acciones_permitidas: acciones,
    });
  const conPermisos = (permisos: string[]) => {
    const previa = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/yo" ? { data: { permisos } } : previa(ruta)));
  };

  it("desde «Investigación» declara y avisa que la PQR sigue sin cerrar", async () => {
    pqr = reclamo([{ id: "b1", codigo: "BUL-1" }], ["NOTA", "SINIESTRO"]);
    POST.mockImplementation(async () => {
      pqr = { ...reclamo([], ["NOTA"]), version: 2 };
      return { data: pqr };
    });
    montar();
    await titulo();
    await userEvent.click(within(seccion("Investigación")).getByRole("button", { name: "Declarar siniestro" }));
    await userEvent.click(dialogo().getByRole("checkbox", { name: "BUL-1" }));
    fireEvent.change(dialogo().getByLabelText("Valor cobrado por la cuenta (BUL-1)"), { target: { value: "5000" } });
    fireEvent.change(dialogo().getByRole("textbox", { name: "Motivo" }), {
      target: { value: "Se perdió en la ruta" },
    });
    await userEvent.click(dialogo().getByRole("button", { name: "Declarar siniestro" }));
    expect(
      await screen.findByText("Siniestro declarado. La PQR sigue sin cerrar hasta registrar la respuesta."),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("heading", { level: 1 })).toHaveFocus());
  });

  it("sin bultos que lo admitan, en vez del botón lo dice", async () => {
    pqr = reclamo([], ["NOTA"]);
    conPermisos(["envios.siniestro"]);
    montar();
    await titulo();
    expect(await screen.findByText("El envío está En ruta: ya no admite un siniestro.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Declarar siniestro" })).not.toBeInTheDocument();
  });

  it("sin el permiso no sale ni el botón ni el aviso", async () => {
    pqr = reclamo([], ["NOTA"]);
    conPermisos([]);
    montar();
    await titulo();
    await waitFor(() => expect(pedidos("/api/v1/yo")).toHaveLength(1));
    expect(screen.queryByText(/ya no admite un siniestro/)).not.toBeInTheDocument();
  });
});
