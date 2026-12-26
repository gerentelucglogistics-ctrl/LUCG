import { onlineManager, QueryClientProvider } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import fuente from "./CierreRuta.tsx?raw";
import { CierreRuta } from "./CierreRuta";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
  },
  supabase: {},
}));

vi.mock("../lib/escaner", () => ({
  iniciarEscaneo: vi.fn(async () => () => undefined),
}));

const senal = vi.fn();
vi.mock("../lib/senal", () => ({ senalLectura: (...a: unknown[]) => senal(...a) }));

const ok = (data: unknown) => ({ data, response: new Response() });
const problema = (status: number, title: string, extra?: object) => ({
  error: { title, extra },
  response: new Response(null, { status }),
});
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const CIERRE = "/api/v1/hojas-ruta/{hoja_id}/cierre";
const RETORNOS = "/api/v1/hojas-ruta/{hoja_id}/retornos";
const FALTANTES = "/api/v1/hojas-ruta/{hoja_id}/faltantes";
const PERMISOS = ["hojas_ruta.ver", "hojas_ruta.cierre", "hojas_ruta.faltante"];

const bulto = (id: string, estado: string) => ({
  bulto_id: id,
  envio_id: `e-${id}`,
  guia: `LUCG-${id}`,
  codigo_mostrado: `LUCG-${id}-1`,
  posicion: "1 de 1",
  estado,
  causa: null,
});

function hoja(extra: object = {}) {
  return {
    id: "h1",
    numero: 7,
    fecha: "2026-12-12",
    estado: "EN_CURSO",
    repartidor_id: "r1",
    repartidor_nombre: "Ana Ruiz",
    vehiculo_id: "v1",
    vehiculo_placa: "ABC12D",
    capacidad: 30,
    salida_en: "2026-12-12T12:00:00Z",
    salida_km: 1000,
    creado_en: "2026-12-12T11:00:00Z",
    asignados: [],
    recibidos: [],
    avisos: [],
    ...extra,
  } as Parameters<typeof CierreRuta>[0]["hoja"];
}

function cierre(extra: object = {}) {
  return {
    hoja: { id: "h1", numero: 7, fecha: "2026-12-12", estado: "EN_CURSO" },
    entregados: [bulto("b1", "ENTREGADO")],
    sin_resolver: [bulto("b2", "EN_RUTA")],
    retornados: [],
    faltantes: [],
    siniestrados: [],
    asignados_sin_recoger: [],
    recaudo: null,
    recaudo_total: null,
    telefono: { ultima_sincronizacion_en: "2026-12-12T21:40:00Z", pendientes_reportados: 0, aviso: null },
    puede_cerrar: false,
    ...extra,
  };
}

/** Respuestas del resumen en orden (la última se repite); un `Error` es un fallo de carga. */
function responder(...resumenes: (object | Error)[]) {
  const cola = [...resumenes];
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === CIERRE) {
      const r = cola.length > 1 ? cola.shift() : cola[0];
      return r instanceof Error ? problema(500, "ERROR") : ok(r);
    }
    return ok({});
  });
}

