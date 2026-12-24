import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { senalLectura } from "../lib/senal";
import { renderConConsulta } from "../lib/prueba";
import LoteDevolucion from "./LoteDevolucion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("../lib/senal", () => ({ senalLectura: vi.fn() }));

let lectorCamara: ((r: { texto: string; ms: number }) => void) | undefined;
const apagarCamara = vi.fn();
vi.mock("../lib/escaner", () => ({
  iniciarEscaneo: vi.fn(async (_v: HTMLVideoElement, alLeer: (r: { texto: string; ms: number }) => void) => {
    lectorCamara = alLeer;
    return apagarCamara;
  }),
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, extra },
  response: new Response(null, { status }),
});
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const DETALLE = "/api/v1/devoluciones/lotes/{lote_id}";
const LEER = "/api/v1/devoluciones/lotes/{lote_id}/lecturas";

function ficha(extra: Record<string, unknown> = {}) {
  return {
    id: "l1",
    numero: 12,
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    estado: "ABIERTO",
    referencia_aliado: null,
    abierto_en: "2026-12-20T15:00:00Z",
    anulado_en: null,
    motivo_anulacion: null,
    envios: 2,
    avance: { en_lote: 3, por_escanear: 4, envios_incompletos: 1 },
    puede_cerrar: true,
    razones: [],
    cambiaron: [],
    envios_para_otro_lote: 0,
    acta: null,
    pdf_listo: false,
    acciones_permitidas: ["ESCANEAR", "CERRAR", "ANULAR", "EDITAR_REFERENCIA"],
    ...extra,
  };
}

const lectura = (resultado: string, extra: Record<string, unknown> = {}) => ({
  resultado,
  guia: "LUCG-000200",
  codigo_mostrado: "LUCG-000200-1",
  cuenta: "Otra Tienda",
  estado_nombre: "En ruta",
  en_lote: 4,
  por_escanear: 3,
  envios_incompletos: 0,
  ...extra,
});

let detalle: ReturnType<typeof ficha>;
let paginas: Record<string, (posicion: number) => unknown>;

const vacia = (posicion = 0) => ({ total: 0, posicion, limite: 50, items: [] });

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  vi.mocked(senalLectura).mockClear();
  apagarCamara.mockClear();
  lectorCamara = undefined;
  detalle = ficha();
  paginas = {};
  GET.mockImplementation(async (ruta: string, opciones?: { params: { query: { posicion: number } } }) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos: ["devoluciones.ver", "devoluciones.armar"] });
    if (ruta === DETALLE) return ok(detalle);
    const posicion = opciones?.params.query.posicion ?? 0;
    return ok(paginas[ruta]?.(posicion) ?? vacia(posicion));
  });
});

afterEach(() => act(() => onlineManager.setOnline(true)));

