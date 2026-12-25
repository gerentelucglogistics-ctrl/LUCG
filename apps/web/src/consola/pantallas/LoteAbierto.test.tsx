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
    salida: null,
    correo: null,
    recibos: [],
    diferencias: [],
    entregados_por_imile: [],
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
  postear({});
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

  it("el rechazo de una lectura anterior se queda hasta que se vuelve a leer su código (M-04)", async () => {
    let soltar: (v: unknown) => void = () => undefined;
    const lenta = new Promise((r) => (soltar = r));
    postear({
      [LEER]: [() => lenta, ok(lectura("AGREGADO")), ok(lectura("YA_EN_LOTE")), ok(lectura("AGREGADO")), ok(lectura("AGREGADO"))],
    });
    abrir();
    await leer("UNO");
    await leer("DOS");
    await within(resultado()).findByText("Bulto agregado al lote");
    await act(async () => soltar(ok(lectura("OTRA_CUENTA"))));
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent("UNO");
    expect(aviso).toHaveTextContent("Es de otra cuenta (Otra Tienda): no va en este lote.");
    // Lo que sí está en el lote no se lista.
    await leer("DOS");
    await leer("TRES");
    await waitFor(() => expect(senalLectura).toHaveBeenCalledTimes(4));
    expect(screen.getAllByRole("alert")).toHaveLength(1);
    await leer("UNO");
    await waitFor(() => expect(senalLectura).toHaveBeenCalledTimes(5));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("el resultado y la señal no esperan a que se refresquen las listas (M-04)", async () => {
    postear({ [LEER]: [ok(lectura("AGREGADO"))] });
    abrir();
    await campo();
    await screen.findByText("El lote está vacío");
    GET.mockImplementation(() => new Promise(() => undefined));
    await leer("ABC-1");
    expect(await within(resultado()).findByText("Bulto agregado al lote")).toBeInTheDocument();
    expect(senalLectura).toHaveBeenCalledWith(true);
  });

  it("LOTE_OCUPADO deja la lectura con «Reintentar» y la misma clave", async () => {
    postear({ [LEER]: [falla("LOTE_OCUPADO", 409), ok(lectura("AGREGADO"))] });
    abrir();
    await leer("ABC-1");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Otra persona está trabajando en este lote. Espera unos segundos y vuelve a intentarlo.",
    );
    await userEvent.click(screen.getByRole("button", { name: "Reintentar ABC-1" }));
    expect(await within(resultado()).findByText("Bulto agregado al lote")).toBeInTheDocument();
    const [primera, segunda] = llamadas(LEER);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
  });

  it("si otra persona anuló el lote, dice que se anuló y no que se cerró (L-03)", async () => {
    postear({
      [LEER]: [
        () => {
          detalle = ficha({
            estado: "ANULADO",
            anulado_en: "2026-12-21T15:00:00Z",
            motivo_anulacion: "Se armó por error",
            acciones_permitidas: [],
          });
          return falla("LOTE_NO_ABIERTO", 409);
        },
      ],
    });
    abrir();
    await leer("ABC-1");
    expect(await screen.findByText("El lote se anuló. La última lectura no se registró.")).toBeInTheDocument();
    expect(screen.queryByText(/El lote ya se cerró/)).not.toBeInTheDocument();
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

const FALTANTES = "/api/v1/devoluciones/lotes/{lote_id}/faltantes";
const BULTOS = "/api/v1/devoluciones/lotes/{lote_id}/bultos";
const RETIRO = "/api/v1/devoluciones/lotes/{lote_id}/bultos/{bulto_id}/retiro";
const CIERRE = "/api/v1/devoluciones/lotes/{lote_id}/cierre";
const ANULACION = "/api/v1/devoluciones/lotes/{lote_id}/anulacion";

const bulto = (n: number, extra: Record<string, unknown> = {}) => ({
  bulto_id: `b${n}`,
  envio_id: `e${n}`,
  guia: `LUCG-00030${n}`,
  referencia: null,
  codigo_mostrado: `CAJA-${n}`,
  estado_operativo: "RECIBIDO_BODEGA",
  estado_nombre: "En bodega",
  motivo: "Rechazado",
  leido_por_nombre: "Ana Bodega",
  leido_en: "2026-12-21T15:00:00Z",
  marcas: [],
  acciones: [],
  ...extra,
});

const faltante = {
  envio_id: "e9",
  guia: "LUCG-000900",
  referencia: "REF-9",
  motivo: "No estaba",
  en_lote: 1,
  bultos: 2,
  incompleto: true,
};

const pagina = (items: unknown[], total = items.length) => (posicion: number) => ({ total, posicion, limite: 50, items });

const seccion = (nombre: RegExp | string) => screen.findByRole("region", { name: nombre });
/** `Tabla` pinta la tabla y las tarjetas; el botón se busca en la fila. */
const botonQuitar = async (codigo: string) =>
  within(await screen.findByRole("row", { name: new RegExp(codigo) })).getByRole("button", { name: `Quitar ${codigo}` });
const botonCerrar = () => screen.findByRole("button", { name: "Cerrar lote y emitir acta" });

async function confirmarCierre() {
  await userEvent.click(await botonCerrar());
  const dialogo = await screen.findByRole("alertdialog");
  await userEvent.click(within(dialogo).getByRole("button", { name: "Cerrar lote" }));
}

const ACTA = {
  numero: 12,
  cerrada_en: "2026-12-21T15:00:00Z",
  cerrada_por_nombre: "Ana Bodega",
  envios: 2,
  bultos: 3,
  huella: "abc",
};

describe("lote abierto: faltantes y bultos", () => {
  it("cada lista lleva su total en el título y sus columnas", async () => {
    paginas[FALTANTES] = pagina([faltante], 70);
    paginas[BULTOS] = pagina([bulto(1)], 3);
    abrir();
    const faltan = await seccion("Falta por escanear (70)");
    const fila = within(faltan).getByRole("row", { name: /LUCG-000900/ });
    expect(fila).toHaveTextContent("REF-9");
    expect(fila).toHaveTextContent("1 de 2 bultos");
    expect(fila).toHaveTextContent("No estaba");
    const enLote = await seccion("En el lote (3)");
    expect(await within(enLote).findByRole("row", { name: /CAJA-1/ })).toHaveTextContent("Ana Bodega");
    expect(screen.queryByRole("region", { name: /Cambiaron/ })).not.toBeInTheDocument();
  });

  it("cada lista pagina por su cuenta", async () => {
    paginas[FALTANTES] = pagina([faltante], 70);
    paginas[BULTOS] = pagina([bulto(1)], 80);
    abrir();
    const faltan = await seccion("Falta por escanear (70)");
    await userEvent.click(await within(faltan).findByRole("button", { name: "Siguiente" }));
    await waitFor(() => expect(within(faltan).getByText("51–70 de 70")).toBeInTheDocument());
    const posiciones = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1].params.query.posicion);
    expect(posiciones(FALTANTES)).toContain(50);
    expect(posiciones(BULTOS)).not.toContain(50);
  });

  it("vacías, dicen qué pasa", async () => {
    abrir();
    expect(await screen.findByText("El lote está vacío")).toBeInTheDocument();
    expect(screen.getByText("Escanea el primer bulto.")).toBeInTheDocument();
    expect(await screen.findByText("No falta nada por escanear")).toBeInTheDocument();
  });

  it("quitar no pide confirmación, avisa y devuelve el foco a la lectura; repetirlo lleva otra clave", async () => {
    paginas[BULTOS] = pagina([bulto(1)]);
    abrir();
    const quitar = () => botonQuitar("CAJA-1");
    await userEvent.click(await quitar());
    expect(await screen.findByText("Bulto CAJA-1 quitado del lote.")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await waitFor(async () => expect(await campo()).toHaveFocus());
    await userEvent.click(await quitar());
    await waitFor(() => expect(llamadas(RETIRO)).toHaveLength(2));
    const [primera, segunda] = llamadas(RETIRO);
    expect(primera.params.path).toEqual({ lote_id: "l1", bulto_id: "b1" });
    expect(segunda.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("un retiro que falla lo dice y se repite con la misma clave", async () => {
    paginas[BULTOS] = pagina([bulto(1)]);
    postear({ [RETIRO]: [new TypeError("sin red"), ok({})] });
    abrir();
    await userEvent.click(await botonQuitar("CAJA-1"));
    expect(await screen.findByText(/No pudimos quitar el bulto/)).toBeInTheDocument();
    await userEvent.click(await botonQuitar("CAJA-1"));
    await screen.findByText("Bulto CAJA-1 quitado del lote.");
    const [primera, segunda] = llamadas(RETIRO);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
  });
});

describe("lote abierto: retiros y lecturas sin respuesta (L-02)", () => {
  it("si el bulto volvió a entrar, quitarlo de nuevo lleva otra clave", async () => {
    paginas[BULTOS] = pagina([bulto(1)]);
    postear({
      [RETIRO]: [
        () => {
          // El retiro pasó, la respuesta se perdió y otra persona lo volvió a escanear.
          paginas[BULTOS] = pagina([bulto(1, { leido_en: "2026-12-21T16:00:00Z" })]);
          throw new TypeError("sin red");
        },
        ok({}),
      ],
    });
    abrir();
    await userEvent.click(await botonQuitar("CAJA-1"));
    await screen.findByText(/No pudimos quitar el bulto/);
    await userEvent.click(await botonQuitar("CAJA-1"));
    await screen.findByText("Bulto CAJA-1 quitado del lote.");
    const [primera, segunda] = llamadas(RETIRO);
    expect(segunda.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("al quitar un bulto se descarta su lectura sin respuesta, y solo la suya", async () => {
    paginas[BULTOS] = pagina([bulto(1)]);
    postear({ [LEER]: [new TypeError("sin red"), new TypeError("sin red")] });
    abrir();
    await leer("CAJA-1");
    await leer("CAJA-2");
    await screen.findByRole("button", { name: "Reintentar CAJA-1" });
    await screen.findByRole("button", { name: "Reintentar CAJA-2" });
    await userEvent.click(await botonQuitar("CAJA-1"));
    await screen.findByText("Bulto CAJA-1 quitado del lote.");
    expect(screen.queryByRole("button", { name: "Reintentar CAJA-1" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar CAJA-2" })).toBeInTheDocument();
  });
});

describe("lote abierto: cerrar (D-08)", () => {
  it("escanear lo que faltaba quita el rechazo del cierre (L-03)", async () => {
    postear({ [CIERRE]: [falla("LOTE_CAMBIO", 409)], [LEER]: [ok(lectura("AGREGADO"))] });
    abrir();
    await confirmarCierre();
    expect(await screen.findByText(/El lote cambió y no se cerró/)).toBeInTheDocument();
    await leer("CAJA-9");
    await within(resultado()).findByText("Bulto agregado al lote");
    expect(screen.queryByText(/El lote cambió y no se cerró/)).not.toBeInTheDocument();
  });

  it.each([
    [{ codigo: "VACIO", cantidad: 0 }, "El lote está vacío: escanea al menos un bulto."],
    [{ codigo: "INCOMPLETOS", cantidad: 2 }, /^Hay 2 envíos incompletos\. Escanea los bultos que faltan/],
    [{ codigo: "CAMBIARON", cantidad: 1 }, "1 bulto cambió desde que se escaneó. Quítalo del lote."],
  ])("con la razón %o el botón queda deshabilitado y se dice por qué", async (razon, texto) => {
    detalle = ficha({ puede_cerrar: false, razones: [razon] });
    abrir();
    expect(await botonCerrar()).toBeDisabled();
    expect(screen.getByText(texto)).toBeInTheDocument();
  });

  it.each([
    [0, "3 bultos de 2 envíos pasan a devolución y se emite el acta. Después de cerrar no se agrega ni se quita nada."],
    [
      4,
      "3 bultos de 2 envíos pasan a devolución y se emite el acta. Después de cerrar no se agrega ni se quita nada. 4 envíos por devolver quedan para otro lote.",
    ],
  ])("la confirmación dice las cifras (%i para otro lote) y se puede volver a escanear", async (fuera, texto) => {
    detalle = ficha({ envios_para_otro_lote: fuera });
    abrir();
    await userEvent.click(await botonCerrar());
    const dialogo = await screen.findByRole("alertdialog", { name: "Cerrar lote y emitir acta" });
    expect(within(dialogo).getByText(texto)).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Seguir escaneando" }));
    await waitFor(async () => expect(await campo()).toHaveFocus());
    expect(llamadas(CIERRE)).toHaveLength(0);
  });

  it("al cerrar, la misma página pasa a la vista cerrada y avisa", async () => {
    postear({
      [CIERRE]: [
        () => {
          detalle = ficha({ estado: "CERRADO", puede_cerrar: false, acta: ACTA, acciones_permitidas: [] });
          return ok({ id: "l1", numero: 12 });
        },
      ],
    });
    abrir();
    await confirmarCierre();
    expect(await screen.findByText("Lote cerrado. Se emitió el acta de devolución N.º 12.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Acta de devolución N.º 12" })).toBeInTheDocument();
    expect(screen.queryByLabelText("Código del bulto")).not.toBeInTheDocument();
    expect(llamadas(CIERRE)[0].params.header["Idempotency-Key"]).toMatch(UUID);
  });

  it("LOTE_CAMBIO no cierra, lo dice, muestra lo que cambió y el reintento conserva la clave", async () => {
    const cambiado = bulto(2, { estado_nombre: "En ruta" });
    postear({
      [CIERRE]: [
        () => {
          detalle = ficha({ puede_cerrar: false, razones: [{ codigo: "CAMBIARON", cantidad: 1 }], cambiaron: [cambiado] });
          return falla("LOTE_CAMBIO", 409, { bultos: [{ ...cambiado, razon: "CAMBIO" }] });
        },
        ok({ id: "l1", numero: 12 }),
      ],
      [RETIRO]: [
        () => {
          detalle = ficha();
          return ok({});
        },
      ],
    });
    abrir();
    await confirmarCierre();
    expect(
      await screen.findByText("El lote cambió y no se cerró. Quita los bultos marcados y vuelve a cerrar."),
    ).toBeInTheDocument();
    const cambiaron = await seccion("Cambiaron desde que se escanearon (1)");
    const fila = within(cambiaron).getByRole("row", { name: /CAJA-2/ });
    expect(fila).toHaveTextContent("Ya no puede ir en el lote: En ruta");
    await userEvent.click(within(fila).getByRole("button", { name: "Quitar CAJA-2" }));
    await waitFor(async () => expect(await botonCerrar()).toBeEnabled());
    expect(screen.queryByText(/El lote cambió y no se cerró/)).not.toBeInTheDocument();
    await confirmarCierre();
    await screen.findByText("Lote cerrado. Se emitió el acta de devolución N.º 12.");
    const [primera, segunda] = llamadas(CIERRE);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
  });

  it("mientras cierra, el botón queda ocupado y no se lee", async () => {
    postear({ [CIERRE]: [() => new Promise(() => undefined)] });
    abrir();
    await confirmarCierre();
    await waitFor(async () => expect(await botonCerrar()).toBeDisabled());
    expect(screen.getByLabelText("Código del bulto")).toBeDisabled();
  });
});

describe("lote abierto: anular", () => {
  it("pide un motivo de 10 caracteres o más", async () => {
    postear({
      [ANULACION]: [
        () => {
          detalle = ficha({
            estado: "ANULADO",
            anulado_en: "2026-12-21T15:00:00Z",
            motivo_anulacion: "Se armó por error",
            acciones_permitidas: [],
          });
          return ok({});
        },
      ],
    });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Anular lote" }));
    const dialogo = await screen.findByRole("alertdialog");
    const confirmar = within(dialogo).getByRole("button", { name: "Anular lote" });
    expect(within(dialogo).getByLabelText("Motivo")).toHaveAttribute("maxlength", "500");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Muy corto");
    expect(confirmar).toBeDisabled();
    await userEvent.clear(within(dialogo).getByLabelText("Motivo"));
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Se armó por error");
    await userEvent.click(confirmar);
    expect(await screen.findByText(/^Anulado el .*: Se armó por error$/)).toBeInTheDocument();
    expect(llamadas(ANULACION)[0].body).toEqual({ motivo: "Se armó por error" });
    expect(llamadas(ANULACION)[0].params.header["Idempotency-Key"]).toMatch(UUID);
  });
});
