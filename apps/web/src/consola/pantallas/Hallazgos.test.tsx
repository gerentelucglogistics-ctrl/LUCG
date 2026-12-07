import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Hallazgos from "./Hallazgos";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const CONTROLES = [
  "WEB_SIN_APP",
  "SIN_COORDENADAS",
  "MISMO_PUNTO",
  "RAFAGA",
  "RECEPTOR_OTROS_SIN_NOMBRE",
  "FUERA_HORARIO",
  "OFFLINE_TARDIO",
  "MUNICIPIO_DISTINTO",
];

function pagina(items: object[] = [], extra: object = {}) {
  return {
    data: {
      total: items.length,
      posicion: 0,
      limite: 50,
      items,
      conteos_por_control: Object.fromEntries(CONTROLES.map((c) => [c, c === "RAFAGA" ? 7 : 0])),
      calculado_hasta: "2026-12-02T03:30:00Z",
      dias_calculados: 30,
      ...extra,
    },
  };
}

const HALLAZGO = {
  id: 1,
  envio_id: "e1",
  evento_id: "v1",
  guia: "IM123",
  dia: "2026-12-01",
  control: "RAFAGA",
  da_normalizado: "PEPE PEREZ",
  detalle: { segundos: 12, umbral: 60 },
  calculado_en: "2026-12-02T03:30:00Z",
};

function responder(hallazgos: unknown) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/calidad/hallazgos") return hallazgos;
    return { data: {} };
  });
}
const RUTA = "/consola/imile/hallazgos?cuenta=c1";
const consultas = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/calidad/hallazgos");

beforeEach(() => GET.mockReset());
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Hallazgos de calidad", () => {
  it("los filtros control, día y DA de la URL viajan a la API", async () => {
    responder(pagina([HALLAZGO]));
    renderConConsulta(<Hallazgos />, { ruta: `${RUTA}&control=RAFAGA&dia=2026-12-01&da=PEPE` });
    await screen.findAllByText("IM123");
    expect(consultas()[0][1].params.query).toMatchObject({ cuenta_id: "c1", control: "RAFAGA", dia: "2026-12-01", da: "PEPE" });
  });

  it("valores inválidos de la URL no llegan a la API", async () => {
    responder(pagina([HALLAZGO]));
    renderConConsulta(<Hallazgos />, { ruta: `${RUTA}&control=INVENTADO&dia=ayer` });
    await screen.findAllByText("IM123");
    const q = consultas()[0][1].params.query;
    expect(q.control).toBeUndefined();
    expect(q.dia).toBeUndefined();
  });

  it("filtrar por DA pone el valor en la consulta", async () => {
    responder(pagina([HALLAZGO]));
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    await screen.findAllByText("IM123");
    await userEvent.type(screen.getByLabelText("DA"), "JUAN");
    await userEvent.click(screen.getByRole("button", { name: "Filtrar" }));
    await vi.waitFor(() => expect(consultas().at(-1)![1].params.query.da).toBe("JUAN"));
  });

  it("muestra los conteos por control y la marca de agua en hora de Bogotá", async () => {
    responder(pagina([HALLAZGO]));
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    expect(await screen.findByText(/Calculado hasta: 2026-12-01 22:30/)).toBeInTheDocument();
    expect(screen.getByTestId("conteo-RAFAGA")).toHaveTextContent("7");
    expect(screen.getByTestId("conteo-WEB_SIN_APP")).toHaveTextContent("0");
    expect(screen.getAllByText("Entregas en ráfaga").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/segundos: 12/).length).toBeGreaterThan(0);
  });

  it("es de solo lectura: no hay botones de revisar, descartar ni editar", async () => {
    responder(pagina([HALLAZGO]));
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    await screen.findAllByText("IM123");
    expect(screen.queryByRole("button", { name: /revisar|descartar|editar|aprobar/i })).not.toBeInTheDocument();
    expect(screen.getByText("La revisión de hallazgos llega en una fase posterior.")).toBeInTheDocument();
  });

  it("vacío con instrucción", async () => {
    responder(pagina([]));
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    expect(await screen.findByText("No hay hallazgos para estos filtros")).toBeInTheDocument();
  });

  it("nunca calculado avisa que faltan cálculos", async () => {
    responder(pagina([], { calculado_hasta: null, dias_calculados: 0 }));
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    expect(await screen.findByText(/Aún no se han calculado/)).toBeInTheDocument();
  });

  it("un 500 muestra el error con Reintentar", async () => {
    responder({ data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar los hallazgos/);
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder(pagina([]));
    renderConConsulta(<Hallazgos />, { ruta: RUTA });
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});
