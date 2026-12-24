import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Carga from "./Carga";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const CONTEOS = { creadas: 0, aplicadas: 0, repetidas: 0, conflictos: 0, errores: 0, sin_llegada_registrada: 0, fuera_cobertura: 0 };

function importacion(estado: string, extra: object = {}) {
  return {
    id: "i1",
    cuenta_id: "c1",
    conector: "IMILE",
    tipo: "LLEGADA",
    sha256: "x",
    nombre_archivo: "llegada.xlsx",
    origen: "API",
    estado,
    filas_total: 3,
    conteos: CONTEOS,
    error: null,
    creado_en: "2026-12-01T15:00:00Z",
    iniciado_en: null,
    terminado_en: null,
    filas: [],
    siguiente_fila: null,
    ...extra,
  };
}

function fila(n: number) {
  return { fila: n, guia: `G${n}`, resultado: "error", motivo: "guía ausente o con formato no reconocido", diferencias: [], marcas: [], evento_id: null, envio_id: null };
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/cuentas" ? { data: [CUENTA] } : { data: {} }));
});
afterEach(() => act(() => onlineManager.setOnline(true)));

const ARCHIVO = () => new File([new Uint8Array([1, 2, 3])], "llegada.xlsx");

async function elegirYCargar() {
  await userEvent.upload(await screen.findByLabelText("Archivo de IMILE"), ARCHIVO());
  expect(screen.getByTestId("archivo-nombre")).toHaveTextContent("llegada.xlsx");
  await userEvent.click(screen.getByRole("button", { name: "Cargar" }));
}

