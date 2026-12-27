import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { rutasConsola } from "../rutas";
import CrucesDiarios from "./CrucesDiarios";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const LISTA = "/api/v1/cruce/dias";
const AVANCE = "/api/v1/cruce/avance";
const CUENTAS = [{ id: "c1", nombre: "IMILE", usa_conector: true, contrato_vigente: true }];

const ok = (data: unknown) => ({ data, response: new Response() });
const fallo = (status: number) => ({
  data: undefined,
  error: { title: "FALLO" },
  response: new Response(null, { status }),
});

function fila(extra: Record<string, unknown> = {}) {
  return {
    dia: "2026-12-24",
    resultado: "SIN_DIFERENCIAS",
    efecto: "SUMA",
    numero: 6,
    diferencias: 0,
    sin_causa: 0,
    entregas_sin_hoja: 3,
    cambio_despues: false,
    falta_reconteo: false,
    medido_en: "2026-12-25T13:40:00Z",
    ...extra,
  };
}

const enEspera = {
  resultado: "EN_ESPERA",
  efecto: "POR_DEFINIR",
  numero: null,
  diferencias: null,
  sin_causa: null,
  entregas_sin_hoja: null,
};

const SIN_INICIO = {
  situacion: "SIN_INICIO",
  numero: 0,
  meta: 10,
  inicio: null,
  casillas: [],
  reinicio: null,
  aviso: null,
  completado_el: null,
  acciones_permitidas: ["REGISTRAR_INICIO"],
};

let items: ReturnType<typeof fila>[];
let total: number;
let avance: Record<string, unknown>;
let falla: Partial<Record<string, number>>;

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  items = [fila()];
  total = 0;
  avance = SIN_INICIO;
  falla = {};
  GET.mockImplementation(async (ruta: string) => {
    const status = falla[ruta];
    if (status) return fallo(status);
    if (ruta === LISTA) return ok({ total: total || items.length, posicion: 0, limite: 50, items });
    if (ruta === AVANCE) return ok(avance);
    return ok(CUENTAS);
  });
});

afterEach(() => act(() => onlineManager.setOnline(true)));

function Destino() {
  const { pathname, search } = useLocation();
  return <p>{`destino ${pathname}${search}`}</p>;
}

function Url() {
  return <p data-testid="url">{useLocation().search}</p>;
}

function abrir(filtros = "") {
  renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/imile/cruce" element={<CrucesDiarios />} />
        <Route path="/consola/imile/cruce/:dia" element={<Destino />} />
        <Route path="/consola/imile/carga" element={<Destino />} />
      </Routes>
      <Url />
    </>,
    { ruta: `/consola/imile/cruce?cuenta=c1${filtros}` },
  );
}

const tablaDias = async () => within(await screen.findByRole("table", { name: "Días del cruce" }));
const consultas = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta);
const ultimaQuery = () => consultas(LISTA).at(-1)![1].params.query;

async function filtrar(opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: "Resultado" }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

