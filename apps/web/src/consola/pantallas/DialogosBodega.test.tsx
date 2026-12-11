import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DialogoCorregirZona, DialogoDesbloquear, DialogoRetener } from "./DialogosBodega";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("../lib/foto", () => ({ comprimirFoto: vi.fn(async () => new Blob(["jpeg"], { type: "image/jpeg" })) }));

const ok = (data: unknown) => ({ data, response: new Response() });
const problema = (status: number, title: string, detail?: string) => ({
  error: { title, detail },
  response: new Response(null, { status }),
});
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const MOTIVOS = [
  { codigo: "M_CUENTA", nombre: "Retenido por la cuenta", seleccionable: true },
  { codigo: "M_OTRO", nombre: "Otro", seleccionable: true },
  { codigo: "NO_UBICADO", nombre: "No ubicado en conteo", seleccionable: false },
];
const ZONA_A = { id: "za", codigo: "Z-A", nombre: "Apartadó", municipio_codigo: "05045" };
const ZONA_B = { id: "zb", codigo: "Z-B", nombre: "Turbo", municipio_codigo: "05837" };

function responder({ requiereZona = false } = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/bodega/motivos-bloqueo") return ok(MOTIVOS);
    if (ruta === "/api/v1/bodega/zonas") return ok([ZONA_A, ZONA_B]);
    if (ruta === "/api/v1/bodega/envios/{envio_id}/zona")
      return ok({ zona_actual: null, zona_propuesta: requiereZona ? ZONA_B : null, requiere_zona: requiereZona });
    return ok({});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);
const BLOQUEOS = "/api/v1/bodega/bloqueos";
const DESBLOQUEOS = "/api/v1/bodega/desbloqueos";

async function elegir(etiqueta: string, opcion: string) {
  const dialogo = screen.getByRole("dialog");
  await userEvent.click(within(dialogo).getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

const boton = (nombre: string) => screen.getByRole("button", { name: nombre });

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  act(() => onlineManager.setOnline(true));
});

afterEach(() => {
  act(() => onlineManager.setOnline(true));
});

