import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { hoyEnBogota } from "../lib/formato";
import { renderConConsulta } from "../lib/prueba";
import type { DiferenciaCruce } from "../lib/textosCruce";
import { DialogoAnotarCausa, DialogoCorregirCausa, DialogoErrorCorregido, DialogoInicioCruce } from "./DialogosCruce";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const CAUSAS = [
  { codigo: "ARCHIVO_TARDIO", nombre: "Archivo cargado tarde" },
  { codigo: "ERROR_PLATAFORMA", nombre: "Error de la plataforma" },
];

const DIFERENCIA: DiferenciaCruce = {
  guia: "IM-001",
  envio_id: "e1",
  concepto: "ENTREGAS",
  situacion: "APP_SIN_ARCHIVO",
  archivo: [],
  plataforma: [],
  causa: null,
  acciones_permitidas: ["ANOTAR_CAUSA"],
};

const ANOTADA: DiferenciaCruce = {
  ...DIFERENCIA,
  causa: {
    id: "c1",
    codigo: "ARCHIVO_TARDIO",
    nombre: "Archivo cargado tarde",
    nota: "El archivo llegó al otro día",
    autor: "Coordinación",
    registrada_en: "2027-01-13T10:00:00Z",
  },
  acciones_permitidas: ["CORREGIR_CAUSA"],
};

const ok = (data: unknown) => ({ data, response: new Response() });
const rechazo = (title: string, status = 409, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...extra },
  response: new Response(null, { status }),
});

const claves = () => POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
const cuerpo = (i = 0) => POST.mock.calls[i]![1].body;

let alCerrar = vi.fn();
let alHecho = vi.fn();

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockResolvedValue(ok(CAUSAS));
  alCerrar = vi.fn();
  alHecho = vi.fn();
  act(() => onlineManager.setOnline(true));
});

afterEach(() => act(() => onlineManager.setOnline(true)));

const dialogo = () => screen.getByRole("dialog");
const tocar = (nombre: string) => userEvent.click(within(dialogo()).getByRole("button", { name: nombre }));
const escribir = (etiqueta: string, texto: string) => userEvent.type(within(dialogo()).getByLabelText(etiqueta), texto);

async function elegirCausa(nombre: string) {
  await userEvent.click(within(dialogo()).getByRole("combobox", { name: "Causa" }));
  await userEvent.click(await screen.findByRole("option", { name: nombre }));
}

const comunes = () => ({ cuenta: "cta", alCerrar, alHecho });
const anotarUna = () => (
  <DialogoAnotarCausa {...comunes()} dia="2027-01-12" medicionId="m1" diferencia={DIFERENCIA} />
);

