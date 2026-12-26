import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { claves } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { renderConConsulta } from "../lib/prueba";
import { textoAvisoBulto } from "../lib/textosConflictos";
import { textoErrorNovedades } from "../lib/textosNovedades";
import { textoLimiteEntrega } from "../lib/textosOperacion";
import { textoErrorRutas, textoRetornado } from "../lib/textosRutas";
import fuente from "./HojaRuta.tsx?raw";
import { HojaRuta } from "./HojaRuta";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
  },
  supabase: {},
}));

const senalLectura = vi.fn();
vi.mock("../lib/senal", () => ({ senalLectura: (ok: boolean) => senalLectura(ok) }));

vi.mock("../lib/escaner", () => ({
  iniciarEscaneo: vi.fn(async () => () => undefined),
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const problema = (status: number, title: string, extra?: object) => ({
  error: { title, extra },
  response: new Response(null, { status }),
});
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const LEER = "/api/v1/hojas-ruta/{hoja_id}/lecturas";
const ASIGNAR = "/api/v1/hojas-ruta/{hoja_id}/asignaciones";
const DESASIGNAR = "/api/v1/hojas-ruta/{hoja_id}/desasignaciones";
const MOVER = "/api/v1/hojas-ruta/{hoja_id}/movimientos";
const TODOS = ["hojas_ruta.ver", "hojas_ruta.asignar", "hojas_ruta.crear", "hojas_ruta.salida", "etiquetas.imprimir"];

const bulto = (id: string, estado: string, extra: object = {}) => ({
  bulto_id: id,
  envio_id: `e-${id}`,
  guia: `LUCG-${id}`,
  codigo_mostrado: `LUCG-${id}-1`,
  posicion: "1 de 1",
  cuenta: "Tienda Uno",
  municipio: "Apartadó",
  estado,
  ...extra,
});

function hoja(extra: object = {}) {
  return {
    id: "h1",
    numero: 7,
    fecha: "2026-12-12",
    estado: "ABIERTA",
    repartidor_id: "r1",
    repartidor_nombre: "Ana Ruiz",
    vehiculo_id: "v1",
    vehiculo_placa: "ABC12D",
    capacidad: 30,
    salida_en: null,
    creado_en: "2026-12-12T12:00:00Z",
    asignados: [bulto("b1", "ASIGNADO")],
    recibidos: [bulto("b2", "EN_PODER_REPARTIDOR")],
    avisos: [],
    ...extra,
  };
}

function leida(resultado: string, extra: object = {}) {
  return {
    resultado,
    bulto_id: "b9",
    envio_id: "e9",
    guia_lucg: "LUCG-000123",
    codigo_mostrado: "LUCG-000123-2",
    posicion: "2 de 3",
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    municipio_codigo: "05837",
    municipio: "Turbo",
    estado_bulto: "DISPONIBLE_ASIGNACION",
    avisos: [],
    en_esta_hoja: "2 de 3",
    ocupacion: "12 de 30",
    otra_hoja: null,
    movible: false,
    motivo_retenido: null,
    elegido_por_guia: false,
    candidatos: [],
    ...extra,
  };
}

const CIERRE_VACIO = {
  hoja: { id: "h1" },
  entregados: [],
  sin_resolver: [],
  retornados: [],
  faltantes: [],
  siniestrados: [],
  asignados_sin_recoger: [],
  recaudo: null,
  recaudo_total: null,
  telefono: null,
  puede_cerrar: true,
};

const ASIGNADO = {
  resultado: "ASIGNADO",
  evento_id: "ev1",
  bulto_id: "b9",
  envio_id: "e9",
  hoja_ruta_id: "h1",
  estado_bulto: "ASIGNADO",
  en_esta_hoja: 2,
  capacidad: 30,
};

function responder({ permisos = TODOS, ficha = hoja() }: { permisos?: string[]; ficha?: object | Error } = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/hojas-ruta/{hoja_id}") {
      if (ficha instanceof Error) return problema(500, "ERROR");
      return ok(ficha);
    }
    if (ruta === "/api/v1/bodega/motivos-bloqueo")
      return ok([{ codigo: "RETENIDO_POR_CUENTA", nombre: "Retenido por la cuenta", seleccionable: true }]);
    if (ruta === "/api/v1/vehiculos") return ok([]);
    if (ruta === "/api/v1/hojas-ruta/{hoja_id}/cierre") return ok(CIERRE_VACIO);
    return ok({});
  });
}