/** Respuestas de POST por ruta, en orden; un `Error` se lanza y una función decide. */
function postear(porRuta: Record<string, unknown[]>) {
  const colas = Object.fromEntries(Object.entries(porRuta).map(([k, v]) => [k, [...v]]));
  POST.mockImplementation(async (ruta: string) => {
    const r = colas[ruta]?.shift();
    if (r instanceof Error) throw r;
    if (typeof r === "function") return (r as () => unknown)();
    return r ?? ok({});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/bodega/devoluciones/lotes/:id" element={<LoteDevolucion />} />
    </Routes>,
    { ruta: "/consola/bodega/devoluciones/lotes/l1" },
  );
}

const campo = () => screen.findByLabelText("Código del bulto");

async function leer(codigo: string) {
  await userEvent.type(await campo(), `${codigo}{Enter}`);
}

const resultado = () => screen.getByTestId("resultado-lectura");

describe("lote abierto: avance y lectura", () => {
  it("muestra las tres cifras de la API y deja el foco en el campo", async () => {
    abrir();
    await waitFor(async () => expect(await campo()).toHaveFocus());
    expect(screen.getByTestId("cifra-en-lote")).toHaveTextContent("3");
    expect(screen.getByTestId("cifra-por-escanear")).toHaveTextContent("4");
    expect(screen.getByTestId("cifra-incompletos")).toHaveTextContent("1");
    expect(resultado()).toHaveAttribute("aria-live", "polite");
  });

  it.each([
    ["AGREGADO", "border-l-estado-ok", "Bulto agregado al lote", true],
    ["YA_EN_LOTE", "border-l-estado-info", "El bulto ya está en este lote.", false],
    ["OTRA_CUENTA", "border-l-estado-error", "Es de otra cuenta (Otra Tienda): no va en este lote.", false],
    [
      "NO_POR_DEVOLVER",
      "border-l-estado-error",
      "El envío no está por devolver. El coordinador debe marcarlo primero.",
      false,
    ],
    [
      "NO_DEVOLVIBLE",
      "border-l-estado-error",
      "El bulto no se puede devolver en su estado actual: En ruta.",
      false,
    ],
    ["AMBIGUO", "border-l-estado-alerta", "El código corresponde a varios bultos: lee el rótulo de la caja.", false],
    ["LEER_CODIGO_BULTO", "border-l-estado-alerta", "El envío tiene varios bultos: lee el código de cada bulto.", false],
    ["NO_ENCONTRADO", "border-l-estado-error", "No encontramos ningún bulto con ese código.", false],
  ])("%s muestra su borde, su texto y su señal", async (codigo, borde, texto, acierto) => {
    postear({ [LEER]: [ok(lectura(codigo))] });
    abrir();
    await leer("ABC-1");
    const linea = await within(resultado()).findByText(texto);
    expect(linea.parentElement).toHaveClass(borde);
    expect(vi.mocked(senalLectura).mock.calls).toEqual([[acierto]]);
    const [envio] = llamadas(LEER);
    expect(envio.body.codigo).toBe("ABC-1");
    expect(envio.body.hora_dispositivo).toBeTruthy();
    expect(envio.params.header["Idempotency-Key"]).toMatch(UUID);
  });

  it("con dos respuestas en desorden queda en pantalla la última leída", async () => {
    let soltar: (v: unknown) => void = () => undefined;
    const lenta = new Promise((r) => (soltar = r));
    postear({ [LEER]: [() => lenta, ok(lectura("YA_EN_LOTE", { codigo_mostrado: "DOS" }))] });
    abrir();
    await leer("UNO");
    await leer("DOS");
    expect(await within(resultado()).findByText("El bulto ya está en este lote.")).toBeInTheDocument();
    await act(async () => soltar(ok(lectura("AGREGADO", { codigo_mostrado: "UNO" }))));
    await waitFor(() => expect(senalLectura).toHaveBeenCalledTimes(2));
    expect(within(resultado()).getByText("El bulto ya está en este lote.")).toBeInTheDocument();
    expect(within(resultado()).queryByText("Bulto agregado al lote")).not.toBeInTheDocument();
  });

  it("una lectura sin red se conserva y se reintenta con la misma clave y hora", async () => {
    postear({ [LEER]: [new TypeError("sin red"), ok(lectura("AGREGADO"))] });
    abrir();
    await leer("ABC-1");
    expect(await screen.findByText(/No pudimos registrar la lectura/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar ABC-1" }));
    expect(await within(resultado()).findByText("Bulto agregado al lote")).toBeInTheDocument();
    const [primera, segunda] = llamadas(LEER);
    expect(segunda.body).toEqual(primera.body);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(screen.queryByRole("button", { name: "Reintentar ABC-1" })).not.toBeInTheDocument();
  });

  it("LOTE_LLENO dice el tope que manda la API", async () => {
    postear({ [LEER]: [falla("LOTE_LLENO", 409, { tope: 200 })] });
    abrir();
    await leer("ABC-1");
    expect(await screen.findByText(/El lote ya tiene 200 bultos, que es el máximo/)).toBeInTheDocument();
  });

  it("LOTE_NO_ABIERTO avisa, apaga la cámara y pasa a la vista cerrada", async () => {
    postear({
      [LEER]: [
        () => {
          detalle = ficha({ estado: "CERRADO", puede_cerrar: false, acciones_permitidas: [] });
          return falla("LOTE_NO_ABIERTO", 409);
        },
      ],
    });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Usar cámara" }));
    await waitFor(() => expect(lectorCamara).toBeDefined());
    act(() => lectorCamara!({ texto: "ABC-1", ms: 1 }));
    expect(await screen.findByText("El lote ya se cerró. La última lectura no se registró.")).toBeInTheDocument();
    await waitFor(() => expect(apagarCamara).toHaveBeenCalled());
    expect(screen.queryByLabelText("Código del bulto")).not.toBeInTheDocument();
  });

  it("con un diálogo abierto se ignoran las lecturas de la cámara", async () => {
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Usar cámara" }));
    await waitFor(() => expect(lectorCamara).toBeDefined());
    await userEvent.click(screen.getByRole("button", { name: "Agregar referencia" }));
    await screen.findByRole("dialog");
    act(() => lectorCamara!({ texto: "ABC-1", ms: 1 }));
    expect(llamadas(LEER)).toHaveLength(0);
  });

  it("sin conexión no se lee y lo dice", async () => {
    abrir();
    await campo();
    act(() => onlineManager.setOnline(false));
    expect(screen.getByText(/Armar el lote necesita conexión/)).toBeInTheDocument();
    expect(screen.getByLabelText("Código del bulto")).toBeDisabled();
  });
});