describe("lista del cruce diario", () => {
  it("muestra el avance y el día con todo lo que dio la API", async () => {
    abrir();
    const tabla = await tablaDias();
    expect(screen.getByRole("heading", { level: 1, name: "Cruce diario" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Diez días seguidos",
      "Días",
    ]);
    expect(tabla.getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Día",
      "Resultado",
      "Días seguidos",
      "Diferencias",
      "Sin causa",
      "Entregas sin hoja de ruta",
      "Medido el",
    ]);
    expect(tabla.getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "24 dic 2026",
      "Sin diferencias",
      "Día 6",
      "0",
      "0",
      "3",
      "25 dic 2026, 08:40",
    ]);
    expect(consultas(LISTA)[0]![1].params.query).toEqual({ cuenta_id: "c1", posicion: 0, limite: 50 });
    expect(consultas(AVANCE)[0]![1].params.query).toEqual({ cuenta_id: "c1" });
  });

  it("en espera no muestra ceros; distingue el reconteo y marca lo que cambió después", async () => {
    items = [
      fila({ resultado: "POR_EXPLICAR", efecto: "DETIENE", numero: null, diferencias: 2, sin_causa: 2, cambio_despues: true }),
      fila({ dia: "2026-12-23", ...enEspera }),
      fila({ dia: "2026-12-22", ...enEspera, falta_reconteo: true }),
    ];
    abrir();
    const [primera, segunda, tercera] = (await tablaDias()).getAllByRole("row").slice(1);
    const celdas = (f: HTMLElement) => within(f).getAllByRole("cell").map((c) => c.textContent);
    expect(celdas(primera!).slice(1, 6)).toEqual([
      "Por explicar (2)Cambió después",
      "Detiene el avance",
      "2",
      "2",
      "3",
    ]);
    expect(celdas(segunda!).slice(1, 6)).toEqual(["Faltan archivos de IMILE", "Por definir", "—", "—", "—"]);
    expect(celdas(tercera!)[1]).toBe("Falta el reconteo");
  });

  it("el aviso del avance distingue la espera por reconteo", async () => {
    avance = {
      ...SIN_INICIO,
      situacion: "EN_CURSO",
      inicio: "2026-12-20",
      aviso: { tipo: "EN_ESPERA", dia: "2026-12-22", cantidad: null, falta_reconteo: true },
    };
    abrir();
    expect(
      await screen.findByText("Falta el reconteo del 22 dic 2026. El avance puede cambiar cuando se haga."),
    ).toBeInTheDocument();
  });

  it("la fila abre el día", async () => {
    abrir();
    await userEvent.click((await tablaDias()).getAllByRole("row")[1]!);
    expect(screen.getByText("destino /consola/imile/cruce/2026-12-24?cuenta=c1")).toBeInTheDocument();
  });

  it("filtra por resultado desde la URL sin cambiar la caja del avance", async () => {
    avance = { ...SIN_INICIO, situacion: "EN_CURSO", numero: 6, inicio: "2026-12-18" };
    abrir();
    await tablaDias();
    const caja = (await screen.findByRole("heading", { name: "Diez días seguidos" })).closest("section")!;
    await within(caja).findByText("6 de 10");
    const antes = caja.textContent;
    expect(screen.getByRole("button", { name: "Limpiar filtro" })).toBeDisabled();

    await filtrar("Por explicar");
    await waitFor(() => expect(ultimaQuery()).toMatchObject({ resultado: "POR_EXPLICAR", posicion: 0 }));
    expect(screen.getByTestId("url")).toHaveTextContent("?cuenta=c1&resultado=POR_EXPLICAR");
    expect(caja.textContent).toBe(antes);
    expect(consultas(AVANCE)).toHaveLength(1);

    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtro" }));
    await waitFor(() => expect(screen.getByTestId("url").textContent).toBe("?cuenta=c1"));
  });

  it("el filtro ofrece «Todos» y los seis resultados, sin número; cambiarlo vuelve a la primera página", async () => {
    total = 120;
    abrir("&posicion=50");
    await tablaDias();
    await userEvent.click(screen.getByRole("combobox", { name: "Resultado" }));
    expect((await screen.findAllByRole("option")).map((o) => o.textContent)).toEqual([
      "Todos",
      "Sin diferencias",
      "Diferencias explicadas",
      "Por explicar",
      "Error de la plataforma",
      "Faltan archivos de IMILE",
      "Sin movimiento",
    ]);
    await userEvent.click(screen.getByRole("option", { name: "Sin movimiento" }));
    await waitFor(() => expect(screen.getByTestId("url").textContent).toBe("?cuenta=c1&resultado=SIN_MOVIMIENTO"));
  });

  it("un resultado desconocido en la URL no llega a la API", async () => {
    abrir("&resultado=OTRO");
    await tablaDias();
    expect(ultimaQuery().resultado).toBeUndefined();
  });

  it("filtro sin resultados: «Ningún día coincide»", async () => {
    items = [];
    abrir("&resultado=EXPLICADO");
    expect(await screen.findByText("Ningún día coincide")).toBeInTheDocument();
    expect(screen.getByText("Cambia o limpia el filtro.")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Limpiar filtro" })).toHaveLength(2);
    expect(screen.queryByText("Aún no hay días para cruzar")).not.toBeInTheDocument();
  });

  it("sin días muestra el vacío con «Cargar archivo»", async () => {
    items = [];
    abrir();
    expect(await screen.findByText("Aún no hay días para cruzar")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar archivo" })).toHaveAttribute(
      "href",
      "/consola/imile/carga?cuenta=c1",
    );
  });

  it("con un solo día no hay paginador", async () => {
    abrir();
    await tablaDias();
    expect(screen.queryByRole("button", { name: /Anterior|Siguiente/ })).not.toBeInTheDocument();
  });

  it("cargando muestra esqueletos y ninguna cifra", async () => {
    GET.mockImplementation((ruta: string) =>
      ruta === LISTA || ruta === AVANCE ? new Promise(() => {}) : Promise.resolve(ok(CUENTAS)),
    );
    abrir();
    await waitFor(() => expect(consultas(AVANCE)).toHaveLength(1));
    expect(screen.queryByText(/de 10/)).not.toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("si el avance falla lo dice con «Reintentar» y la lista sigue", async () => {
    falla = { [AVANCE]: 500 };
    abrir();
    expect(
      await screen.findByText("No pudimos cargar el avance. Revisa la conexión y toca «Reintentar»."),
    ).toBeInTheDocument();
    await tablaDias();
    falla = {};
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("button", { name: "Registrar inicio" })).toBeInTheDocument();
  });

  it("sin permiso lo dice una sola vez", async () => {
    falla = { [AVANCE]: 403, [LISTA]: 403 };
    abrir();
    expect(await screen.findByText("No tienes permiso para ver esta pantalla.")).toBeInTheDocument();
    expect(screen.getAllByText("Sin permiso")).toHaveLength(1);
    expect(screen.queryByRole("combobox", { name: "Resultado" })).not.toBeInTheDocument();
  });

  it("registra el inicio: confirma y el foco pasa al aviso", async () => {
    POST.mockImplementation(async () => {
      avance = { ...SIN_INICIO, situacion: "EN_CURSO", inicio: "2026-01-05", acciones_permitidas: ["CAMBIAR_INICIO"] };
      return ok({ dia: "2026-01-05" });
    });
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar inicio" }));
    const dialogo = within(screen.getByRole("dialog"));
    await userEvent.type(dialogo.getByLabelText("Primer día"), "2026-01-05");
    await userEvent.click(dialogo.getByRole("button", { name: "Registrar inicio" }));

    const texto = await screen.findByText("Los diez días empiezan el 5 ene 2026.");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(texto.closest("[tabindex='-1']")).toHaveFocus());
    expect(await screen.findByText("Inicio: 5 ene 2026")).toBeInTheDocument();
    expect(POST.mock.calls[0]![1].body).toEqual({ dia: "2026-01-05" });
  });

  it("al cancelar el diálogo el foco vuelve a su botón", async () => {
    abrir();
    const boton = await screen.findByRole("button", { name: "Registrar inicio" });
    await userEvent.click(boton);
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    await waitFor(() => expect(boton).toHaveFocus());
    expect(POST).not.toHaveBeenCalled();
  });

  it("la entrada va después de «Importaciones», con el conector y el permiso «cruce.ver»", () => {
    const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);
    expect(indice("imile/cruce")).toBeGreaterThan(indice("imile/importaciones/:id"));
    expect(indice("imile/cruce")).toBeLessThan(indice("imile/hallazgos"));
    // El marco solo pinta las entradas cuyo `permiso` trae el usuario (Marco.tsx).
    expect(rutasConsola[indice("imile/cruce")]).toMatchObject({
      texto: "Cruce diario",
      seccion: "IMILE",
      conector: "IMILE",
      permiso: "cruce.ver",
    });
  });
});