/** Respuestas de POST por ruta, en orden; un `Error` se lanza como fallo de red y un objeto `error` es un problema. */
function postear(porRuta: Record<string, unknown[]>) {
  const colas = Object.fromEntries(Object.entries(porRuta).map(([k, v]) => [k, [...v]]));
  POST.mockImplementation(async (ruta: string) => {
    const r = colas[ruta]?.shift();
    if (r instanceof Promise) return r;
    if (r instanceof Error) throw r;
    if (r && typeof r === "object" && "error" in r) return r;
    return ok(r ?? {});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);

const retorno = (resultado: string, extra: object = {}) => ({
  resultado,
  bulto_id: "b2",
  codigo_mostrado: "LUCG-b2-1",
  estado_bulto: "DEVUELTO_BODEGA",
  decision_automatica: false,
  motivo_sin_decision: null,
  aviso_telefono: null,
  ...extra,
});

function abrir(ficha = hoja(), permisos = PERMISOS) {
  return renderConConsulta(<CierreRuta hoja={ficha} permisos={permisos} />);
}

async function leer(codigo: string) {
  const campo = await screen.findByLabelText("Bulto que vuelve");
  await userEvent.type(campo, `${codigo}{Enter}`);
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  act(() => onlineManager.setOnline(true));
});
afterEach(() => {
  act(() => onlineManager.setOnline(true));
});

describe("CierreRuta: retorno por escaneo (D-09)", () => {
  it("muestra los conteos que da la API y la lista de sin resolver", async () => {
    responder(cierre());
    abrir();
    expect(await screen.findByRole("heading", { name: "Sin resolver (1)" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cierre de ruta" })).toBeInTheDocument();
    expect(screen.getByText("Entregados").nextSibling).toHaveTextContent("1");
    expect(screen.getByText("Sin resolver").nextSibling).toHaveTextContent("1");
    expect(screen.getAllByText("LUCG-b2-1 · 1 de 1").length).toBeGreaterThan(0);
  });

  it("los siniestrados tienen su cifra y su lista, para que la suma cuadre con lo recibido", async () => {
    responder(cierre({ siniestrados: [bulto("b3", "SINIESTRADO")] }));
    abrir();
    expect(await screen.findByRole("heading", { name: "Siniestrados (1)" })).toBeInTheDocument();
    expect(screen.getByText("Siniestrados").nextSibling).toHaveTextContent("1");
    expect(screen.getAllByText("LUCG-b3-1 · 1 de 1").length).toBeGreaterThan(0);
  });

  it("sin siniestrados no agrega la cifra ni la lista", async () => {
    responder(cierre());
    abrir();
    expect(await screen.findByRole("heading", { name: "Sin resolver (1)" })).toBeInTheDocument();
    expect(screen.queryByText(/Siniestrados/)).not.toBeInTheDocument();
  });

  it("RETORNADO con decisión automática: disponible para la próxima hoja, con la clave de la lectura", async () => {
    responder(cierre());
    postear({ [RETORNOS]: [retorno("RETORNADO", { decision_automatica: true, estado_bulto: "DISPONIBLE_ASIGNACION" })] });
    abrir();
    await leer("LUCG-b2-1");
    expect(await screen.findByText("Retornado · disponible para la próxima hoja")).toBeInTheDocument();
    const [r] = llamadas(RETORNOS);
    expect(r.params.path.hoja_id).toBe("h1");
    expect(r.body.codigo).toBe("LUCG-b2-1");
    expect(r.body.hora_dispositivo).toBeTruthy();
    expect(r.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(screen.getByText("Retornado · disponible para la próxima hoja").closest("[class*='border-l-4']")).toHaveClass(
      "border-l-estado-ok",
    );
  });

  it("RETORNADO sin decisión: intentos agotados o bulto dañado esperan al coordinador", async () => {
    responder(cierre());
    postear({
      [RETORNOS]: [
        retorno("RETORNADO", { motivo_sin_decision: "AGOTADO" }),
        retorno("RETORNADO", { motivo_sin_decision: "DANO" }),
      ],
    });
    abrir();
    await leer("A1");
    const agotado = await screen.findByText("Retornado · intentos agotados: espera al coordinador");
    expect(agotado.closest("[class*='border-l-4']")).toHaveClass("border-l-estado-alerta");
    await leer("A2");
    expect(await screen.findByText("Retornado · bulto dañado: espera al coordinador")).toBeInTheDocument();
  });

  it.each([
    ["YA_RETORNADO", "Ya retornado: el bulto ya volvió a bodega en esta hoja.", "border-l-estado-info"],
    ["DE_OTRA_HOJA", "De otra hoja: el bulto no pertenece a esta hoja de ruta.", "border-l-estado-alerta"],
    ["ENTREGADO", "Entregado: el bulto figura entregado y no se retorna.", "border-l-estado-error"],
    ["NO_RETORNABLE", "No se puede retornar: el bulto no admite retorno en su estado actual.", "border-l-estado-error"],
    ["AMBIGUO", "Ambiguo: el código corresponde a varios bultos. Lea el rótulo de la caja.", "border-l-estado-alerta"],
  ])("%s muestra su texto y su borde", async (resultado, texto, borde) => {
    responder(cierre());
    postear({ [RETORNOS]: [retorno(resultado)] });
    abrir();
    await leer("X1");
    const titulo = await screen.findByText(texto);
    expect(titulo.closest("[class*='border-l-4']")).toHaveClass(borde);
  });

  it("dos lecturas seguidas: la respuesta tardía de la primera no pisa la segunda", async () => {
    responder(cierre());
    let soltar: (v: unknown) => void = () => undefined;
    const tardia = new Promise((r) => {
      soltar = r;
    });
    postear({ [RETORNOS]: [tardia, retorno("YA_RETORNADO")] });
    senal.mockClear();
    abrir();
    await leer("PRIMERO");
    await leer("SEGUNDO");
    expect(await screen.findByText("Ya retornado: el bulto ya volvió a bodega en esta hoja.")).toBeInTheDocument();
    expect(senal.mock.calls).toEqual([[false]]); // la segunda lectura, que está en pantalla
    await act(async () => soltar(ok(retorno("RETORNADO", { decision_automatica: true }))));
    expect(screen.queryByText("Retornado · disponible para la próxima hoja")).not.toBeInTheDocument();
    expect(senal.mock.calls).toEqual([[false]]); // IN-07: la respuesta tardía no suena ni vibra
    expect(screen.getByText("Ya retornado: el bulto ya volvió a bodega en esta hoja.")).toBeInTheDocument();
    const [a, b] = llamadas(RETORNOS);
    expect(a.params.header["Idempotency-Key"]).not.toBe(b.params.header["Idempotency-Key"]);
  });

  it("reintentar tras un error de red repite el retorno con la misma clave", async () => {
    responder(cierre());
    postear({ [RETORNOS]: [new TypeError("red"), retorno("RETORNADO", { decision_automatica: true })] });
    abrir();
    await leer("LUCG-b2-1");
    await userEvent.click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Retornado · disponible para la próxima hoja")).toBeInTheDocument();
    const [a, b] = llamadas(RETORNOS);
    expect(b.params.header["Idempotency-Key"]).toBe(a.params.header["Idempotency-Key"]);
    expect(b.body.hora_dispositivo).toBe(a.body.hora_dispositivo);
  });

  it("sin conexión deshabilita el campo y «Leer» con el aviso", async () => {
    responder(cierre());
    abrir();
    const campo = await screen.findByLabelText("Bulto que vuelve");
    act(() => onlineManager.setOnline(false));
    await waitFor(() => expect(campo).toBeDisabled());
    expect(screen.getByRole("button", { name: "Leer" })).toBeDisabled();
    expect(screen.getByText(/Escanear el retorno necesita conexión/)).toBeInTheDocument();
  });

  it("estados: error con «Reintentar» al cargar el cierre", async () => {
    responder(new Error("x"), cierre());
    abrir();
    expect(await screen.findByText(/No pudimos cargar el cierre de la hoja/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("heading", { name: "Sin resolver (1)" })).toBeInTheDocument();
  });

  it("sin bultos sin resolver muestra el vacío con instrucción", async () => {
    responder(cierre({ sin_resolver: [], puede_cerrar: true }));
    abrir();
    expect(await screen.findByText("No hay bultos sin resolver")).toBeInTheDocument();
  });

  it("no calcula intentos, estados ni conteos de negocio en el navegador (regla 5)", () => {
    expect(fuente).not.toMatch(/intentos_usados|intentos_maximo|estado *===? *"(EN_RUTA|ENTREGADO)"/);
    expect(fuente).not.toMatch(/#[0-9a-fA-F]{3,6}\b/);
  });
});

describe("CierreRuta: aviso del teléfono (D-11)", () => {
  it("con ITEMS_SIN_SUBIR avisa cuántos reportó y a qué hora, con la instrucción", async () => {
    responder(
      cierre({
        telefono: { ultima_sincronizacion_en: "2026-12-12T21:40:00Z", pendientes_reportados: 3, aviso: "ITEMS_SIN_SUBIR" },
      }),
    );
    abrir();
    expect(await screen.findByText("El teléfono reportó 3 registros sin subir a las 16:40.")).toBeInTheDocument();
    expect(screen.getAllByText(/Pide al repartidor que abra la app con señal/).length).toBeGreaterThan(0);
  });

  it("sin aviso y con bultos sin resolver muestra la última sincronización", async () => {
    responder(cierre());
    abrir();
    expect(await screen.findByText("Sin sincronizar desde 16:40.")).toBeInTheDocument();
  });
});

describe("CierreRuta: faltante (D-11)", () => {
  it("«Marcar faltante» exige observación y luego confirma; el bulto pasa a «Faltantes»", async () => {
    responder(cierre(), cierre({ sin_resolver: [], faltantes: [bulto("b2", "FALTANTE")] }));
    postear({ [FALTANTES]: [{ bulto_id: "b2", estado_bulto: "FALTANTE", responsable_id: "u1" }] });
    abrir();
    const [boton] = await screen.findAllByRole("button", { name: /Marcar faltante/ });
    await userEvent.click(boton!);
    const dialogo = await screen.findByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Confirmar faltante" }));
    expect(within(dialogo).getByText(/Es obligatoria/)).toBeInTheDocument();
    expect(llamadas(FALTANTES)).toHaveLength(0);
    await userEvent.type(within(dialogo).getByLabelText("Observación"), "No apareció en el vehículo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Confirmar faltante" }));
    expect(await screen.findByText("El bulto LUCG-b2-1 quedó como faltante.")).toBeInTheDocument();
    const [f] = llamadas(FALTANTES);
    expect(f.body).toEqual({ bulto_id: "b2", observacion: "No apareció en el vehículo" });
    expect(f.params.header["Idempotency-Key"]).toMatch(UUID);
    await userEvent.click(screen.getByRole("button", { name: "Listo" }));
    expect(await screen.findByRole("heading", { name: "Faltantes (1)" })).toBeInTheDocument();
  });

  it("sin permiso hojas_ruta.faltante no aparece «Marcar faltante»", async () => {
    responder(cierre());
    abrir(hoja(), ["hojas_ruta.ver", "hojas_ruta.cierre"]);
    await screen.findByRole("heading", { name: "Sin resolver (1)" });
    expect(screen.queryByRole("button", { name: /Marcar faltante/ })).not.toBeInTheDocument();
  });

  it("traduce NO_ES_DE_ESTA_HOJA al confirmar el faltante", async () => {
    responder(cierre());
    postear({ [FALTANTES]: [problema(409, "NO_ES_DE_ESTA_HOJA")] });
    abrir();
    const [boton] = await screen.findAllByRole("button", { name: /Marcar faltante/ });
    await userEvent.click(boton!);
    const dialogo = await screen.findByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Observación"), "No apareció");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Confirmar faltante" }));
    expect(await within(dialogo).findByText("El bulto no está en esta hoja de ruta.")).toBeInTheDocument();
  });
});

const LEGALIZAR = "/api/v1/hojas-ruta/{hoja_id}/legalizaciones";
const REGRESO = "/api/v1/hojas-ruta/{hoja_id}/regreso";
const CAJA = [...PERMISOS, "recaudo.ver", "hojas_ruta.legalizar"];
const RECAUDO = {
  recaudo: [
    { envio_id: "e1", guia: "LUCG-001", valor: "10000" },
    { envio_id: "e2", guia: "LUCG-002", valor: "20000" },
    { envio_id: "e3", guia: "LUCG-003", valor: "30000" },
  ],
  recaudo_total: "60000",
};
const valorDe = (etiqueta: string) => screen.getByText(etiqueta).nextSibling;

describe("CierreRuta: legalización del recaudo (D-13, D-14)", () => {
  it("lista lo cobrado marcado por defecto; desmarcar cambia lo que se legaliza y lo que queda en poder", async () => {
    responder(cierre(RECAUDO));
    postear({
      [LEGALIZAR]: [
        {
          resultados: [
            { envio_id: "e1", resultado: "LEGALIZADO" },
            { envio_id: "e2", resultado: "YA_LEGALIZADO" },
          ],
          total_legalizado: "10000",
          en_poder_restante: "30000",
        },
      ],
    });
    abrir(hoja(), CAJA);
    expect(await screen.findByRole("heading", { name: "Recaudo a legalizar" })).toBeInTheDocument();
    expect(valorDe("Total cobrado en la hoja")).toHaveTextContent("$ 60.000");
    expect(valorDe("Total a legalizar")).toHaveTextContent("$ 60.000");
    const casillas = screen.getAllByRole("checkbox", { name: "Recibido LUCG-003" });
    expect(casillas[0]).toBeChecked();
    await userEvent.click(casillas[0]!);
    expect(valorDe("Total a legalizar")).toHaveTextContent("$ 30.000");
    expect(valorDe("Queda en poder del repartidor")).toHaveTextContent("$ 30.000");
    await userEvent.click(screen.getByRole("button", { name: "Legalizar" }));
    await waitFor(() => expect(llamadas(LEGALIZAR)).toHaveLength(1));
    const [l] = llamadas(LEGALIZAR);
    expect(l.body).toEqual({ envios: ["e1", "e2"] });
    expect(l.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(await screen.findByText(/Legalizado: \$ 10\.000/)).toBeInTheDocument();
    expect(screen.getByText("LUCG-002: ya estaba legalizado.")).toBeInTheDocument();
  });

  it("legalizar otra vez los mismos envíos tras una respuesta lleva otra clave", async () => {
    responder(cierre(RECAUDO));
    const respuesta = {
      resultados: [{ envio_id: "e3", resultado: "NO_ES_DE_ESTA_HOJA" }],
      total_legalizado: "0",
      en_poder_restante: "60000",
    };
    postear({ [LEGALIZAR]: [respuesta, respuesta] });
    abrir(hoja(), CAJA);
    await userEvent.click(await screen.findByRole("button", { name: "Legalizar" }));
    await screen.findByText("LUCG-003: no se cobró en esta hoja.");
    await userEvent.click(screen.getByRole("button", { name: "Legalizar" }));
    await waitFor(() => expect(llamadas(LEGALIZAR)).toHaveLength(2));
    const [primera, segunda] = llamadas(LEGALIZAR);
    expect(segunda.body).toEqual(primera.body);
    expect(segunda.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("NO_ES_DE_ESTA_HOJA se muestra por envío", async () => {
    responder(cierre(RECAUDO));
    postear({
      [LEGALIZAR]: [
        {
          resultados: [{ envio_id: "e3", resultado: "NO_ES_DE_ESTA_HOJA" }],
          total_legalizado: "0",
          en_poder_restante: "60000",
        },
      ],
    });
    abrir(hoja(), CAJA);
    await userEvent.click(await screen.findByRole("button", { name: "Legalizar" }));
    expect(await screen.findByText("LUCG-003: no se cobró en esta hoja.")).toBeInTheDocument();
  });

  it("sin recaudo.ver o sin hojas_ruta.legalizar la tabla no aparece", async () => {
    responder(cierre(RECAUDO));
    const { unmount } = abrir(hoja(), [...PERMISOS, "recaudo.ver"]);
    await screen.findByRole("heading", { name: "Sin resolver (1)" });
    expect(screen.queryByRole("heading", { name: "Recaudo a legalizar" })).not.toBeInTheDocument();
    unmount();
    abrir(hoja(), [...PERMISOS, "hojas_ruta.legalizar"]);
    await screen.findByRole("heading", { name: "Sin resolver (1)" });
    expect(screen.queryByRole("heading", { name: "Recaudo a legalizar" })).not.toBeInTheDocument();
  });

  it("con la hoja CERRADA y recaudo pendiente se sigue legalizando (D-14)", async () => {
    responder(
      cierre({
        sin_resolver: [],
        recaudo: [{ envio_id: "e1", guia: "LUCG-001", valor: "10000" }],
        recaudo_total: "10000",
      }),
    );
    postear({
      [LEGALIZAR]: [
        { resultados: [{ envio_id: "e1", resultado: "LEGALIZADO" }], total_legalizado: "10000", en_poder_restante: "0" },
      ],
    });
    abrir(hoja({ estado: "CERRADA" }), CAJA);
    expect(await screen.findByRole("heading", { name: "Recaudo a legalizar" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Legalizar" }));
    await waitFor(() => expect(llamadas(LEGALIZAR)).toHaveLength(1));
    expect(llamadas(LEGALIZAR)[0].body).toEqual({ envios: ["e1"] });
  });

  it("al legalizar todo la confirmación sigue aunque la API ya no mande recaudo", async () => {
    // El resumen que llega al refrescar tras legalizar ya no trae nada por legalizar.
    responder(cierre(RECAUDO), cierre({ recaudo: [], recaudo_total: "0" }));
    postear({
      [LEGALIZAR]: [
        {
          resultados: ["e1", "e2", "e3"].map((envio_id) => ({ envio_id, resultado: "LEGALIZADO" })),
          total_legalizado: "60000",
          en_poder_restante: "0",
        },
      ],
    });
    abrir(hoja(), CAJA);
    await userEvent.click(await screen.findByRole("button", { name: "Legalizar" }));
    expect(
      await screen.findByText("Legalizado: $ 60.000. Queda en poder del repartidor por esta hoja: $ 0."),
    ).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("table", { name: "Recaudo a legalizar" })).not.toBeInTheDocument());
    expect(screen.getByText("Legalizado: $ 60.000. Queda en poder del repartidor por esta hoja: $ 0.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Legalizar" })).not.toBeInTheDocument();
  });

  it("con la hoja CERRADA sin recaudo pendiente la tabla no aparece (D-14)", async () => {
    responder(cierre({ sin_resolver: [], recaudo: [], recaudo_total: "0" }));
    abrir(hoja({ estado: "CERRADA" }), CAJA);
    await screen.findByText("Hoja cerrada");
    expect(screen.queryByRole("heading", { name: "Recaudo a legalizar" })).not.toBeInTheDocument();
  });
});

describe("CierreRuta: regreso del vehículo (D-12, R34)", () => {
  it("con bultos sin resolver «Registrar regreso» queda deshabilitado y dice cuántos faltan", async () => {
    responder(cierre({ sin_resolver: [bulto("b2", "EN_RUTA"), bulto("b3", "CON_NOVEDAD")], puede_cerrar: false }));
    abrir();
    expect(await screen.findByText("Faltan 2 bultos por resolver.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Registrar regreso" })).toBeDisabled();
  });

  it("con todo resuelto se habilita aunque quede recaudo pendiente y registra el regreso con km", async () => {
    const cerrada = {
      ...hoja({ estado: "CERRADA" }),
      regreso_recibido_por_nombre: "Luis Mora",
      regreso_en: "2026-12-12T23:00:00Z",
      regreso_km: 1250,
    };
    responder(cierre({ ...RECAUDO, sin_resolver: [], puede_cerrar: true }));
    postear({ [REGRESO]: [cerrada] });
    abrir(hoja(), CAJA);
    const boton = await screen.findByRole("button", { name: "Registrar regreso" });
    expect(boton).toBeEnabled();
    await userEvent.click(boton);
    const dialogo = await screen.findByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Kilometraje (opcional)"), "1250");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar regreso" }));
    expect(await screen.findByText("Regreso registrado. La hoja quedó cerrada.")).toBeInTheDocument();
    const [r] = llamadas(REGRESO);
    expect(r.body.km).toBe(1250);
    expect(r.body.hora_dispositivo).toBeTruthy();
    expect(r.params.header["Idempotency-Key"]).toMatch(UUID);
  });

  it("la confirmación del regreso sigue cuando la hoja ya llega CERRADA", async () => {
    const cerrada = {
      ...hoja({ estado: "CERRADA" }),
      regreso_recibido_por_nombre: "Luis Mora",
      regreso_en: "2026-12-12T23:00:00Z",
      regreso_km: 1250,
    };
    responder(cierre({ sin_resolver: [], puede_cerrar: true }));
    postear({ [REGRESO]: [cerrada] });
    const { cliente, rerender } = abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar regreso" }));
    const dialogo = await screen.findByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar regreso" }));
    expect(await screen.findByText("Regreso registrado. La hoja quedó cerrada.")).toBeInTheDocument();
    // La pantalla de la hoja refresca su detalle y pasa la hoja CERRADA.
    rerender(
      <QueryClientProvider client={cliente}>
        <MemoryRouter initialEntries={["/"]}>
          <CierreRuta hoja={cerrada} permisos={PERMISOS} />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(screen.getByText("Hoja cerrada")).toBeInTheDocument();
    const hecho = screen.getByRole("dialog", { name: "Regreso registrado" });
    expect(within(hecho).getByText("Regreso registrado. La hoja quedó cerrada.")).toBeInTheDocument();
    await userEvent.click(within(hecho).getByRole("button", { name: "Listo" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("KM_REGRESO_INVALIDO se muestra junto al kilometraje", async () => {
    responder(cierre({ sin_resolver: [], puede_cerrar: true }));
    postear({ [REGRESO]: [problema(422, "KM_REGRESO_INVALIDO")] });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar regreso" }));
    const dialogo = await screen.findByRole("dialog");
    const km = within(dialogo).getByLabelText("Kilometraje (opcional)");
    await userEvent.type(km, "900");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar regreso" }));
    await waitFor(() => expect(km).toHaveAttribute("aria-invalid", "true"));
    expect(
      within(dialogo).getByText("El kilometraje del regreso no puede ser menor que el de la salida."),
    ).toBeInTheDocument();
  });

  it("con la hoja CERRADA muestra quién recibió, la hora y el km, sin acciones de cierre", async () => {
    responder(cierre({ sin_resolver: [], faltantes: [bulto("b4", "FALTANTE")] }));
    abrir(
      hoja({
        estado: "CERRADA",
        regreso_recibido_por_nombre: "Luis Mora",
        regreso_en: "2026-12-12T23:00:00Z",
        regreso_km: 1250,
      }),
    );
    expect(await screen.findByText("Hoja cerrada")).toBeInTheDocument();
    expect(screen.getByText("Recibió Luis Mora · 2026-12-12 18:00 · 1250 km")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar regreso" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Marcar faltante/ })).not.toBeInTheDocument();
    // El faltante aún puede volver a bodega.
    expect(screen.getByLabelText("Bulto que vuelve")).toBeInTheDocument();
  });

  it("con la hoja CERRADA el resultado del último faltante que vuelve sigue a la vista", async () => {
    // Al refrescar tras el retorno, la API ya no lista faltantes.
    responder(
      cierre({ sin_resolver: [], faltantes: [bulto("b4", "FALTANTE")] }),
      cierre({ sin_resolver: [], faltantes: [], retornados: [bulto("b4", "DEVUELTO_BODEGA")] }),
    );
    postear({ [RETORNOS]: [retorno("RETORNADO", { bulto_id: "b4", codigo_mostrado: "LUCG-b4-1", motivo_sin_decision: "AGOTADO" })] });
    abrir(hoja({ estado: "CERRADA", regreso_en: "2026-12-12T23:00:00Z" }));
    await leer("LUCG-b4-1");
    expect(await screen.findByText("Retornado · intentos agotados: espera al coordinador")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("table", { name: "Bultos faltantes" })).not.toBeInTheDocument());
    expect(screen.getByText("Retornado · intentos agotados: espera al coordinador")).toBeInTheDocument();
    expect(screen.getByLabelText("Bulto que vuelve")).toBeInTheDocument();
  });

  it("los asignados sin recoger se anuncian: se desasignan al registrar el regreso", async () => {
    responder(cierre({ asignados_sin_recoger: [bulto("b5", "ASIGNADO")] }));
    abrir();
    expect(await screen.findByRole("heading", { name: "Se desasignan al registrar el regreso (1)" })).toBeInTheDocument();
    expect(screen.getAllByText("LUCG-b5-1 · 1 de 1").length).toBeGreaterThan(0);
  });
});