/** Respuestas de POST por ruta, en orden; un `Error` se lanza como fallo de red y un objeto `error` es un problema. */
function postear(porRuta: Record<string, unknown[]>) {
  const colas = Object.fromEntries(Object.entries(porRuta).map(([k, v]) => [k, [...v]]));
  POST.mockImplementation(async (ruta: string) => {
    const r = colas[ruta]?.shift();
    if (r instanceof Error) throw r;
    if (r && typeof r === "object" && "error" in r) return r;
    return ok(r ?? {});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);

function abrir() {
  return renderConConsulta(
    <Routes>
      <Route path="/consola/rutas/hojas/:id" element={<HojaRuta />} />
    </Routes>,
    { ruta: "/consola/rutas/hojas/h1" },
  );
}

async function lector() {
  abrir();
  return screen.findByLabelText("Código del bulto o guía");
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
  senalLectura.mockReset();
  act(() => onlineManager.setOnline(true));
});
afterEach(() => {
  act(() => onlineManager.setOnline(true));
});

describe("HojaRuta", () => {
  it("muestra la cabecera con repartidor, fecha, vehículo con capacidad, estado y salida", async () => {
    responder({ ficha: hoja({ avisos: [{ codigo: "ASIGNADOS_SIN_RECIBIR", cantidad: 1 }] }) });
    abrir();
    expect(await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" })).toBeInTheDocument();
    expect(screen.getByText("Ana Ruiz")).toBeInTheDocument();
    expect(screen.getByText("ABC12D · capacidad 30 bultos")).toBeInTheDocument();
    expect(screen.getByText("Abierta")).toBeInTheDocument();
    expect(screen.getByText("Sin salida registrada")).toBeInTheDocument();
    expect(screen.getByText("1 bulto asignado sin recibir")).toBeInTheDocument();
  });

  it("«Volver» lleva a la lista en la fecha de la hoja (IN-01)", async () => {
    responder();
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(screen.getByRole("link", { name: "Volver a las hojas de ruta" })).toHaveAttribute(
      "href",
      "/consola/rutas/hojas?fecha=2026-12-12",
    );
  });

  it("asigna sola una lectura ASIGNABLE con la clave de la lectura y muestra cifras y avisos de la API", async () => {
    responder();
    postear({
      [LEER]: [leida("ASIGNABLE", { avisos: ["ZONA_FUERA", "CAPACIDAD_SUPERADA"], ocupacion: "31 de 30" })],
      [ASIGNAR]: [ASIGNADO],
    });
    const campo = await lector();
    expect(campo).toHaveFocus();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    await waitFor(() => expect(llamadas(ASIGNAR)).toHaveLength(1));
    const [lectura] = llamadas(LEER);
    const [asignacion] = llamadas(ASIGNAR);
    expect(lectura.params.path.hoja_id).toBe("h1");
    expect(lectura.body.codigo).toBe("LUCG-000123-2");
    expect(asignacion.body).toEqual({ bulto_id: "b9", hora_dispositivo: lectura.body.hora_dispositivo });
    expect(asignacion.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(await screen.findByText("Bulto asignado a esta hoja.")).toBeInTheDocument();
    expect(screen.getByText("2 de 3 bultos del envío en esta hoja")).toBeInTheDocument();
    expect(screen.getByText("Bulto 2 de 3")).toBeInTheDocument();
    expect(screen.getByText("Turbo")).toBeInTheDocument();
    // Avisos con ícono y texto, que no bloquean.
    const zona = screen.getByText("Zona fuera de las del repartidor").closest("[role=status]")!;
    expect(zona.querySelector("svg")).not.toBeNull();
    expect(screen.getByText("Capacidad del vehículo superada (31 de 30)")).toBeInTheDocument();
    await waitFor(() => expect(campo).toHaveFocus());
  });

  it("reintentar tras un error de red repite la asignación con la misma clave; una nueva lectura usa otra", async () => {
    responder();
    postear({
      [LEER]: [leida("ASIGNABLE"), leida("ASIGNABLE", { bulto_id: "b10" })],
      [ASIGNAR]: [new Error("red"), ASIGNADO, ASIGNADO],
    });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    expect(await screen.findByText("No pudimos asignar el bulto. Revisa la conexión y toca «Reintentar».")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Bulto asignado a esta hoja.")).toBeInTheDocument();
    await userEvent.type(campo, "LUCG-000124-1{Enter}");
    await waitFor(() => expect(llamadas(ASIGNAR)).toHaveLength(3));
    const [primera, reintento, nueva] = POST.mock.calls
      .filter((c) => c[0] === ASIGNAR)
      .map((c) => c[1].params.header["Idempotency-Key"]);
    expect(reintento).toBe(primera);
    expect(nueva).not.toBe(primera);
    const horas = llamadas(ASIGNAR).map((c) => c.body.hora_dispositivo);
    expect(horas[1]).toBe(horas[0]);
  });

  it("dos lecturas seguidas: la primera, que responde después, también se asigna (CR-01)", async () => {
    responder();
    let soltarPrimera: (v: unknown) => void = () => undefined;
    const primera = new Promise((r) => (soltarPrimera = r));
    let lecturas = 0;
    POST.mockImplementation(async (ruta: string, op: { body: { bulto_id?: string } }) => {
      if (ruta === LEER) {
        lecturas += 1;
        return lecturas === 1 ? primera : ok(leida("ASIGNABLE", { bulto_id: "b10" }));
      }
      if (ruta === ASIGNAR) return ok({ ...ASIGNADO, bulto_id: op.body.bulto_id });
      return ok({});
    });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    await userEvent.type(campo, "LUCG-000124-1{Enter}");
    expect(await screen.findByText("Bulto asignado a esta hoja.")).toBeInTheDocument();
    soltarPrimera(ok(leida("ASIGNABLE", { bulto_id: "b9" })));
    await waitFor(() => expect(llamadas(ASIGNAR)).toHaveLength(2));
    expect(llamadas(ASIGNAR).map((c) => c.body.bulto_id).sort()).toEqual(["b10", "b9"]);
    // La pantalla sigue mostrando la lectura nueva.
    expect(screen.getByText("Bulto asignado a esta hoja.")).toBeInTheDocument();
  });

  it("si la lectura anterior no se asigna, lo avisa con su código para volver a leerla (CR-01)", async () => {
    responder();
    let soltarPrimera: (v: unknown) => void = () => undefined;
    const primera = new Promise((r) => (soltarPrimera = r));
    let lecturas = 0;
    POST.mockImplementation(async (ruta: string) => {
      if (ruta === LEER) {
        lecturas += 1;
        return lecturas === 1 ? primera : ok(leida("NO_ENCONTRADO", { bulto_id: null }));
      }
      if (ruta === ASIGNAR) throw new Error("red");
      return ok({});
    });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    await userEvent.type(campo, "XYZ{Enter}");
    expect(await screen.findByText("No encontramos ningún bulto con ese código.")).toBeInTheDocument();
    soltarPrimera(ok(leida("ASIGNABLE")));
    expect(await screen.findByText("LUCG-000123-2: no se asignó. Escanéelo de nuevo.")).toBeInTheDocument();
  });

  it("un refresco fallido conserva lo que no se asignó y las casillas del recaudo (4.3, I-3)", async () => {
    responder({
      permisos: [...TODOS, "hojas_ruta.cierre", "recaudo.ver", "hojas_ruta.legalizar"],
      ficha: hoja({ estado: "EN_CURSO" }),
    });
    const base = GET.getMockImplementation()!;
    let caida = false;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) => {
      if (caida && ruta.startsWith("/api/v1/hojas-ruta")) return problema(500, "ERROR");
      if (ruta !== "/api/v1/hojas-ruta/{hoja_id}/cierre") return base(ruta, ...resto);
      return ok({ ...CIERRE_VACIO, recaudo: [{ envio_id: "e1", guia: "LUCG-001", valor: "10000" }], recaudo_total: "10000" });
    });
    let soltarPrimera: (v: unknown) => void = () => undefined;
    const primera = new Promise((r) => (soltarPrimera = r));
    let lecturas = 0;
    POST.mockImplementation(async (ruta: string) => {
      if (ruta === LEER) {
        lecturas += 1;
        return lecturas === 1 ? primera : ok(leida("NO_ENCONTRADO", { bulto_id: null }));
      }
      if (ruta === ASIGNAR) throw new Error("red");
      return ok({});
    });
    const { cliente } = abrir();
    const campo = await screen.findByLabelText("Código del bulto o guía");
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    await userEvent.type(campo, "XYZ{Enter}");
    soltarPrimera(ok(leida("ASIGNABLE")));
    const aviso = "LUCG-000123-2: no se asignó. Escanéelo de nuevo.";
    expect(await screen.findByText(aviso)).toBeInTheDocument();
    // La tabla y sus tarjetas de móvil pintan la misma casilla.
    const casillas = () => screen.getAllByRole("checkbox", { name: "Recibido LUCG-001" });
    await waitFor(() => expect(casillas()).not.toHaveLength(0));
    await userEvent.click(casillas()[0]!);

    caida = true;
    await act(() => cliente.refetchQueries({ queryKey: claves.hoja("h1") }));

    expect(
      await screen.findByText("No pudimos actualizar la hoja de ruta. Lo que ves puede estar desactualizado."),
    ).toBeInTheDocument();
    expect(screen.getByText(aviso)).toBeInTheDocument();
    for (const casilla of casillas()) expect(casilla).not.toBeChecked();
  });

  it("reintenta la lectura que falló por la red", async () => {
    responder();
    postear({ [LEER]: [new Error("red"), leida("NO_ENCONTRADO", { bulto_id: null })] });
    const campo = await lector();
    await userEvent.type(campo, "XYZ{Enter}");
    expect(await screen.findByText(/No pudimos consultar el código/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("No encontramos ningún bulto con ese código.")).toBeInTheDocument();
    expect(llamadas(LEER)).toHaveLength(2);
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("EN_OTRA_HOJA ofrece «Mover a esta hoja» y lo confirma con DialogoMover", async () => {
    responder();
    const otra = { hoja_ruta_id: "h2", numero: 3, fecha: "2026-12-12", repartidor_nombre: "Luis Mora" };
    postear({
      [LEER]: [leida("EN_OTRA_HOJA", { otra_hoja: otra, movible: true, estado_bulto: "ASIGNADO" })],
      [MOVER]: [{ desasignado_id: "d", asignado_id: "a", bulto_id: "b9", envio_id: "e9", hoja_origen_id: "h2", hoja_ruta_id: "h1" }],
    });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    expect(await screen.findByText(/Está en la hoja de Luis Mora/)).toBeInTheDocument();
    expect(llamadas(ASIGNAR)).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Mover a esta hoja" }));
    const dialogo = await screen.findByRole("dialog");
    expect(within(dialogo).getByText("Mover bulto")).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Mover a esta hoja" }));
    await waitFor(() => expect(llamadas(MOVER)).toHaveLength(1));
    expect(llamadas(MOVER)[0].body).toMatchObject({ bulto_id: "b9", confirma: true });
    expect(await screen.findByText("Bulto LUCG-000123-2 movido a esta hoja.")).toBeInTheDocument();
  });

  it("RETENIDO muestra el motivo del catálogo y ninguna acción", async () => {
    responder();
    postear({ [LEER]: [leida("RETENIDO", { motivo_retenido: "RETENIDO_POR_CUENTA", estado_bulto: "BLOQUEADO_BODEGA" })] });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    expect(await screen.findByText("Retenido: Retenido por la cuenta")).toBeInTheDocument();
    const tarjeta = screen.getByText("Retenido: Retenido por la cuenta").parentElement!;
    expect(within(tarjeta).queryByRole("button")).toBeNull();
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("AMBIGUO lista los candidatos y ofrece la etiqueta LUCG solo si la API la admite", async () => {
    responder();
    const candidato = (id: string, admite: boolean) => ({
      bulto_id: id,
      envio_id: `e-${id}`,
      guia_lucg: `LUCG-${id}`,
      cuenta_id: "c1",
      cuenta: admite ? "Tienda Uno" : "IMILE",
      posicion: 1,
      admite_etiqueta: admite,
    });
    postear({
      [LEER]: [
        leida("AMBIGUO", { bulto_id: null, candidatos: [candidato("x1", false), candidato("x2", false)] }),
        leida("AMBIGUO", { bulto_id: null, candidatos: [candidato("x3", true), candidato("x4", false)] }),
      ],
    });
    const campo = await lector();
    await userEvent.type(campo, "123{Enter}");
    expect(await screen.findByText("LUCG-x1")).toBeInTheDocument();
    expect(screen.getByText("Lea el rótulo de la caja.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Imprimir etiqueta LUCG/ })).toBeNull();
    await userEvent.type(campo, "456{Enter}");
    expect(await screen.findByText("LUCG-x3")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /Imprimir etiqueta LUCG/ })).toHaveLength(1);
  });

  it("LEER_CODIGO_BULTO pide leer el rótulo y NO_ASIGNABLE muestra el estado", async () => {
    responder();
    postear({
      [LEER]: [
        leida("LEER_CODIGO_BULTO", { bulto_id: null }),
        leida("NO_ASIGNABLE", { estado_bulto: "ENTREGADO" }),
      ],
    });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123{Enter}");
    expect(await screen.findByText("Lea el rótulo de la caja.")).toBeInTheDocument();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    expect(await screen.findByText("El bulto no se puede asignar en su estado actual.")).toBeInTheDocument();
    expect(screen.getByText("Entregado")).toBeInTheDocument();
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("«Desasignar» solo en filas ASIGNADO, con confirmación y el texto de ZONA_REQUERIDA", async () => {
    responder();
    postear({ [DESASIGNAR]: [problema(409, "ZONA_REQUERIDA"), {}] });
    abrir();
    const botones = await screen.findAllByRole("button", { name: /Desasignar/ });
    // La tabla y la lista móvil traen la misma fila: un botón por cada una, solo del bulto ASIGNADO.
    expect(botones).toHaveLength(2);
    await userEvent.click(botones[0]!);
    const dialogo = await screen.findByRole("alertdialog");
    expect(within(dialogo).getByText(/LUCG-b1-1 sale de esta hoja/)).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Desasignar" }));
    expect(
      await screen.findByText("El envío no tiene zona: corrija la zona antes de desasignarlo."),
    ).toBeInTheDocument();
    const primera = llamadas(DESASIGNAR)[0];
    expect(primera.body.bulto_id).toBe("b1");
    // Reintentar la misma desasignación reusa su clave (regla 4).
    await userEvent.click(screen.getAllByRole("button", { name: /Desasignar/ })[0]!);
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Desasignar" }));
    await waitFor(() => expect(llamadas(DESASIGNAR)).toHaveLength(2));
    expect(llamadas(DESASIGNAR)[1].params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(await screen.findByText(/LUCG-b1-1 desasignado/)).toBeInTheDocument();
  });

  it("una desasignación nueva tras reasignar el bulto lleva otra clave aunque la anterior perdiera su respuesta (WR-01)", async () => {
    responder();
    let ficha = hoja();
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === "/api/v1/hojas-ruta/{hoja_id}" ? ok(ficha) : base(ruta, ...resto),
    );
    postear({
      [DESASIGNAR]: [new Error("red"), {}],
      [LEER]: [leida("ASIGNABLE", { bulto_id: "b1" })],
      [ASIGNAR]: [{ ...ASIGNADO, bulto_id: "b1" }],
    });
    abrir();
    await userEvent.click((await screen.findAllByRole("button", { name: /Desasignar/ }))[0]!);
    // La API sí desasignó, pero la respuesta se perdió: el refresco ya no trae el bulto.
    ficha = hoja({ asignados: [] });
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Desasignar" }));
    expect(await screen.findByText("Aún no hay bultos asignados")).toBeInTheDocument();
    // Se vuelve a asignar por escaneo y se desasigna de nuevo.
    ficha = hoja();
    await userEvent.type(screen.getByLabelText("Código del bulto o guía"), "LUCG-b1-1{Enter}");
    await userEvent.click((await screen.findAllByRole("button", { name: /Desasignar/ }))[0]!);
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Desasignar" }));
    await waitFor(() => expect(llamadas(DESASIGNAR)).toHaveLength(2));
    const [antes, despues] = llamadas(DESASIGNAR).map((c) => c.params.header["Idempotency-Key"]);
    expect(despues).not.toBe(antes);
  });

  it("traduce TRANSICION_INVALIDA al desasignar", async () => {
    responder();
    postear({ [DESASIGNAR]: [problema(409, "TRANSICION_INVALIDA")] });
    abrir();
    await userEvent.click((await screen.findAllByRole("button", { name: /Desasignar/ }))[0]!);
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Desasignar" }));
    expect(await screen.findByText("Ya lo tiene el repartidor: vuelve a bodega con el retorno.")).toBeInTheDocument();
  });

  it("la pestaña «Recibidos por el repartidor» lista los recibidos sin «Desasignar»", async () => {
    responder();
    abrir();
    await userEvent.click(await screen.findByRole("tab", { name: /Recibidos por el repartidor/ }));
    expect(await screen.findAllByText("LUCG-b2")).not.toHaveLength(0);
    const panel = screen.getByRole("tabpanel");
    expect(within(panel).queryByRole("button", { name: /Desasignar/ })).toBeNull();
  });

  it("«Cambiar vehículo» y «Registrar salida» solo con la hoja ABIERTA y con permiso; abren sus diálogos", async () => {
    responder();
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar salida" }));
    expect(await screen.findByRole("dialog", { name: "Registrar salida" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    await userEvent.click(screen.getByRole("button", { name: "Cambiar vehículo" }));
    expect(await screen.findByRole("dialog", { name: "Cambiar vehículo" })).toBeInTheDocument();
  });

  it("sin permisos de crear ni de salida no muestra esas acciones", async () => {
    responder({ permisos: ["hojas_ruta.ver", "hojas_ruta.asignar"] });
    await lector();
    expect(screen.queryByRole("button", { name: "Registrar salida" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cambiar vehículo" })).toBeNull();
  });

  it("con la hoja EN_CURSO no hay salida ni cambio de vehículo, pero el lector sigue activo (recarga)", async () => {
    responder({ ficha: hoja({ estado: "EN_CURSO", salida_en: "2026-12-12T12:30:00Z", salida_km: 1200 }) });
    postear({ [LEER]: [leida("ASIGNABLE")], [ASIGNAR]: [ASIGNADO] });
    const campo = await lector();
    expect(screen.getByText("En curso")).toBeInTheDocument();
    expect(screen.getByText(/1200 km/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar salida" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Cambiar vehículo" })).toBeNull();
    expect(campo).toBeEnabled();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    await waitFor(() => expect(llamadas(ASIGNAR)).toHaveLength(1));
  });

  it("con la hoja CERRADA no hay lector", async () => {
    responder({ ficha: hoja({ estado: "CERRADA" }) });
    abrir();
    expect(await screen.findByText("La hoja de ruta está cerrada: no admite más bultos.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Código del bulto o guía")).toBeNull();
  });

  it("sin red deshabilita el lector y las escrituras y avisa", async () => {
    responder();
    await lector();
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText(/Asignar bultos necesita conexión/)).toBeInTheDocument();
    expect(screen.getByLabelText("Código del bulto o guía")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Usar cámara" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Registrar salida" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cambiar vehículo" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: /Desasignar/ })) expect(b).toBeDisabled();
  });

  it("muestra el vacío con la instrucción de escanear", async () => {
    responder({ ficha: hoja({ asignados: [], recibidos: [] }) });
    abrir();
    expect(await screen.findByText("Escanee los bultos para asignarlos a esta hoja.")).toBeInTheDocument();
  });

  it("muestra el error de carga con «Reintentar»", async () => {
    responder({ ficha: new Error("x") });
    abrir();
    expect(await screen.findByText(/No pudimos cargar la hoja de ruta/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("no calcula zonas, vencimientos ni capacidad en el navegador (regla 5)", () => {
    expect(fuente).not.toMatch(/nivelPlazo|textoTiempo|Date\.(now|parse)|municipios\.includes|capacidad *[<>]/);
    // Ni comparando fechas: `new Date()` sin argumentos solo sella la hora del dispositivo (regla 7).
    expect(fuente).not.toMatch(/new Date\((?!\))|fecha_limite\s*[<>]/);
  });
});

describe("Plazo de entrega en el armado (4.3, D-14)", () => {
  const CALCULADO = "2026-12-12T15:00:00Z";
  const PASADO = "2026-12-12T13:00:00Z";
  const PRONTO = "2026-12-12T20:00:00Z";
  const plazo = (nivel: string | null, limite: string | null) => ({
    nivel,
    fecha_limite: limite,
    calculado_en: CALCULADO,
  });

  async function leerBulto(extra: object, resultado = "ASIGNABLE") {
    responder();
    postear({ [LEER]: [leida(resultado, extra)], [ASIGNAR]: [ASIGNADO] });
    await userEvent.type(await lector(), "LUCG-000123-2{Enter}");
    await screen.findByText("LUCG-000123");
  }

  it("vencido: el semáforo reemplaza el aviso «Envío vencido» y el bulto se asigna", async () => {
    await leerBulto({ ...plazo("error", PASADO), avisos: ["VENCIDO", "ZONA_FUERA"] });
    expect(screen.getByText("Vencido")).toBeInTheDocument();
    expect(screen.getByText(textoLimiteEntrega(PASADO))).toBeInTheDocument();
    expect(screen.getByText("venció hace 2 h")).toBeInTheDocument();
    expect(screen.queryByText("Envío vencido")).not.toBeInTheDocument();
    expect(screen.getByText("Zona fuera de las del repartidor")).toBeInTheDocument();
    expect(await screen.findByText("Bulto asignado a esta hoja.")).toBeInTheDocument();
  });

  it("por vencer que vence hoy: solo el semáforo", async () => {
    await leerBulto({ ...plazo("alerta", PRONTO), avisos: ["VENCE_HOY"] });
    expect(screen.getByText("Por vencer")).toBeInTheDocument();
    expect(screen.getByText("quedan 5 h")).toBeInTheDocument();
    expect(screen.queryByText("El envío vence hoy")).not.toBeInTheDocument();
  });

  it("dentro del plazo que vence hoy: semáforo y «El envío vence hoy»", async () => {
    await leerBulto({ ...plazo("ok", PRONTO), avisos: ["VENCE_HOY"] });
    expect(screen.getByText("Dentro del plazo")).toBeInTheDocument();
    expect(screen.getByText("El envío vence hoy")).toBeInTheDocument();
  });

  it("con límite y sin nivel (terminal): «Plazo de entrega: —», sin semáforo", async () => {
    await leerBulto(plazo(null, PASADO), "NO_ASIGNABLE");
    expect(screen.getByText("Plazo de entrega: —")).toBeInTheDocument();
    expect(screen.queryByText("Vencido")).not.toBeInTheDocument();
    expect(screen.queryByText(textoLimiteEntrega(PASADO))).not.toBeInTheDocument();
  });

  it("muestra la columna «Plazo de entrega» en las dos pestañas", async () => {
    responder({
      ficha: hoja({
        calculado_en: CALCULADO,
        asignados: [
          bulto("b1", "ASIGNADO", { nivel: "error", fecha_limite: PASADO }),
          bulto("b3", "ASIGNADO", { nivel: null, fecha_limite: null }),
          bulto("b4", "ASIGNADO", { nivel: null, fecha_limite: PASADO }),
        ],
        recibidos: [bulto("b2", "EN_PODER_REPARTIDOR", { nivel: "alerta", fecha_limite: PRONTO })],
      }),
    });
    abrir();
    const asignados = await screen.findByRole("table", { name: "Bultos asignados" });
    expect(within(asignados).getByRole("columnheader", { name: "Plazo de entrega" })).toBeInTheDocument();
    // Con el plazo, la tabla no cabe a 1024 px: se desplaza ella, no la página.
    expect(screen.getByRole("region", { name: "Bultos asignados" })).toContainElement(asignados);
    const [, vencido, sinPlazo, terminal] = within(asignados).getAllByRole("row");
    expect(within(vencido!).getByText("Vencido")).toBeInTheDocument();
    expect(within(vencido!).getByText("venció hace 2 h")).toBeInTheDocument();
    expect(within(sinPlazo!).getByText("Sin plazo")).toBeInTheDocument();
    expect(within(terminal!).getByText("—")).toBeInTheDocument();
    expect(within(terminal!).queryByText("Vencido")).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("tab", { name: "Recibidos por el repartidor (1)" }));
    const recibidos = screen.getByRole("table", { name: "Bultos recibidos por el repartidor" });
    expect(within(recibidos).getByRole("columnheader", { name: "Plazo de entrega" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Bultos recibidos por el repartidor" })).toContainElement(recibidos);
    expect(within(recibidos).getByText("Por vencer")).toBeInTheDocument();
  });
});

describe("Recaudo en efectivo en poder (D-16, D-24)", () => {
  it("con recaudo_en_poder muestra el dato en pesos", async () => {
    responder({ ficha: hoja({ recaudo_en_poder: "70000.00" }) });
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    const termino = screen.getByText("Recaudo en efectivo en poder");
    expect(termino.nextElementSibling).toHaveTextContent("$ 70.000");
  });

  it("con 0 muestra «$ 0»", async () => {
    responder({ ficha: hoja({ recaudo_en_poder: "0.00" }) });
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(screen.getByText("Recaudo en efectivo en poder").nextElementSibling).toHaveTextContent("$ 0");
  });

  it("con null (sin permiso) no muestra el dato", async () => {
    responder({ ficha: hoja({ recaudo_en_poder: null }) });
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(screen.queryByText("Recaudo en efectivo en poder")).not.toBeInTheDocument();
  });
});

describe("Entrada al cierre (D-09..D-14, R34)", () => {
  const CIERRE = [...TODOS, "hojas_ruta.cierre"];

  it("con la hoja EN_CURSO y permiso hojas_ruta.cierre muestra la sección «Cierre de ruta»", async () => {
    responder({ permisos: CIERRE, ficha: hoja({ estado: "EN_CURSO" }) });
    abrir();
    expect(await screen.findByRole("heading", { name: "Cierre de ruta" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Registrar regreso" })).toBeEnabled();
  });

  it("con la hoja ABIERTA no hay cierre", async () => {
    responder({ permisos: CIERRE });
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(screen.queryByRole("heading", { name: "Cierre de ruta" })).not.toBeInTheDocument();
  });

  it("sin permiso hojas_ruta.cierre no hay cierre", async () => {
    responder({ ficha: hoja({ estado: "EN_CURSO" }) });
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(screen.queryByRole("heading", { name: "Cierre de ruta" })).not.toBeInTheDocument();
  });

  it("con la hoja CERRADA muestra el regreso en la cabecera y el cierre sin «Registrar regreso»", async () => {
    responder({
      permisos: CIERRE,
      ficha: hoja({
        estado: "CERRADA",
        regreso_en: "2026-12-12T23:00:00Z",
        regreso_km: 1250,
        regreso_recibido_por_nombre: "Luis Mora",
      }),
    });
    abrir();
    expect(await screen.findByText("Hoja cerrada")).toBeInTheDocument();
    expect(screen.getByText("Regreso").nextElementSibling).toHaveTextContent("2026-12-12 18:00 · 1250 km · recibió Luis Mora");
    expect(screen.queryByRole("button", { name: "Registrar regreso" })).not.toBeInTheDocument();
  });
});

describe("En poder del repartidor, todas sus hojas (D-14)", () => {
  const CAJA = [...TODOS, "recaudo.ver"];
  const ETIQUETA = "En poder del repartidor (todas sus hojas)";

  it("con recaudo_en_poder_repartidor y recaudo.ver lo muestra en pesos con la hoja EN_CURSO", async () => {
    responder({ permisos: CAJA, ficha: hoja({ estado: "EN_CURSO", recaudo_en_poder_repartidor: "30000.00" }) });
    abrir();
    expect((await screen.findByText(ETIQUETA)).nextElementSibling).toHaveTextContent("$ 30.000");
  });

  it("también con la hoja CERRADA", async () => {
    responder({ permisos: CAJA, ficha: hoja({ estado: "CERRADA", recaudo_en_poder_repartidor: "30000.00" }) });
    abrir();
    expect((await screen.findByText(ETIQUETA)).nextElementSibling).toHaveTextContent("$ 30.000");
  });

  it("con 0 muestra «$ 0»", async () => {
    responder({ permisos: CAJA, ficha: hoja({ recaudo_en_poder_repartidor: "0" }) });
    abrir();
    expect((await screen.findByText(ETIQUETA)).nextElementSibling).toHaveTextContent("$ 0");
  });

  it("sin recaudo.ver (campo ausente) no aparece", async () => {
    responder({ ficha: hoja() });
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(screen.queryByText(ETIQUETA)).not.toBeInTheDocument();
  });
});

describe("Intentos agotados y fecha acordada en la asignación (D-06, D-08)", () => {
  it("INTENTOS_AGOTADOS con 3 de 3: borde de error, su texto y no se asigna", async () => {
    responder();
    postear({ [LEER]: [leida("INTENTOS_AGOTADOS", { intentos_usados: 3, intentos_maximo: 3 })] });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    const titulo = await screen.findByText("Intentos agotados (3 de 3): el coordinador debe decidir en «Novedades».");
    expect(titulo.closest("[class*='border-l-4']")).toHaveClass("border-l-estado-error");
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("AGOTADO de 3.1 conserva su texto", async () => {
    responder();
    postear({ [LEER]: [leida("AGOTADO")] });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123{Enter}");
    expect(await screen.findByText("Todos los bultos de este envío ya están en esta hoja.")).toBeInTheDocument();
  });

  it("ASIGNABLE con fecha acordada la muestra", async () => {
    responder();
    postear({ [LEER]: [leida("ASIGNABLE", { fecha_acordada: "2026-12-20" })], [ASIGNAR]: [ASIGNADO] });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    expect(await screen.findByText("Fecha acordada: 20 dic 2026")).toBeInTheDocument();
  });
});

describe("Envío por devolver (4.1, D-01)", () => {
  const RECHAZO =
    "El envío está por devolver: no se asigna a una hoja de ruta. Si hay que entregarlo, el coordinador cancela la devolución.";

  it("la lectura POR_DEVOLVER muestra su texto con borde de alerta, suena el error y no asigna", async () => {
    responder();
    postear({ [LEER]: [leida("POR_DEVOLVER")] });
    const campo = await lector();
    await userEvent.type(campo, "LUCG-000123-2{Enter}");
    const titulo = await screen.findByText(RECHAZO);
    expect(titulo.closest("[class*='border-l-4']")).toHaveClass("border-l-estado-alerta");
    expect(senalLectura).toHaveBeenCalledWith(false);
    expect(llamadas(ASIGNAR)).toHaveLength(0);
  });

  it("el 409 de asignar o mover usa el mismo texto que la lectura", () => {
    expect(textoErrorRutas(new ErrorApi(409, "POR_DEVOLVER"), "Otro")).toBe(RECHAZO);
  });

  it("el retorno, el aviso de conflicto y la decisión de una novedad tienen su texto", () => {
    expect(textoRetornado(false, "POR_DEVOLVER")).toBe(
      "Retornado · el envío está por devolver: espera su lote de devolución",
    );
    expect(textoRetornado(false, "DEVUELTO_EN_PARTE")).toBe(
      "Retornado · otra parte del envío ya se devuelve: espera al coordinador",
    );
    expect(textoAvisoBulto("EN_DEVOLUCION", "LUCG-000123-1")).toBe("El bulto LUCG-000123-1 está en un lote de devolución.");
    expect(textoErrorNovedades(new ErrorApi(409, "POR_DEVOLVER"))).toBe(
      "El envío está por devolver: cancela la devolución antes de decidir.",
    );
  });
});

describe("Conflictos abiertos de la hoja (D-04)", () => {
  const RESUMEN = "/api/v1/conflictos/resumen";
  const COORDINADOR = [...TODOS, "hojas_ruta.cierre", "conflictos.ver"];

  /** `responder` con el resumen de conflictos de la hoja. */
  function conResumen(abiertos: number, permisos: string[] = COORDINADOR, ficha: object = hoja()) {
    responder({ permisos, ficha });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === RESUMEN ? ok({ abiertos }) : base(ruta, ...resto),
    );
  }
  const pedidosResumen = () => GET.mock.calls.filter((c) => c[0] === RESUMEN);

  it("con 2 conflictos abiertos muestra «2 conflictos» con enlace a la bandeja filtrada por la hoja", async () => {
    conResumen(2);
    abrir();
    const enlace = await screen.findByRole("link", { name: "2 conflictos" });
    expect(enlace).toHaveAttribute("href", "/consola/rutas/conflictos?hoja=h1");
    expect(pedidosResumen()[0][1]).toEqual({ params: { query: { hoja_ruta_id: "h1" } } });
  });

  it("con 1 conflicto dice «1 conflicto» y el enlace conserva la cuenta elegida", async () => {
    conResumen(1);
    renderConConsulta(
      <Routes>
        <Route path="/consola/rutas/hojas/:id" element={<HojaRuta />} />
      </Routes>,
      { ruta: "/consola/rutas/hojas/h1?cuenta=c1" },
    );
    expect(await screen.findByRole("link", { name: "1 conflicto" })).toHaveAttribute(
      "href",
      "/consola/rutas/conflictos?hoja=h1&cuenta=c1",
    );
  });

  it("con 0 conflictos no muestra nada", async () => {
    conResumen(0);
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    await waitFor(() => expect(pedidosResumen()).toHaveLength(1));
    expect(screen.queryByRole("link", { name: /conflicto/ })).not.toBeInTheDocument();
  });

  it("bodega, sin conflictos.ver, no pide el resumen ni ve conflictos", async () => {
    conResumen(3, TODOS);
    abrir();
    await screen.findByRole("heading", { name: "Hoja de ruta N.º 7" });
    expect(pedidosResumen()).toHaveLength(0);
    expect(screen.queryByText(/conflicto/)).not.toBeInTheDocument();
  });

  it("la sección «Cierre de ruta» sigue igual con el contador de conflictos (ADR-034 §12)", async () => {
    conResumen(2, COORDINADOR, hoja({ estado: "EN_CURSO" }));
    abrir();
    expect(await screen.findByRole("heading", { name: "Cierre de ruta" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Registrar regreso" })).toBeEnabled();
    expect(await screen.findByRole("link", { name: "2 conflictos" })).toBeInTheDocument();
  });
});