describe("Carga de archivos IMILE", () => {
  it("si la cuenta sale de la lista, descarta el archivo elegido y no lo carga en la que la reemplaza (3.5.1)", async () => {
    const OTRA = { ...CUENTA, id: "c2", nombre: "IMILE Norte" };
    let cuentas = [CUENTA, OTRA];
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/cuentas" ? { data: cuentas } : { data: {} }));
    const { cliente } = renderConConsulta(<Carga />, { ruta: "/consola/imile/carga?cuenta=c1" });
    await vi.waitFor(() => expect(cliente.isFetching()).toBe(0));
    await userEvent.upload(screen.getByLabelText("Archivo de IMILE"), ARCHIVO());
    expect(screen.getByRole("button", { name: "Cargar" })).toBeEnabled();
    cuentas = [OTRA];
    await act(() => cliente.invalidateQueries());
    await vi.waitFor(() => expect(screen.queryByTestId("archivo-nombre")).toBeNull());
    expect(screen.getByRole("button", { name: "Cargar" })).toBeDisabled();
    expect(POST).not.toHaveBeenCalled();
  });

  it("manda multipart con Idempotency-Key, sondea PROCESANDO y se detiene en COMPLETADA", async () => {
    POST.mockResolvedValue({ data: importacion("PROCESANDO") });
    let consultas = 0;
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
      consultas += 1;
      return {
        data:
          consultas === 1
            ? importacion("PROCESANDO")
            : importacion("COMPLETADA", { conteos: { ...CONTEOS, creadas: 5, repetidas: 2 } }),
      };
    });
    renderConConsulta(<Carga />);
    await elegirYCargar();

    expect(await screen.findByText(/Procesando…/)).toBeInTheDocument();
    const [ruta, opciones] = POST.mock.calls[0] as [string, { headers: Record<string, string>; bodySerializer: () => FormData }];
    expect(ruta).toBe("/api/v1/importaciones/imile");
    expect(opciones.headers["Idempotency-Key"]).toMatch(/^[0-9a-f]{64}$/);
    const datos = opciones.bodySerializer();
    expect(datos.get("cuenta_id")).toBe("c1");
    expect((datos.get("archivo") as File).name).toBe("llegada.xlsx");

    expect(await screen.findByText(/Importación completada: 5 creadas/, {}, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByTestId("cifra-creadas")).toHaveTextContent("5");
    expect(screen.getByTestId("cifra-repetidas")).toHaveTextContent("2");
    const llamadas = consultas;
    await new Promise((r) => setTimeout(r, 2500));
    expect(consultas).toBe(llamadas);
  }, 15000);

  it("el sondeo pide solo la cabecera (una fila) y no crece con las páginas cargadas", async () => {
    POST.mockResolvedValue({ data: importacion("PROCESANDO") });
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/cuentas" ? { data: [CUENTA] } : { data: importacion("PROCESANDO", { siguiente_fila: 7 }) }));
    renderConConsulta(<Carga />);
    await elegirYCargar();
    await screen.findByText(/Procesando…/);
    const peticiones = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/importaciones/{importacion_id}");
    expect(peticiones().some((c) => c[1].params.query.limite === 1)).toBe(true);
    await userEvent.click(await screen.findByRole("button", { name: "Ver más" }));
    await vi.waitFor(() => expect(peticiones().filter((c) => c[1].params.query.desde_fila === 7)).toHaveLength(1));
    const antes = peticiones().filter((c) => c[1].params.query.limite === 100).length;
    await new Promise((r) => setTimeout(r, 2600));
    // Con dos páginas cargadas ya no se vuelven a pedir las filas: solo la cabecera.
    expect(peticiones().filter((c) => c[1].params.query.limite === 100).length).toBe(antes);
    expect(peticiones().filter((c) => c[1].params.query.limite === 1).length).toBeGreaterThan(1);
  }, 10000);

  it("la misma selección manda siempre la misma clave", async () => {
    POST.mockResolvedValue({ data: importacion("COMPLETADA") });
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/cuentas" ? { data: [CUENTA] } : { data: importacion("COMPLETADA") }));
    renderConConsulta(<Carga />);
    await elegirYCargar();
    await screen.findByText(/Importación completada/);
    await elegirYCargar();
    await vi.waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(POST.mock.calls[1][1].headers["Idempotency-Key"]).toBe(POST.mock.calls[0][1].headers["Idempotency-Key"]);
  });

  it("FALLIDA muestra el motivo de la API y la instrucción de revisar el archivo", async () => {
    POST.mockResolvedValue({ data: importacion("PROCESANDO") });
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/cuentas" ? { data: [CUENTA] } : { data: importacion("FALLIDA", { error: "ARCHIVO_INVALIDO" }) },
    );
    renderConConsulta(<Carga />);
    await elegirYCargar();
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/ARCHIVO_INVALIDO/);
    expect(aviso).toHaveTextContent(/Revisa que sea el Excel de IMILE/);
  });

  it("un 422 de la API se muestra con su detalle", async () => {
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "ARCHIVO_NO_RECONOCIDO", detail: "El archivo no tiene la cabecera de llegada ni la de entregas de IMILE" },
      response: { status: 422 },
    });
    renderConConsulta(<Carga />);
    await elegirYCargar();
    expect(await screen.findByRole("alert")).toHaveTextContent(/no tiene la cabecera de llegada/);
  });

  it("un 409 CUENTA_SIN_CONECTOR muestra el estado de la cuenta en vez del aviso de error", async () => {
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "CUENTA_SIN_CONECTOR", detail: "La cuenta no usa el conector IMILE" },
      response: { status: 409 },
    });
    renderConConsulta(<Carga />, { ruta: "/consola/imile/carga?cuenta=c1" });
    await elegirYCargar();
    expect(await screen.findByText("Esta cuenta no usa el conector IMILE")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Envíos" })).toHaveAttribute("href", "/consola/envios?cuenta=c1");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("muestra las filas con error y «Ver más» pide desde_fila=siguiente_fila", async () => {
    POST.mockResolvedValue({ data: importacion("COMPLETADA_CON_ERRORES") });
    GET.mockImplementation(async (ruta: string, opciones?: { params: { query: { desde_fila: number } } }) => {
      if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
      const pagina2 = opciones?.params.query.desde_fila === 7;
      return {
        data: importacion("COMPLETADA_CON_ERRORES", {
          conteos: { ...CONTEOS, errores: 2 },
          filas: pagina2 ? [fila(9)] : [fila(5)],
          siguiente_fila: pagina2 ? null : 7,
        }),
      };
    });
    renderConConsulta(<Carga />);
    await elegirYCargar();
    expect((await screen.findAllByText("G5")).length).toBeGreaterThan(0);
    // La primera página no manda desde_fila: la API empieza sola en la fila 2 (la 1 es el encabezado).
    const primera = GET.mock.calls.find((c) => c[0] === "/api/v1/importaciones/{importacion_id}" && c[1].params.query.limite === 100)!;
    expect(primera[1].params.query.desde_fila).toBeUndefined();
    expect(screen.getAllByText("guía ausente o con formato no reconocido").length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Ver más" }));
    expect((await screen.findAllByText("G9")).length).toBeGreaterThan(0);
    const ultima = GET.mock.calls.filter((c) => c[0] === "/api/v1/importaciones/{importacion_id}" && c[1].params.query.limite === 100).at(-1)!;
    expect(ultima[1].params.query.desde_fila).toBe(7);
    expect(screen.queryByRole("button", { name: "Ver más" })).not.toBeInTheDocument();
  });

  it("sin conexión deshabilita la carga con el motivo", async () => {
    renderConConsulta(<Carga />);
    await screen.findByLabelText("Archivo de IMILE");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("La carga no está disponible sin conexión.")).toBeInTheDocument();
    expect(screen.getByLabelText("Archivo de IMILE")).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cargar" })).toBeDisabled();
  });
});