describe("DialogoRetener", () => {
  const abrir = (extra: object = {}) => {
    const alRetenido = vi.fn();
    renderConConsulta(<DialogoRetener envioId="e1" abierto alCerrar={vi.fn()} alRetenido={alRetenido} {...extra} />);
    return { alRetenido };
  };

  it("lista los motivos de la API y no ofrece «No ubicado en conteo»", async () => {
    responder();
    abrir();
    await userEvent.click(await screen.findByRole("combobox", { name: "Motivo" }));
    expect(await screen.findByRole("option", { name: "Retenido por la cuenta" })).toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Otro" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "No ubicado en conteo" })).not.toBeInTheDocument();
  });

  it("retiene con Idempotency-Key y muestra el alcance que devuelve la API", async () => {
    responder();
    POST.mockResolvedValue(ok({ envio_id: "e1", eventos: ["a", "b"], retenidos: 2, total_bultos: 3 }));
    const { alRetenido } = abrir();
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Motivo" })).toBeEnabled());
    expect(boton("Retener")).toBeDisabled();
    await elegir("Motivo", "Retenido por la cuenta");
    await userEvent.type(screen.getByLabelText("Observación"), "La cuenta pidió no entregar");
    await userEvent.click(boton("Retener"));

    expect(await screen.findByText("Se retuvieron 2 de 3 bultos del envío.")).toBeInTheDocument();
    const [opciones] = llamadas(BLOQUEOS);
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toMatchObject({
      envio_id: "e1",
      motivo: "M_CUENTA",
      observacion: "La cuenta pidió no entregar",
      foto_id: null,
    });
    expect(opciones.body.bulto_id).toBeUndefined();
    await userEvent.click(boton("Listo"));
    expect(alRetenido).toHaveBeenCalledWith(expect.objectContaining({ retenidos: 2, total_bultos: 3 }));
  });

  it("el reintento de una misma apertura usa la misma clave y la misma hora", async () => {
    responder();
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch")).mockResolvedValueOnce(
      ok({ envio_id: "e1", eventos: ["a"], retenidos: 1, total_bultos: 1 }),
    );
    abrir();
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Motivo" })).toBeEnabled());
    await elegir("Motivo", "Retenido por la cuenta");
    await userEvent.click(boton("Retener"));
    expect(await screen.findByText(/No pudimos retener/)).toBeInTheDocument();
    await userEvent.click(boton("Retener"));
    await screen.findByText("Se retuvieron 1 de 1 bultos del envío.");

    const [primera, segunda] = llamadas(BLOQUEOS);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(segunda.body.hora_dispositivo).toBe(primera.body.hora_dispositivo);
  });

  it("el 422 por falta de observación se muestra junto al campo", async () => {
    responder();
    POST.mockResolvedValue(problema(422, "PAYLOAD_INVALIDO", "El bloqueo con motivo OTRO exige una observación"));
    abrir();
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Motivo" })).toBeEnabled());
    await elegir("Motivo", "Otro");
    await userEvent.click(boton("Retener"));
    const campo = screen.getByLabelText("Observación");
    await waitFor(() => expect(campo).toHaveAttribute("aria-invalid", "true"));
    expect(screen.getByText("El bloqueo con motivo OTRO exige una observación")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("sube la foto comprimida antes de retener y manda su foto_id", async () => {
    responder();
    const fotoId = "f".repeat(64);
    POST.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/bodega/envios/{envio_id}/fotos"
        ? ok({ foto_id: fotoId })
        : ok({ envio_id: "e1", eventos: ["a"], retenidos: 1, total_bultos: 1 }),
    );
    abrir();
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Motivo" })).toBeEnabled());
    await elegir("Motivo", "Retenido por la cuenta");
    fireEvent.change(screen.getByLabelText("Foto (opcional)"), {
      target: { files: [new File(["x"], "caja.jpg", { type: "image/jpeg" })] },
    });
    await userEvent.click(boton("Retener"));
    await screen.findByText("Se retuvieron 1 de 1 bultos del envío.");
    expect(POST.mock.calls.map((c) => c[0])).toEqual(["/api/v1/bodega/envios/{envio_id}/fotos", BLOQUEOS]);
    expect(llamadas(BLOQUEOS)[0].body.foto_id).toBe(fotoId);
  });

  it("en modo no ubicado no hay selector de motivo y manda bulto_id y conteo_id", async () => {
    responder();
    POST.mockResolvedValue(ok({ envio_id: "e1", eventos: ["a"], retenidos: 1, total_bultos: 2 }));
    abrir({ bultoNoUbicado: { bultoId: "b7", conteoId: "c3" } });
    expect(screen.queryByRole("combobox", { name: "Motivo" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Motivo")).toHaveValue("No ubicado en conteo");
    await userEvent.click(boton("Retener"));
    await screen.findByText("El bulto quedó retenido como no ubicado en conteo.");
    const { body } = llamadas(BLOQUEOS)[0];
    expect(body).toMatchObject({ bulto_id: "b7", conteo_id: "c3", motivo: "NO_UBICADO" });
    expect(body.envio_id).toBeUndefined();
  });

  it("sin red el botón Retener queda deshabilitado", async () => {
    responder();
    abrir({ bultoNoUbicado: { bultoId: "b7", conteoId: "c3" } });
    expect(boton("Retener")).toBeEnabled();
    act(() => onlineManager.setOnline(false));
    expect(boton("Retener")).toBeDisabled();
    expect(screen.getByText(/necesitan conexión/)).toBeInTheDocument();
  });

  it("cerrado no monta nada y cada apertura usa una clave nueva", async () => {
    responder();
    POST.mockResolvedValue(ok({ envio_id: "e1", eventos: ["a"], retenidos: 1, total_bultos: 1 }));
    function Pantalla() {
      const [abierto, setAbierto] = useState(false);
      return (
        <>
          <button onClick={() => setAbierto(true)}>Abrir</button>
          <DialogoRetener
            envioId="e1"
            abierto={abierto}
            alCerrar={() => setAbierto(false)}
            alRetenido={() => setAbierto(false)}
            bultoNoUbicado={{ bultoId: "b", conteoId: "c" }}
          />
        </>
      );
    }
    renderConConsulta(<Pantalla />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.click(boton("Abrir"));
    await userEvent.click(boton("Retener"));
    await screen.findByText(/quedó retenido/);
    await userEvent.click(boton("Listo"));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await userEvent.click(boton("Abrir"));
    await userEvent.click(boton("Retener"));
    await waitFor(() => expect(llamadas(BLOQUEOS)).toHaveLength(2));
    const [a, b] = llamadas(BLOQUEOS);
    expect(a.params.header["Idempotency-Key"]).not.toBe(b.params.header["Idempotency-Key"]);
  });
});

describe("DialogoDesbloquear", () => {
  const abrir = () => {
    const alDesbloqueado = vi.fn();
    renderConConsulta(<DialogoDesbloquear envioId="e1" abierto alCerrar={vi.fn()} alDesbloqueado={alDesbloqueado} />);
    return { alDesbloqueado };
  };

  it("la observación es obligatoria y sin requiere_zona no pide zona", async () => {
    responder();
    POST.mockResolvedValue(ok({ envio_id: "e1", eventos: ["a"], liberados: 2, zona: ZONA_A }));
    abrir();
    await waitFor(() => expect(GET).toHaveBeenCalledWith("/api/v1/bodega/envios/{envio_id}/zona", expect.anything()));
    expect(screen.queryByRole("combobox", { name: "Zona" })).not.toBeInTheDocument();
    expect(boton("Liberar")).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Observación"), "   ");
    expect(boton("Liberar")).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Observación"), "Cuenta autorizó entrega");
    await waitFor(() => expect(boton("Liberar")).toBeEnabled());
    await userEvent.click(boton("Liberar"));
    expect(await screen.findByText(/Se liberaron 2 bultos\. Zona del envío: Apartadó\./)).toBeInTheDocument();
    const [opciones] = llamadas(DESBLOQUEOS);
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toMatchObject({ envio_id: "e1", bulto_id: null, zona_id: null, observacion: "Cuenta autorizó entrega" });
  });

  it("dice cuántos bultos no ubicados siguieron retenidos al liberar el envío (ME-01)", async () => {
    responder();
    POST.mockResolvedValue(ok({ envio_id: "e1", eventos: ["a"], liberados: 1, omitidos_no_ubicado: 2, zona: ZONA_A }));
    abrir();
    await userEvent.type(screen.getByLabelText("Observación"), "Cuenta autorizó entrega");
    await waitFor(() => expect(boton("Liberar")).toBeEnabled());
    await userEvent.click(boton("Liberar"));
    expect(
      await screen.findByText(
        "2 bultos siguen retenidos como no ubicados en conteo: se liberan uno a uno desde Retenidos cuando aparezcan.",
      ),
    ).toBeInTheDocument();
  });

  it("con requiere_zona muestra el selector con la zona propuesta preseleccionada y la manda", async () => {
    responder({ requiereZona: true });
    POST.mockResolvedValue(ok({ envio_id: "e1", eventos: ["a"], liberados: 1, zona: ZONA_B }));
    abrir();
    const selector = await screen.findByRole("combobox", { name: "Zona" });
    await waitFor(() => expect(selector).toHaveTextContent("Turbo"));
    await userEvent.type(screen.getByLabelText("Observación"), "Revisado con la cuenta");
    await userEvent.click(boton("Liberar"));
    await screen.findByText(/Se liberó 1 bulto/);
    expect(llamadas(DESBLOQUEOS)[0].body.zona_id).toBe("zb");
  });

  it("ZONA_REQUERIDA de la API pide la zona y muestra el error junto al selector", async () => {
    responder();
    POST.mockResolvedValue(problema(409, "ZONA_REQUERIDA", "x"));
    abrir();
    await waitFor(() => expect(GET).toHaveBeenCalledWith("/api/v1/bodega/envios/{envio_id}/zona", expect.anything()));
    await userEvent.type(screen.getByLabelText("Observación"), "Revisado");
    await waitFor(() => expect(boton("Liberar")).toBeEnabled());
    await userEvent.click(boton("Liberar"));
    const selector = await screen.findByRole("combobox", { name: "Zona" });
    expect(selector).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(/aún no tiene zona: elige una zona/)).toBeInTheDocument();
    expect(boton("Liberar")).toBeDisabled();
  });

  it("sin red el botón Liberar queda deshabilitado", async () => {
    responder();
    abrir();
    await userEvent.type(screen.getByLabelText("Observación"), "Revisado");
    await waitFor(() => expect(boton("Liberar")).toBeEnabled());
    act(() => onlineManager.setOnline(false));
    expect(boton("Liberar")).toBeDisabled();
  });
});

describe("DialogoCorregirZona", () => {
  it("pide zona y motivo, confirma y manda la corrección con su clave", async () => {
    responder();
    POST.mockResolvedValue(ok({ evento_id: "ev", zona: ZONA_B }));
    const alCorregida = vi.fn();
    renderConConsulta(
      <DialogoCorregirZona envioId="e1" zonaActual={ZONA_A} abierto alCerrar={vi.fn()} alCorregida={alCorregida} />,
    );
    expect(screen.getByText("Zona actual: Apartadó.")).toBeInTheDocument();
    expect(boton("Corregir zona")).toBeDisabled();
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Zona nueva" })).toBeEnabled());
    await elegir("Zona nueva", "Turbo");
    expect(boton("Corregir zona")).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Motivo"), "Municipio mal escrito en la relación");
    await userEvent.click(boton("Corregir zona"));

    const confirmacion = await screen.findByRole("alertdialog");
    expect(within(confirmacion).getByText("Cambiar la zona del envío deja un registro de corrección.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    await userEvent.click(within(confirmacion).getByRole("button", { name: "Cambiar zona" }));

    await waitFor(() => expect(alCorregida).toHaveBeenCalledWith({ evento_id: "ev", zona: ZONA_B }));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/bodega/correcciones-zona");
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toEqual({
      envio_id: "e1",
      zona_id: "zb",
      motivo: "Municipio mal escrito en la relación",
      hora_dispositivo: expect.stringMatching(/^\d{4}-\d{2}-\d{2}T/),
    });
  });

  it("ZONA_NO_CORREGIBLE se muestra junto al selector", async () => {
    responder();
    POST.mockResolvedValue(problema(409, "ZONA_NO_CORREGIBLE", "x"));
    renderConConsulta(
      <DialogoCorregirZona envioId="e1" zonaActual={null} abierto alCerrar={vi.fn()} alCorregida={vi.fn()} />,
    );
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Zona nueva" })).toBeEnabled());
    await elegir("Zona nueva", "Apartadó");
    await userEvent.type(screen.getByLabelText("Motivo"), "Cambio de ruta");
    await userEvent.click(boton("Corregir zona"));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cambiar zona" }));
    expect(await screen.findByText(/no se puede corregir/)).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Zona nueva" })).toHaveAttribute("aria-invalid", "true");
  });

  it("sin red el botón Corregir zona queda deshabilitado", async () => {
    responder();
    renderConConsulta(
      <DialogoCorregirZona envioId="e1" zonaActual={null} abierto alCerrar={vi.fn()} alCorregida={vi.fn()} />,
    );
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Zona nueva" })).toBeEnabled());
    await elegir("Zona nueva", "Apartadó");
    await userEvent.type(screen.getByLabelText("Motivo"), "Cambio de ruta");
    expect(boton("Corregir zona")).toBeEnabled();
    act(() => onlineManager.setOnline(false));
    expect(boton("Corregir zona")).toBeDisabled();
  });
});