describe("DialogoAnotarCausa", () => {
  it("nombra la guía y su situación", () => {
    renderConConsulta(anotarUna());
    expect(dialogo()).toHaveAccessibleName("Anotar causa");
    expect(dialogo()).toHaveAccessibleDescription("Guía IM-001: Entregada en la app y sin entrega en el archivo.");
  });

  it("enviar vacío muestra cada falta, lleva el foco a la primera y no llama a la API", async () => {
    renderConConsulta(anotarUna());
    await tocar("Guardar causa");
    expect(within(dialogo()).getByText("Elige la causa.")).toBeInTheDocument();
    expect(within(dialogo()).getByText("Escribe al menos 10 caracteres.")).toBeInTheDocument();
    expect(within(dialogo()).getByRole("combobox", { name: "Causa" })).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
  });

  it("con la causa elegida, el foco va a la nota; solo espacios no cuentan", async () => {
    renderConConsulta(anotarUna());
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "          ");
    await tocar("Guardar causa");
    expect(within(dialogo()).getByLabelText("Qué pasó")).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
  });

  it("manda la causa, la nota sin espacios de sobra, la medición y la diferencia", async () => {
    POST.mockResolvedValue(ok({ medicion_id: "m1", lote_id: null, cantidad: 1 }));
    renderConConsulta(anotarUna());
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "  El archivo llegó tarde  ");
    await tocar("Guardar causa");
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/cruce/dias/{dia}/causas");
    expect(POST.mock.calls[0]![1].params).toMatchObject({ path: { dia: "2027-01-12" }, query: { cuenta_id: "cta" } });
    expect(cuerpo()).toEqual({
      medicion_id: "m1",
      causa: "ARCHIVO_TARDIO",
      nota: "El archivo llegó tarde",
      diferencia: { guia: "IM-001", concepto: "ENTREGAS", situacion: "APP_SIN_ARCHIVO" },
    });
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Causa anotada en 1 diferencia."));
  });

  it("a varias: dice cuántas y manda el filtro", async () => {
    POST.mockResolvedValue(ok({ medicion_id: "m1", lote_id: "l1", cantidad: 12 }));
    renderConConsulta(
      <DialogoAnotarCausa
        {...comunes()}
        dia="2027-01-12"
        medicionId="m1"
        lote={{ cantidad: 12, situacion: "APP_SIN_ARCHIVO" }}
      />,
    );
    expect(dialogo()).toHaveAccessibleDescription("Se anota la misma causa en 12 diferencias sin causa.");
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "El archivo llegó tarde");
    await tocar("Guardar causa");
    expect(cuerpo()).toMatchObject({ filtro: { situacion: "APP_SIN_ARCHIVO" } });
    expect(cuerpo()).not.toHaveProperty("diferencia");
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Causa anotada en 12 diferencias."));
  });

  it("conserva la medición que se veía al abrir", async () => {
    POST.mockResolvedValue(rechazo("DIA_MEDIDO_DE_NUEVO"));
    let medirDeNuevo: (medicionId: string) => void = () => undefined;
    function Pantalla() {
      const [medicionId, setMedicionId] = useState("m1");
      medirDeNuevo = setMedicionId;
      return <DialogoAnotarCausa {...comunes()} dia="2027-01-12" medicionId={medicionId} diferencia={DIFERENCIA} />;
    }
    renderConConsulta(<Pantalla />);
    act(() => medirDeNuevo("m2"));
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "El archivo llegó tarde");
    await tocar("Guardar causa");
    expect(cuerpo().medicion_id).toBe("m1");
  });

  it("«Error de la plataforma» muestra el aviso antes del botón", async () => {
    renderConConsulta(anotarUna());
    const aviso = "Con esta causa el día no suma y los días vuelven a empezar cuando se corrija.";
    await elegirCausa("Archivo cargado tarde");
    expect(screen.queryByText(aviso)).not.toBeInTheDocument();
    await elegirCausa("Error de la plataforma");
    const boton = within(dialogo()).getByRole("button", { name: "Guardar causa" });
    expect(screen.getByText(aviso).compareDocumentPosition(boton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("la nota tiene tope, pide no escribir datos personales y queda dentro de su campo", () => {
    renderConConsulta(anotarUna());
    const nota = within(dialogo()).getByLabelText("Qué pasó");
    expect(nota.tagName).toBe("TEXTAREA");
    expect(nota).toHaveAttribute("maxlength", "1000");
    expect(nota).toHaveAccessibleDescription("Escribe al menos 10 caracteres. Sin nombres ni datos personales.");
  });

  it("un fallo de red conserva la nota y el reintento usa la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    POST.mockResolvedValueOnce(ok({ medicion_id: "m1", lote_id: null, cantidad: 1 }));
    renderConConsulta(anotarUna());
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "El archivo llegó tarde");
    await tocar("Guardar causa");
    expect(
      await screen.findByText("No pudimos guardar la causa. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(within(dialogo()).getByLabelText("Qué pasó")).toHaveValue("El archivo llegó tarde");
    expect(alHecho).not.toHaveBeenCalled();
    await tocar("Guardar causa");
    expect(claves()[1]).toBe(claves()[0]);
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
  });

  it("mientras responde queda ocupado y no se envía dos veces", async () => {
    POST.mockReturnValue(new Promise(() => {}));
    renderConConsulta(anotarUna());
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "El archivo llegó tarde");
    const boton = within(dialogo()).getByRole("button", { name: "Guardar causa" });
    await userEvent.dblClick(boton);
    expect(boton).toBeDisabled();
    expect(POST).toHaveBeenCalledTimes(1);
  });

  it.each([
    [
      "DIA_MEDIDO_DE_NUEVO",
      "Este día se midió otra vez mientras lo revisabas y no se anotó nada. Revisa las diferencias e inténtalo de nuevo.",
    ],
    ["CAUSA_YA_ANOTADA", "Otra persona ya anotó la causa de esta diferencia."],
  ])("%s: avisa, no deja repetir y al cerrar entrega el aviso a la pantalla", async (codigo, texto) => {
    POST.mockResolvedValue(rechazo(codigo));
    const { cliente } = renderConConsulta(anotarUna());
    const invalidar = vi.spyOn(cliente, "invalidateQueries");
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "El archivo llegó tarde");
    await tocar("Guardar causa");
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(invalidar).toHaveBeenCalledWith({ queryKey: ["cruce"] });
    expect(within(dialogo()).getByRole("button", { name: "Guardar causa" })).toBeDisabled();
    expect(within(dialogo()).getByLabelText("Qué pasó")).toHaveValue("El archivo llegó tarde");
    await tocar("Volver");
    expect(alCerrar).toHaveBeenCalledWith(texto);
    expect(alHecho).not.toHaveBeenCalled();
  });

  it("volver sin rechazo no entrega aviso", async () => {
    renderConConsulta(anotarUna());
    await tocar("Volver");
    expect(alCerrar).toHaveBeenCalledWith(undefined);
  });

  it("CAUSA_INVALIDA cae en el campo de la causa y se quita al cambiarla", async () => {
    POST.mockResolvedValue(rechazo("CAUSA_INVALIDA", 422, { detail: "Elige", extra: { campo: "causa" } }));
    renderConConsulta(anotarUna());
    await elegirCausa("Archivo cargado tarde");
    await escribir("Qué pasó", "El archivo llegó tarde");
    await tocar("Guardar causa");
    const causa = within(dialogo()).getByRole("combobox", { name: "Causa" });
    await waitFor(() => expect(causa).toHaveAccessibleDescription("Elige la causa."));
    await elegirCausa("Error de la plataforma");
    await waitFor(() => expect(causa).not.toHaveAccessibleDescription());
  });

  it("si las causas no cargan, lo dice y deja reintentar", async () => {
    GET.mockResolvedValue(rechazo("ERROR_API", 500));
    renderConConsulta(anotarUna());
    expect(await screen.findByText(/No pudimos cargar las causas/)).toBeInTheDocument();
    expect(within(dialogo()).getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("sin conexión deshabilita guardar y lo explica", () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(anotarUna());
    expect(within(dialogo()).getByRole("button", { name: "Guardar causa" })).toBeDisabled();
  });
});

describe("DialogoCorregirCausa", () => {
  const corregir = () => <DialogoCorregirCausa {...comunes()} diferencia={ANOTADA} />;

  it("parte de los valores actuales y pide el motivo", async () => {
    renderConConsulta(corregir());
    expect(dialogo()).toHaveAccessibleName("Corregir causa");
    expect(dialogo()).toHaveAccessibleDescription("La causa anterior queda en el historial.");
    expect(within(dialogo()).getByLabelText("Qué pasó")).toHaveValue("El archivo llegó al otro día");
    await waitFor(() =>
      expect(within(dialogo()).getByRole("combobox", { name: "Causa" })).toHaveTextContent("Archivo cargado tarde"),
    );
    await tocar("Guardar corrección");
    expect(within(dialogo()).getByLabelText("Motivo de la corrección")).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
  });

  it("manda la corrección sobre la causa vigente", async () => {
    POST.mockResolvedValue(ok({ id: "c2" }));
    renderConConsulta(corregir());
    await elegirCausa("Error de la plataforma");
    expect(screen.getByText(/Con esta causa el día no suma/)).toBeInTheDocument();
    await escribir("Motivo de la corrección", "Se revisó con bodega");
    await tocar("Guardar corrección");
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/cruce/causas/{causa_id}/correccion");
    expect(POST.mock.calls[0]![1].params.path).toEqual({ causa_id: "c1" });
    expect(cuerpo()).toEqual({
      causa: "ERROR_PLATAFORMA",
      nota: "El archivo llegó al otro día",
      motivo: "Se revisó con bodega",
    });
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Causa corregida."));
  });

  it("un fallo conserva lo escrito y repite la clave", async () => {
    POST.mockRejectedValue(new TypeError("Failed to fetch"));
    renderConConsulta(corregir());
    await escribir("Motivo de la corrección", "Se revisó con bodega");
    await waitFor(() =>
      expect(within(dialogo()).getByRole("combobox", { name: "Causa" })).toHaveTextContent("Archivo cargado tarde"),
    );
    await tocar("Guardar corrección");
    expect(await screen.findByText(/No pudimos guardar la corrección/)).toBeInTheDocument();
    await tocar("Guardar corrección");
    expect(claves()[1]).toBe(claves()[0]);
    expect(within(dialogo()).getByLabelText("Motivo de la corrección")).toHaveValue("Se revisó con bodega");
  });
});

describe("DialogoErrorCorregido", () => {
  const marcar = () => <DialogoErrorCorregido {...comunes()} dia="2027-01-13" />;

  it("pide qué se corrigió y lo manda", async () => {
    POST.mockResolvedValue(ok({ id: "x", dia: "2027-01-13" }));
    renderConConsulta(marcar());
    expect(dialogo()).toHaveAccessibleName("Marcar error corregido");
    expect(dialogo()).toHaveAccessibleDescription(
      "Los días seguidos vuelven a empezar el día siguiente a la corrección.",
    );
    await tocar("Marcar corregido");
    expect(within(dialogo()).getByLabelText("Qué se corrigió")).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
    await escribir("Qué se corrigió", "Se publicó el arreglo");
    await tocar("Marcar corregido");
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/cruce/dias/{dia}/error-corregido");
    expect(cuerpo()).toEqual({ nota: "Se publicó el arreglo" });
    await waitFor(() =>
      expect(alHecho).toHaveBeenCalledWith("Error marcado como corregido. Los días vuelven a empezar."),
    );
  });
});

describe("DialogoInicioCruce", () => {
  it("registrar: la fecha empieza vacía, no pide motivo y entrega el éxito", async () => {
    POST.mockResolvedValue(ok({ id: "i", dia: "2027-01-12" }));
    renderConConsulta(<DialogoInicioCruce {...comunes()} accion="REGISTRAR_INICIO" inicio={null} />);
    expect(dialogo()).toHaveAccessibleName("Registrar inicio");
    const dia = within(dialogo()).getByLabelText("Primer día");
    expect(dia).toHaveValue("");
    expect(dia).toHaveAttribute("max", hoyEnBogota());
    expect(within(dialogo()).queryByLabelText("Motivo")).not.toBeInTheDocument();
    await tocar("Registrar inicio");
    expect(within(dialogo()).getByText("Elige el primer día.")).toBeInTheDocument();
    expect(dia).toHaveFocus();
    await userEvent.type(dia, "2026-01-12");
    await tocar("Registrar inicio");
    expect(cuerpo()).toEqual({ dia: "2026-01-12" });
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Los diez días empiezan el 12 ene 2027."));
  });

  it("una fecha futura no viaja", async () => {
    renderConConsulta(<DialogoInicioCruce {...comunes()} accion="REGISTRAR_INICIO" inicio={null} />);
    await userEvent.type(within(dialogo()).getByLabelText("Primer día"), "2999-01-01");
    await tocar("Registrar inicio");
    expect(within(dialogo()).getByText("La fecha no puede ser posterior a hoy.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("cambiar: parte del inicio actual y pide motivo", async () => {
    POST.mockResolvedValue(ok({ id: "i", dia: "2026-01-12" }));
    renderConConsulta(<DialogoInicioCruce {...comunes()} accion="CAMBIAR_INICIO" inicio="2026-01-12" />);
    expect(dialogo()).toHaveAccessibleName("Cambiar inicio");
    expect(within(dialogo()).getByLabelText("Primer día")).toHaveValue("2026-01-12");
    await tocar("Cambiar inicio");
    expect(within(dialogo()).getByLabelText("Motivo")).toHaveFocus();
    await escribir("Motivo", "Faltaba un repartidor");
    await tocar("Cambiar inicio");
    expect(cuerpo()).toEqual({ dia: "2026-01-12", motivo: "Faltaba un repartidor" });
  });

  it("un rechazo de la fecha cae en su campo", async () => {
    POST.mockResolvedValue(rechazo("FECHA_ANTERIOR", 422, { detail: "x", extra: { campo: "dia" } }));
    renderConConsulta(<DialogoInicioCruce {...comunes()} accion="REGISTRAR_INICIO" inicio={null} />);
    const dia = within(dialogo()).getByLabelText("Primer día");
    await userEvent.type(dia, "2020-01-01");
    await tocar("Registrar inicio");
    await waitFor(() => expect(dia).toHaveAccessibleDescription("La fecha es anterior a la permitida."));
  });

  it("saltarse un error de la plataforma cae en la fecha", async () => {
    POST.mockResolvedValue(rechazo("INICIO_SALTA_ERROR", 409, { detail: "x", extra: { campo: "dia" } }));
    renderConConsulta(<DialogoInicioCruce {...comunes()} accion="CAMBIAR_INICIO" inicio="2026-01-12" />);
    await escribir("Motivo", "Faltaba un repartidor");
    await tocar("Cambiar inicio");
    const dia = within(dialogo()).getByLabelText("Primer día");
    await waitFor(() => expect(dia).toHaveAccessibleDescription(/Elige un día posterior a su corrección/));
  });

  it("MOTIVO_REQUERIDO sin campo de motivo se dice sobre los botones", async () => {
    POST.mockResolvedValue(rechazo("MOTIVO_REQUERIDO", 422, { detail: "x", extra: { campo: "motivo" } }));
    renderConConsulta(<DialogoInicioCruce {...comunes()} accion="REGISTRAR_INICIO" inicio={null} />);
    await userEvent.type(within(dialogo()).getByLabelText("Primer día"), "2026-01-12");
    await tocar("Registrar inicio");
    expect(await screen.findByText("Escribe el motivo del cambio.")).toBeInTheDocument();
  });
});
