import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import type { AccionDevolucion } from "../lib/consultas";
import {
  BotonesDevolucion,
  DialogoAbrirLote,
  DialogoCancelarDevolucion,
  DialogoDevolver,
  DialogoSalidaLote,
} from "./DialogosDevolucion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const ENVIO = { envio_id: "e1", guia: "LUCG-0001" };
const DERIVADO = { motivo: "Rechazado", motivo_crc: "Rehusado", texto: "Rechazado · CRC: Rehusado" };
const MOTIVOS = [
  { codigo: "DANADO", nombre: "Bulto dañado", exige_observacion: false },
  { codigo: "OTRO", nombre: "Otro motivo", exige_observacion: true },
];

function propuesta(extra: Record<string, unknown> = {}) {
  return {
    envio_id: "e1",
    guia: "LUCG-0001",
    cuenta: "IMILE",
    total_bultos: 2,
    bultos_que_entran: [{ bulto_id: "b1" }],
    bultos_que_no: [{ bulto_id: "b2" }],
    motivo_derivado: DERIVADO,
    motivos: MOTIVOS,
    lote: null,
    ...extra,
  };
}

const OK = { data: { id: "l9", numero: 9 }, response: new Response() };
const rechazo = (title: string, status = 409, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...extra },
  response: new Response(null, { status }),
});

let respuestaPropuesta: () => unknown;
let respuestaCuentas: () => unknown;

const claves = () => POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
const cuerpos = () => POST.mock.calls.map((c) => c[1].body);
const dialogo = () => screen.getByRole("dialog");
const boton = (nombre: string) => within(dialogo()).getByRole("button", { name: nombre });

async function elegir(etiqueta: string, opcion: string) {
  await userEvent.click(within(dialogo()).getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  respuestaPropuesta = () => ({ data: propuesta() });
  respuestaCuentas = () => ({ data: [{ id: "c1", nombre: "IMILE", envios_por_devolver: 24 }] });
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/devoluciones/envios/{envio_id}/propuesta") return respuestaPropuesta();
    if (ruta === "/api/v1/devoluciones/cuentas") return respuestaCuentas();
    return { data: {} };
  });
});

afterEach(() => act(() => onlineManager.setOnline(true)));

