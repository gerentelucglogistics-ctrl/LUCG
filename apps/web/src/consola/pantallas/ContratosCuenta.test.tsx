import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import ContratosCuenta from "./ContratosCuenta";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a), PATCH: (...a: unknown[]) => PATCH(...a) },
}));

const REGLAS = {
  intentos_max: 3,
  intentos_ventana_dias: 3,
  plazo_dias: 3,
  plazo_habiles: false,
  plazo_corte: "fin_de_dia",
  multa: { tipo: null, valor: null },
  riesgo_perdido_dias: null,
  semaforo_amarillo_horas: 24,
  pqr_plazo_habiles: 15,
  pqr_recurso_plazo_habiles: 15,
  ventana_horaria: null,
  evidencias_requeridas: ["foto"],
  receptores_permitidos: ["DESTINATARIO"],
  firma_delegada_permitida: false,
  recaudo_permitido: false,
  evento_facturable: "ENTREGADO",
  flete_por_envio: null,
  controles_calidad: null,
};
const OPCIONES = {
  defecto: REGLAS,
  esquema: {},
  receptores: [{ codigo: "DESTINATARIO", nombre: "Destinatario" }],
  estados_facturables: ["ENTREGADO"],
  tipos_multa: ["FIJO_POR_ENVIO"],
  plantillas_formato: ["LUCG_ESTANDAR"],
  modalidades: ["SERVICIO_PROPIO", "SUBCONTRATISTA"],
  umbrales_calidad: {},
};
const base = { cuenta_id: "c1", reglas: REGLAS, formato_reporte: { plantilla: "LUCG_ESTANDAR" }, modalidad_legal: "SERVICIO_PROPIO", operador_responsable: null };
const CERRADO = { ...base, id: "k1", vigente_desde: "2026-01-01", vigente_hasta: "2026-06-30", estado: "CERRADO" };
const VIGENTE = { ...base, id: "k2", vigente_desde: "2026-07-01", vigente_hasta: null, estado: "VIGENTE" };
const PROGRAMADO = { ...base, id: "k3", vigente_desde: "2027-03-01", vigente_hasta: null, estado: "PROGRAMADO" };

function responder(contratos: unknown[]) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas/{cuenta_id}/contratos") return { data: contratos };
    if (ruta === "/api/v1/cuentas/contratos/opciones") return { data: OPCIONES };
    return { data: {} };
  });
}

async function llenarYGuardar(desde: string) {
  await userEvent.type(screen.getByLabelText("Vigente desde"), desde);
  await userEvent.click(screen.getByRole("combobox", { name: "Modalidad legal" }));
  await userEvent.click(await screen.findByRole("option", { name: "Servicio propio" }));
  await userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Contratos de la cuenta", () => {
  it("lista vigencias con insignias de texto; solo los programados tienen «Editar» y nadie «Borrar»", async () => {
    responder([PROGRAMADO, VIGENTE, CERRADO]);
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    expect((await screen.findAllByText("Vigente")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Programado").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Cerrado").length).toBeGreaterThan(0);
    expect(screen.getAllByText("1 ene 2026").length).toBeGreaterThan(0);
    expect(screen.getAllByText("30 jun 2026").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin fecha de cierre").length).toBeGreaterThan(0);
    // La tabla y las tarjetas móviles se renderizan juntas en jsdom: cada fila aparece dos veces.
    expect(screen.getAllByRole("button", { name: "Editar contrato desde 1 mar 2027" })).toHaveLength(2);
    expect(screen.queryByRole("button", { name: /Editar contrato desde 1 jul 2026/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /borrar|eliminar/i })).not.toBeInTheDocument();
  });

  it("sin contratos muestra el vacío con instrucción", async () => {
    responder([]);
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    expect(await screen.findByText("Esta cuenta aún no tiene contrato. Crea el primero con “Nuevo contrato”.")).toBeInTheDocument();
  });

  it("un error de carga ofrece reintentar", async () => {
    GET.mockResolvedValue({ error: { title: "X" }, response: { status: 500 } });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("un 403 muestra «Sin permiso»", async () => {
    GET.mockResolvedValue({ error: { title: "PERMISO" }, response: { status: 403 } });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión deshabilita «Nuevo contrato» y «Editar»", async () => {
    responder([PROGRAMADO]);
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    await screen.findAllByText("Programado");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByRole("button", { name: "Nuevo contrato" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: /Editar contrato desde/ })) expect(b).toBeDisabled();
  });

  it("con contrato vigente pide confirmar el cierre antes de enviar, con la misma Idempotency-Key", async () => {
    responder([VIGENTE]);
    POST.mockResolvedValue({ data: PROGRAMADO });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    await screen.findAllByText("Vigente");
    await waitFor(() => expect(screen.getByRole("button", { name: "Nuevo contrato" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Nuevo contrato" }));
    await llenarYGuardar("2027-01-15");
    expect(POST).not.toHaveBeenCalled();
    expect(
      await screen.findByText(
        "El contrato vigente se cerrará el 14 ene 2027 y el nuevo regirá desde el 15 ene 2027. Los envíos que ya llegaron conservan su fecha límite.",
      ),
    ).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Programar contrato" }));
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
    const [ruta, opciones] = POST.mock.calls[0] as [string, { params: { header: Record<string, string> }; body: { vigente_desde: string } }];
    expect(ruta).toBe("/api/v1/cuentas/{cuenta_id}/contratos");
    expect(opciones.body.vigente_desde).toBe("2027-01-15");
    expect(opciones.params.header["Idempotency-Key"]).toMatch(/[0-9a-f-]{36}/);
    expect(await screen.findByText("Contrato programado.")).toBeInTheDocument();
  });

  it("un contrato nuevo parte de las reglas del abierto y solo cambia lo que se toca (D-07)", async () => {
    const PROPIAS = { ...REGLAS, intentos_max: 5, plazo_dias: 2, semaforo_amarillo_horas: 12 };
    const SUB = { razon_social: "Operador S.A.S.", nit: "900123456" };
    responder([{ ...VIGENTE, reglas: PROPIAS, modalidad_legal: "SUBCONTRATISTA", operador_responsable: SUB }]);
    POST.mockResolvedValue({ data: PROGRAMADO });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    await screen.findAllByText("Vigente");
    await waitFor(() => expect(screen.getByRole("button", { name: "Nuevo contrato" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Nuevo contrato" }));
    expect(screen.getByLabelText("Vigente desde")).toHaveValue("");
    expect(screen.getByLabelText("Intentos máximos")).toHaveValue(5);
    const plazo = screen.getByLabelText("Plazo en días");
    expect(plazo).toHaveValue(2);
    await userEvent.clear(plazo);
    await userEvent.type(plazo, "3");
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-15");
    await userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
    await userEvent.click(await screen.findByRole("button", { name: "Programar contrato" }));
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
    const { body } = (POST.mock.calls[0] as [string, { body: Record<string, unknown> }])[1];
    expect(body.reglas).toEqual({ ...PROPIAS, plazo_dias: 3 });
    expect(body.modalidad_legal).toBe("SUBCONTRATISTA");
    expect(body.operador_responsable).toEqual(SUB);
  });

  it("el primer contrato de una cuenta sin contrato se envía sin diálogo de cierre", async () => {
    responder([]);
    POST.mockResolvedValue({ data: VIGENTE });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    await screen.findByText("Sin contratos");
    await waitFor(() => expect(screen.getByRole("button", { name: "Nuevo contrato" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Nuevo contrato" }));
    await llenarYGuardar("2026-12-09");
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
    expect(screen.queryByText(/El contrato vigente se cerrará/)).not.toBeInTheDocument();
  });

  it("CONTRATO_RETROACTIVO se muestra junto a «Vigente desde»", async () => {
    responder([]);
    POST.mockResolvedValue({
      error: { title: "CONTRATO_RETROACTIVO", detail: "El contrato no puede empezar en el pasado" },
      response: { status: 422 },
    });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    await screen.findByText("Sin contratos");
    await waitFor(() => expect(screen.getByRole("button", { name: "Nuevo contrato" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Nuevo contrato" }));
    await llenarYGuardar("2020-01-01");
    await waitFor(() =>
      expect(screen.getByLabelText("Vigente desde")).toHaveAccessibleDescription("El contrato no puede empezar en el pasado"),
    );
  });

  it("editar un programado envía un PATCH solo con lo cambiado", async () => {
    responder([VIGENTE, PROGRAMADO]);
    PATCH.mockResolvedValue({ data: PROGRAMADO });
    renderConConsulta(<ContratosCuenta cuentaId="c1" />);
    const editar = await screen.findAllByRole("button", { name: "Editar contrato desde 1 mar 2027" });
    await waitFor(() => expect(editar[0]).toBeEnabled());
    await userEvent.click(editar[0]!);
    const intentos = screen.getByLabelText("Intentos máximos");
    await userEvent.clear(intentos);
    await userEvent.type(intentos, "4");
    await userEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
    await waitFor(() => expect(PATCH).toHaveBeenCalledTimes(1));
    const [ruta, opciones] = PATCH.mock.calls[0] as [string, { params: { path: { contrato_id: string } }; body: Record<string, unknown> }];
    expect(ruta).toBe("/api/v1/cuentas/{cuenta_id}/contratos/{contrato_id}");
    expect(opciones.params.path.contrato_id).toBe("k3");
    expect(Object.keys(opciones.body)).toEqual(["reglas"]);
    expect(await screen.findByText("Contrato actualizado.")).toBeInTheDocument();
  });

  describe("reporte diario (D-07, D-19)", () => {
    const ENCIENDE = "Desde el 15 ene 2027 la cuenta recibe el reporte diario por correo.";
    const APAGA = "Desde el 15 ene 2027 la cuenta deja de recibir el reporte diario.";
    const CIERRE =
      "El contrato vigente se cerrará el 14 ene 2027 y el nuevo regirá desde el 15 ene 2027. Los envíos que ya llegaron conservan su fecha límite.";
    const conReporte = (envio_diario: boolean) => ({ plantilla: "LUCG_ESTANDAR", envio_diario });

    async function abrirNuevo() {
      await waitFor(() => expect(screen.getByRole("button", { name: "Nuevo contrato" })).toBeEnabled());
      await userEvent.click(screen.getByRole("button", { name: "Nuevo contrato" }));
    }

    it.each([
      ["enciende", false, true, `${CIERRE} ${ENCIENDE}`],
      ["apaga", true, false, `${CIERRE} ${APAGA}`],
      ["deja encendido", true, true, CIERRE],
      ["deja apagado", false, false, CIERRE],
    ])("al programar uno que %s el reporte, el diálogo lo dice solo si cambia", async (_, antes, despues, cuerpo) => {
      responder([{ ...VIGENTE, formato_reporte: conReporte(antes) }]);
      POST.mockResolvedValue({ data: PROGRAMADO });
      renderConConsulta(<ContratosCuenta cuentaId="c1" />);
      await screen.findAllByText("Vigente");
      await abrirNuevo();
      if (antes !== despues) await userEvent.click(screen.getByRole("checkbox", { name: "Enviar el reporte diario por correo" }));
      await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-15");
      await userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
      expect(await screen.findByRole("alertdialog")).toHaveAccessibleDescription(cuerpo);
      await userEvent.click(screen.getByRole("button", { name: "Programar contrato" }));
      await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
      const { body } = (POST.mock.calls[0] as [string, { body: { formato_reporte: unknown } }])[1];
      expect(body.formato_reporte).toEqual(conReporte(despues));
    });

    it("el primer contrato con el reporte encendido se guarda sin diálogo", async () => {
      responder([]);
      POST.mockResolvedValue({ data: VIGENTE });
      renderConConsulta(<ContratosCuenta cuentaId="c1" />);
      await screen.findByText("Sin contratos");
      await abrirNuevo();
      await userEvent.click(screen.getByRole("checkbox", { name: "Enviar el reporte diario por correo" }));
      await llenarYGuardar("2027-01-15");
      await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    });

    it("editar un programado que lo enciende se guarda sin diálogo", async () => {
      responder([VIGENTE, PROGRAMADO]);
      PATCH.mockResolvedValue({ data: PROGRAMADO });
      renderConConsulta(<ContratosCuenta cuentaId="c1" />);
      const editar = await screen.findAllByRole("button", { name: "Editar contrato desde 1 mar 2027" });
      await waitFor(() => expect(editar[0]).toBeEnabled());
      await userEvent.click(editar[0]!);
      await userEvent.click(screen.getByRole("checkbox", { name: "Enviar el reporte diario por correo" }));
      await userEvent.click(screen.getByRole("button", { name: "Guardar cambios" }));
      await waitFor(() => expect(PATCH).toHaveBeenCalledTimes(1));
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
      expect((PATCH.mock.calls[0] as [string, { body: unknown }])[1].body).toEqual({ formato_reporte: conReporte(true) });
    });

    it("la tabla dice «Sí» o «No»; un contrato sin la clave dice «No»", async () => {
      responder([{ ...VIGENTE, formato_reporte: conReporte(true) }, CERRADO]);
      renderConConsulta(<ContratosCuenta cuentaId="c1" />);
      await screen.findAllByText("Vigente");
      const tabla = screen.getByRole("table", { name: "Contratos de la cuenta" });
      const [titulos, ...filas] = within(tabla).getAllByRole("row");
      const columna = within(titulos!)
        .getAllByRole("columnheader")
        .findIndex((c) => c.textContent === "Reporte diario");
      expect(columna).toBeGreaterThanOrEqual(0);
      expect(filas.map((f) => within(f).getAllByRole("cell")[columna]?.textContent)).toEqual(["Sí", "No"]);
    });
  });
});