describe("DialogoDevolver", () => {
  const abrir = (alDevuelto = vi.fn()) => {
    renderConConsulta(<DialogoDevolver envio={ENVIO} alCerrar={vi.fn()} alDevuelto={alDevuelto} />);
    return alDevuelto;
  };

  it("con motivo derivado lo muestra de solo lectura y dice cuántos bultos entran, sin casillas (D-03, D-04)", async () => {
    POST.mockResolvedValue(OK);
    const alDevuelto = abrir();
    const campo = await screen.findByLabelText("Motivo");
    expect(campo).toHaveValue("Rechazado · CRC: Rehusado");
    expect(campo).toHaveAttribute("readonly");
    expect(within(dialogo()).getByText("Sale del último intento fallido.")).toBeInTheDocument();
    expect(within(dialogo()).getByText(/queda por devolver a IMILE/)).toBeInTheDocument();
    expect(within(dialogo()).getByText("Se devuelve 1 de 2 bultos: los que están en bodega.")).toBeInTheDocument();
    expect(within(dialogo()).queryByRole("checkbox")).not.toBeInTheDocument();
    expect(within(dialogo()).queryByRole("combobox")).not.toBeInTheDocument();
    await userEvent.click(boton("Devolver envío"));
    expect(cuerpos()).toEqual([{}]);
    expect(POST.mock.calls[0]![1].params.path).toEqual({ envio_id: "e1" });
    expect(alDevuelto).toHaveBeenCalledWith("El envío LUCG-0001 quedó por devolver.");
  });

  it("sin intento fallido el motivo es obligatorio y sale del catálogo de la propuesta", async () => {
    respuestaPropuesta = () => ({ data: propuesta({ motivo_derivado: null }) });
    POST.mockResolvedValue(OK);
    abrir();
    await screen.findByRole("combobox", { name: "Motivo" });
    await userEvent.click(boton("Devolver envío"));
    expect(within(dialogo()).getByText("Elige el motivo de la devolución.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    await elegir("Motivo", "Bulto dañado");
    await userEvent.click(boton("Devolver envío"));
    expect(cuerpos()).toEqual([{ motivo_codigo: "DANADO" }]);
  });

  it("OTRO sin observación: el error sale junto al campo y no se envía", async () => {
    respuestaPropuesta = () => ({ data: propuesta({ motivo_derivado: null }) });
    POST.mockResolvedValue(OK);
    abrir();
    await screen.findByRole("combobox", { name: "Motivo" });
    await elegir("Motivo", "Otro motivo");
    await userEvent.click(boton("Devolver envío"));
    expect(within(dialogo()).getByLabelText("Observación")).toHaveAttribute("aria-invalid", "true");
    expect(within(dialogo()).getByText("Este motivo exige una observación.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    await userEvent.type(within(dialogo()).getByLabelText("Observación"), "Caja abierta");
    await userEvent.click(boton("Devolver envío"));
    expect(cuerpos()).toEqual([{ motivo_codigo: "OTRO", observacion: "Caja abierta" }]);
  });

  it("si la API exige observación, su rechazo sale junto al campo", async () => {
    POST.mockResolvedValue(rechazo("OBSERVACION_REQUERIDA", 422));
    abrir();
    await screen.findByLabelText("Motivo");
    await userEvent.click(boton("Devolver envío"));
    expect(await within(dialogo()).findByText("Este motivo exige una observación.")).toBeInTheDocument();
    expect(within(dialogo()).getByLabelText("Observación")).toHaveAttribute("aria-invalid", "true");
    expect(within(dialogo()).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("si el motivo pasa a ser derivado con el diálogo abierto, el reintento ya no manda el elegido (L-01)", async () => {
    respuestaPropuesta = () => ({ data: propuesta({ motivo_derivado: null }) });
    POST.mockImplementationOnce(async () => {
      respuestaPropuesta = () => ({ data: propuesta() });
      return rechazo("MOTIVO_INVALIDO", 422);
    }).mockResolvedValue(OK);
    const alDevuelto = abrir();
    await screen.findByRole("combobox", { name: "Motivo" });
    await elegir("Motivo", "Bulto dañado");
    await userEvent.click(boton("Devolver envío"));
    expect(await within(dialogo()).findByDisplayValue("Rechazado · CRC: Rehusado")).toBeInTheDocument();
    await waitFor(() => expect(boton("Devolver envío")).toBeEnabled());
    await userEvent.click(boton("Devolver envío"));
    await waitFor(() => expect(alDevuelto).toHaveBeenCalledOnce());
    expect(cuerpos()).toEqual([{ motivo_codigo: "DANADO" }, {}]);
  });

  it("la propuesta que falla muestra «Reintentar» y el botón de confirmar deshabilitado", async () => {
    respuestaPropuesta = () => rechazo("ERROR", 500);
    abrir();
    const aviso = await screen.findByRole("alert");
    expect(boton("Devolver envío")).toBeDisabled();
    respuestaPropuesta = () => ({ data: propuesta() });
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByLabelText("Motivo")).toBeInTheDocument();
    expect(boton("Devolver envío")).toBeEnabled();
  });

  it("reintentar tras un fallo de red usa la misma clave; cambiar un dato usa otra", async () => {
    POST.mockRejectedValue(new TypeError("Failed to fetch"));
    abrir();
    await screen.findByLabelText("Motivo");
    await userEvent.click(boton("Devolver envío"));
    expect(await within(dialogo()).findByRole("alert")).toHaveTextContent(/No pudimos devolver el envío/);
    await userEvent.click(boton("Devolver envío"));
    await userEvent.type(within(dialogo()).getByLabelText("Observación"), "Otra cosa");
    await userEvent.click(boton("Devolver envío"));
    const [primera, segunda, tercera] = claves();
    expect(segunda).toBe(primera);
    expect(tercera).not.toBe(primera);
  });

  it("cerrado no pide nada y el pie dice «Volver»", async () => {
    renderConConsulta(<DialogoDevolver envio={null} alCerrar={vi.fn()} alDevuelto={vi.fn()} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(GET).not.toHaveBeenCalled();
    abrir();
    expect(boton("Volver")).toBeInTheDocument();
    expect(within(dialogo()).queryByRole("button", { name: "Cancelar" })).not.toBeInTheDocument();
  });
});

describe("DialogoCancelarDevolucion (D-06)", () => {
  function Prueba({ alCancelada }: { alCancelada: (texto: string) => void }) {
    const [envio, setEnvio] = useState<typeof ENVIO | null>(ENVIO);
    return <DialogoCancelarDevolucion envio={envio} alCerrar={() => setEnvio(null)} alCancelada={alCancelada} />;
  }
  const confirmar = async () => {
    const d = screen.getByRole("alertdialog");
    await userEvent.type(within(d).getByLabelText("Motivo"), "La cuenta pidió entregar");
    await userEvent.click(within(d).getByRole("button", { name: "Cancelar devolución" }));
  };

  it("pide un motivo, dice de qué lote se quita y manda la cancelación", async () => {
    respuestaPropuesta = () => ({ data: propuesta({ lote: { id: "l3", numero: 3 } }) });
    POST.mockResolvedValue(OK);
    const alCancelada = vi.fn();
    renderConConsulta(<Prueba alCancelada={alCancelada} />);
    const d = screen.getByRole("alertdialog");
    expect(await within(d).findByText(/Se quita del lote N\.º 3\./)).toBeInTheDocument();
    expect(within(d).getByRole("button", { name: "Cancelar devolución" })).toBeDisabled();
    expect(within(d).getByRole("button", { name: "Volver" })).toBeInTheDocument();
    await confirmar();
    expect(cuerpos()).toEqual([{ motivo: "La cuenta pidió entregar" }]);
    expect(alCancelada).toHaveBeenCalledWith("La devolución del envío LUCG-0001 se canceló.");
  });

  it("sin lote abierto no nombra ninguno; un fallo de red se reintenta con la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValue(OK);
    const alCancelada = vi.fn();
    renderConConsulta(<Prueba alCancelada={alCancelada} />);
    expect(screen.queryByText(/Se quita del lote/)).not.toBeInTheDocument();
    await confirmar();
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cancelar la devolución/);
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(claves()[1]).toBe(claves()[0]);
    expect(alCancelada).toHaveBeenCalledOnce();
  });

  it("cancelar otra vez con el mismo motivo tras un éxito lleva otra clave (H-02)", async () => {
    POST.mockResolvedValue(OK);
    const alCancelada = vi.fn();
    function ConReapertura() {
      const [envio, setEnvio] = useState<typeof ENVIO | null>(ENVIO);
      return (
        <>
          <button onClick={() => setEnvio(ENVIO)}>abrir</button>
          <DialogoCancelarDevolucion envio={envio} alCerrar={() => setEnvio(null)} alCancelada={alCancelada} />
        </>
      );
    }
    renderConConsulta(<ConReapertura />);
    await confirmar();
    await waitFor(() => expect(alCancelada).toHaveBeenCalledTimes(1));
    await userEvent.click(screen.getByRole("button", { name: "abrir" }));
    await confirmar();
    await waitFor(() => expect(alCancelada).toHaveBeenCalledTimes(2));
    expect(cuerpos()[1]).toEqual(cuerpos()[0]);
    expect(claves()[1]).not.toBe(claves()[0]);
  });

  it("el motivo no pasa del tope, y si la API lo rechaza se dice por qué (M-02)", async () => {
    POST.mockResolvedValue(
      rechazo("VALIDACION", 422, { detail: [{ loc: ["body", "motivo"], msg: "Debe tener como máximo 500 caracteres." }] }),
    );
    renderConConsulta(<Prueba alCancelada={vi.fn()} />);
    expect(within(screen.getByRole("alertdialog")).getByLabelText("Motivo")).toHaveAttribute("maxlength", "500");
    await confirmar();
    expect(await screen.findByRole("alert")).toHaveTextContent("Debe tener como máximo 500 caracteres.");
  });
});

describe("BotonesDevolucion", () => {
  it("al pasar de «Devolver» a «Cancelar devolución» el botón conserva el foco (L-04)", async () => {
    function Fila() {
      const [accion, setAccion] = useState<AccionDevolucion>("DEVOLVER");
      return <BotonesDevolucion envio={ENVIO} acciones={[accion]} disabled={false} alElegir={() => setAccion("CANCELAR")} />;
    }
    renderConConsulta(<Fila />);
    await userEvent.click(screen.getByRole("button", { name: "Devolver LUCG-0001" }));
    expect(screen.getByRole("button", { name: "Cancelar devolución LUCG-0001" })).toHaveFocus();
  });
});

describe("DialogoAbrirLote", () => {
  function Ubicacion() {
    const l = useLocation();
    return <output data-testid="ubicacion">{l.pathname + l.search}</output>;
  }
  const abrir = (alCerrar = vi.fn()) =>
    renderConConsulta(
      <>
        <Ubicacion />
        <Routes>
          <Route path="*" element={<DialogoAbrirLote abierto alCerrar={alCerrar} />} />
        </Routes>
      </>,
      { ruta: "/consola/bodega/devoluciones?cuenta=c9" },
    );

  it("abre el lote de la cuenta elegida, con sus envíos por devolver, y navega a él", async () => {
    POST.mockResolvedValue(OK);
    abrir();
    expect(within(dialogo()).getByText("Un lote es de una sola cuenta.")).toBeInTheDocument();
    expect(boton("Abrir lote")).toBeDisabled();
    expect(boton("Volver")).toBeInTheDocument();
    await elegir("Cuenta", "IMILE · 24 envíos");
    await userEvent.type(within(dialogo()).getByLabelText("Referencia de devolución del aliado (opcional)"), " RT-1 ");
    await userEvent.click(boton("Abrir lote"));
    expect(cuerpos()).toEqual([{ cuenta_id: "c1", referencia_aliado: "RT-1" }]);
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/bodega/devoluciones/lotes/l9?cuenta=c9");
  });

  it("con un lote ya abierto avisa con el enlace al lote que manda la API", async () => {
    POST.mockResolvedValue(rechazo("LOTE_YA_ABIERTO", 409, { extra: { lote_id: "l4", numero: 4 } }));
    abrir();
    await elegir("Cuenta", "IMILE · 24 envíos");
    await userEvent.click(boton("Abrir lote"));
    expect(await within(dialogo()).findByRole("alert")).toHaveTextContent("Ya hay un lote abierto de esta cuenta.");
    expect(within(dialogo()).getByRole("link", { name: "Ir al lote abierto" })).toHaveAttribute(
      "href",
      "/consola/bodega/devoluciones/lotes/l4?cuenta=c9",
    );
  });

  it("sin cuentas con envíos por devolver lo dice", async () => {
    respuestaCuentas = () => ({ data: [] });
    abrir();
    expect(await within(dialogo()).findByText("Ninguna cuenta tiene envíos por devolver.")).toBeInTheDocument();
  });
});

describe("DialogoSalidaLote (D-09)", () => {
  const abrir = (estado: "CERRADO" | "LISTO_PARA_RECOGER" = "CERRADO", alRegistrada = vi.fn()) => {
    renderConConsulta(
      <DialogoSalidaLote lote={{ id: "l1", estado }} abierto alCerrar={vi.fn()} alRegistrada={alRegistrada} />,
    );
    return alRegistrada;
  };
  const HORA = "Hora de salida (hora de Bogotá)";

  it("no preselecciona; «LUCG lo envía» muestra los campos y manda la hora de Bogotá", async () => {
    POST.mockResolvedValue(OK);
    const alRegistrada = abrir();
    expect(within(dialogo()).getAllByRole("radio").every((r) => r.getAttribute("aria-checked") === "false")).toBe(true);
    expect(boton("Registrar salida")).toBeDisabled();
    expect(within(dialogo()).queryByLabelText(HORA)).not.toBeInTheDocument();
    expect(boton("Volver")).toBeInTheDocument();
    expect(
      within(dialogo()).getByText("Los bultos siguen en custodia de bodega hasta que se confirme el recibo."),
    ).toBeInTheDocument();
    await userEvent.click(within(dialogo()).getByRole("radio", { name: /LUCG lo envía/ }));
    expect((within(dialogo()).getByLabelText(HORA) as HTMLInputElement).value).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/);
    fireEvent.change(within(dialogo()).getByLabelText(HORA), { target: { value: "2026-12-24T09:30" } });
    await userEvent.type(within(dialogo()).getByLabelText("Transportador"), "Envíos del Golfo");
    await userEvent.type(within(dialogo()).getByLabelText("Placa"), "ABC123");
    expect(within(dialogo()).getByLabelText("Guía del transportador")).toBeInTheDocument();
    await userEvent.click(boton("Registrar salida"));
    expect(cuerpos()).toEqual([
      { modalidad: "LUCG_ENVIA", transportador: "Envíos del Golfo", placa: "ABC123", salida_en: "2026-12-24T09:30:00-05:00" },
    ]);
    expect(alRegistrada).toHaveBeenCalledOnce();
  });

  it("«La cuenta lo recoge» no pide nada: solo «Dejar listo para recoger»", async () => {
    POST.mockResolvedValue(OK);
    abrir();
    await userEvent.click(within(dialogo()).getByRole("radio", { name: /La cuenta lo recoge en bodega/ }));
    expect(within(dialogo()).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(dialogo()).queryByLabelText(HORA)).not.toBeInTheDocument();
    expect(within(dialogo()).queryByRole("button", { name: "Registrar salida" })).not.toBeInTheDocument();
    await userEvent.click(boton("Dejar listo para recoger"));
    expect(cuerpos()).toEqual([{ modalidad: "CUENTA_RECOGE" }]);
  });

  it("desde LISTO_PARA_RECOGER pide solo la hora, y el rechazo de la hora sale junto al campo", async () => {
    POST.mockResolvedValue(rechazo("HORA_SALIDA_INVALIDA", 422));
    abrir("LISTO_PARA_RECOGER");
    expect(within(dialogo()).queryByRole("radio")).not.toBeInTheDocument();
    expect(within(dialogo()).queryByLabelText("Transportador")).not.toBeInTheDocument();
    fireEvent.change(within(dialogo()).getByLabelText(HORA), { target: { value: "2026-12-24T10:00" } });
    await userEvent.click(boton("Registrar salida"));
    expect(cuerpos()).toEqual([{ modalidad: "CUENTA_RECOGE", salida_en: "2026-12-24T10:00:00-05:00" }]);
    expect(await within(dialogo()).findByText(/La hora de salida no es válida/)).toBeInTheDocument();
    expect(within(dialogo()).getByLabelText(HORA)).toHaveAttribute("aria-invalid", "true");
    expect(within(dialogo()).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("si el lote ya estaba listo, dejarlo listo otra vez dice que cambió en vez de callar (M-01)", async () => {
    POST.mockResolvedValue(rechazo("HORA_SALIDA_INVALIDA", 422));
    abrir();
    await userEvent.click(within(dialogo()).getByRole("radio", { name: /La cuenta lo recoge en bodega/ }));
    await userEvent.click(boton("Dejar listo para recoger"));
    expect(await within(dialogo()).findByRole("alert")).toHaveTextContent("El lote cambió y la salida no se registró.");
  });

  it("cambiar de modalidad quita el rechazo de la anterior", async () => {
    POST.mockResolvedValue(rechazo("HORA_SALIDA_INVALIDA", 422));
    abrir();
    await userEvent.click(within(dialogo()).getByRole("radio", { name: /LUCG lo envía/ }));
    await userEvent.click(boton("Registrar salida"));
    expect(await within(dialogo()).findByText(/La hora de salida no es válida/)).toBeInTheDocument();
    await userEvent.click(within(dialogo()).getByRole("radio", { name: /La cuenta lo recoge en bodega/ }));
    expect(within(dialogo()).queryByRole("alert")).not.toBeInTheDocument();
  });

  it("con la hora vacía no deja registrar", async () => {
    abrir("LISTO_PARA_RECOGER");
    fireEvent.change(within(dialogo()).getByLabelText(HORA), { target: { value: "" } });
    expect(boton("Registrar salida")).toBeDisabled();
  });
});
