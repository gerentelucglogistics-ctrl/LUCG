import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { textoMotivoFilaRelacion } from "../lib/textosRecepcion";
import Recepcion from "./Recepcion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const detener = vi.fn();
let lectorCamara: ((r: { texto: string; ms: number }) => void) | undefined;
const iniciarEscaneo = vi.fn(async (_v: HTMLVideoElement, alLeer: (r: { texto: string; ms: number }) => void) => {
  lectorCamara = alLeer;
  return detener;
});
vi.mock("../lib/escaner", () => ({
  iniciarEscaneo: (...a: [HTMLVideoElement, (r: { texto: string; ms: number }) => void]) => iniciarEscaneo(...a),
}));
vi.mock("../lib/foto", () => ({ comprimirFoto: vi.fn(async () => new Blob(["jpeg"], { type: "image/jpeg" })) }));

const ok = (data: unknown) => ({ data, response: new Response() });
const CERO = { esperados: 6, recibidos: 0, faltantes: 6, sobrantes: 0, danados: 0 };
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const LECTURA_RECIENTE = {
  evento_id: "ev1",
  envio_id: "e1",
  bulto_id: "b1",
  codigo_bulto: "R1",
  posicion: "1 de 1",
  estado_bulto: "RECIBIDO_BODEGA",
  actor_id: "u1",
  hora_servidor: "2026-12-09T15:00:00Z",
  hora_dispositivo: null,
};

function estadoRecepcion(lecturas: unknown[] = [], sobrantes: unknown[] = [], exigeRemitente = false) {
  return {
    relacion: { id: "r1", cuenta_id: "c1", cuenta_nombre: "Tienda Uno", nombre_archivo: "llegada.xlsx", estado: "EN_RECEPCION" },
    avance: CERO,
    lecturas,
    sobrantes,
    exige_remitente: exigeRemitente,
  };
}

function lectura(resultado: string, extra: object = {}) {
  return {
    resultado,
    relacion_id: "r1",
    envio_id: "e1",
    guia_lucg: "LUCG-000123",
    bulto_id: "b1",
    codigo_bulto: null,
    posicion: null,
    avance: CERO,
    candidatos: [],
    ...extra,
  };
}

function responder({
  permisos = ["envios.recibir"],
  lecturas = [] as unknown[],
  sobrantes = [] as unknown[],
  exigeRemitente = false,
} = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/relaciones/{relacion_id}/recepcion") return ok(estadoRecepcion(lecturas, sobrantes, exigeRemitente));
    return ok({});
  });
}

/** Respuestas de POST por ruta; las lecturas se toman en orden. */
function postear(lecturas: unknown[], otras: Record<string, unknown> = {}) {
  const cola = [...lecturas];
  POST.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/relaciones/{relacion_id}/lecturas") {
      const r = cola.shift();
      if (r instanceof Error) throw r;
      return ok(r);
    }
    return ok(otras[ruta] ?? {});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);
const LECTURAS = "/api/v1/relaciones/{relacion_id}/lecturas";

const ui = (
  <Routes>
    <Route path="/consola/recepcion/:id" element={<Recepcion />} />
    <Route path="/consola/actas/:id" element={<p>acta abierta</p>} />
  </Routes>
);

async function abrir() {
  renderConConsulta(ui, { ruta: "/consola/recepcion/r1" });
  return screen.findByLabelText("Código del bulto o guía");
}

async function elegir(etiqueta: string, opcion: string) {
  const dialogo = screen.getByRole("dialog");
  await userEvent.click(within(dialogo).getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  iniciarEscaneo.mockClear();
  detener.mockClear();
  lectorCamara = undefined;
});
afterEach(() => {
  vi.useRealTimers();
  act(() => onlineManager.setOnline(true));
});

describe("Recepcion", () => {
  it("Enter envía el código con una clave uuid; el campo queda vacío y con foco", async () => {
    responder();
    postear([lectura("RECIBIDO", { codigo_bulto: "C-1", posicion: "1 de 1" })]);
    const campo = await abrir();
    expect(campo).toHaveFocus();
    await userEvent.type(campo, "C-1{Enter}");
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(1));
    const [opciones] = llamadas(LECTURAS);
    expect(opciones.body.codigo).toBe("C-1");
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(campo).toHaveValue("");
    await waitFor(() => expect(campo).toHaveFocus());
  });

  it("las cifras muestran exactamente el avance que devuelve la API", async () => {
    responder();
    const avance = { esperados: 6, recibidos: 1, faltantes: 5, sobrantes: 0, danados: 0 };
    postear([lectura("RECIBIDO", { codigo_bulto: "C-1", posicion: "2 de 3", avance })]);
    const campo = await abrir();
    expect(screen.getByTestId("cifra-recibidos")).toHaveTextContent("0");
    await userEvent.type(campo, "C-1{Enter}");
    await waitFor(() => expect(screen.getByTestId("cifra-recibidos")).toHaveTextContent("1"));
    expect(screen.getByTestId("cifra-esperados")).toHaveTextContent("6");
    expect(screen.getByTestId("cifra-faltantes")).toHaveTextContent("5");
    expect(screen.getByText(/Recibido: C-1, bulto 2 de 3/)).toBeInTheDocument();
  });

  it("el resultado se anuncia en una región aria-live polite", async () => {
    responder();
    postear([lectura("YA_RECIBIDO", { codigo_bulto: null, admite_sobrante: true })]);
    const campo = await abrir();
    await userEvent.type(campo, "R-9{Enter}");
    const texto = await screen.findByText(/Este bulto ya estaba recibido: R-9/);
    expect(texto.closest('[aria-live="polite"]')).not.toBeNull();
    // Si la API lo admite, YA_RECIBIDO ofrece el sobrante sin abrir el diálogo: la cámara puede repetir la lectura.
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Registrar sobrante" }));
    expect(within(screen.getByRole("dialog")).getByLabelText("Código leído")).toHaveValue("R-9");
  });

  it("sin admite_sobrante no se ofrece ni se abre el sobrante (ME-05)", async () => {
    responder();
    postear([
      lectura("YA_RECIBIDO", { codigo_bulto: "C-9" }),
      lectura("NO_ENCONTRADO", { envio_id: null, guia_lucg: null, bulto_id: null }),
    ]);
    const campo = await abrir();
    await userEvent.type(campo, "C-9{Enter}");
    await screen.findByText(/Este bulto ya estaba recibido: C-9/);
    expect(screen.queryByRole("button", { name: "Registrar sobrante" })).not.toBeInTheDocument();
    await userEvent.type(campo, "R-EN-IMPORTACION{Enter}");
    await screen.findByText(/R-EN-IMPORTACION/);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar sobrante" })).not.toBeInTheDocument();
  });

  it("si la primera llamada falla por red, «Reintentar» usa la misma clave", async () => {
    responder();
    postear([new TypeError("Failed to fetch"), lectura("RECIBIDO", { codigo_bulto: "C-2" })]);
    const campo = await abrir();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-09T15:00:00Z"));
    await userEvent.type(campo, "C-2{Enter}");
    const reintentar = await screen.findByRole("button", { name: "Reintentar" });
    vi.setSystemTime(new Date("2026-12-09T15:01:30Z"));
    await userEvent.click(reintentar);
    vi.useRealTimers();
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(2));
    const [primera, segunda] = llamadas(LECTURAS);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(segunda.body.codigo).toBe("C-2");
    // HI-01: la hora del dispositivo se fija al leer y viaja igual en el reintento (mismo cuerpo, misma clave).
    expect(primera.body.hora_dispositivo).toBe("2026-12-09T15:00:00.000Z");
    expect(segunda.body.hora_dispositivo).toBe(primera.body.hora_dispositivo);
    expect(await screen.findByText(/Recibido: C-2/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("NO_ENCONTRADO abre «Registrar sobrante» con el código y guardar lo registra", async () => {
    responder();
    postear([lectura("NO_ENCONTRADO", { envio_id: null, guia_lucg: null, bulto_id: null, admite_sobrante: true })], {
      "/api/v1/relaciones/{relacion_id}/sobrantes": { id: "s1", avance: { ...CERO, sobrantes: 1 } },
    });
    const campo = await abrir();
    await userEvent.type(campo, "XYZ-77{Enter}");
    const dialogo = await screen.findByRole("dialog", { name: "Registrar sobrante" });
    expect(within(dialogo).getByLabelText("Código leído")).toHaveValue("XYZ-77");
    await userEvent.type(within(dialogo).getByLabelText("Observación (opcional)"), "Caja sin rótulo de la cuenta");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar sobrante" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const [sobrante] = llamadas("/api/v1/relaciones/{relacion_id}/sobrantes");
    expect(sobrante.body).toEqual({ codigo: "XYZ-77", observacion: "Caja sin rótulo de la cuenta", foto_id: null });
    expect(sobrante.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(screen.getByTestId("cifra-sobrantes")).toHaveTextContent("1");
  });

  it("guardado el sobrante, la confirmación reemplaza el aviso y su botón, y el campo recupera el foco", async () => {
    responder();
    postear([lectura("NO_ENCONTRADO", { envio_id: null, guia_lucg: null, bulto_id: null, admite_sobrante: true })], {
      "/api/v1/relaciones/{relacion_id}/sobrantes": {
        id: "s1",
        codigo_leido: "XYZ-77",
        ya_registrado: false,
        avance: { ...CERO, sobrantes: 1 },
      },
    });
    const campo = await abrir();
    await userEvent.type(campo, "XYZ-77{Enter}");
    const dialogo = await screen.findByRole("dialog", { name: "Registrar sobrante" });
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar sobrante" }));
    expect(await screen.findByText("Sobrante registrado: XYZ-77.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.queryByText(/no está en ninguna relación abierta/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar sobrante" })).not.toBeInTheDocument();
    await waitFor(() => expect(campo).toHaveFocus());
  });

  it("si la API dice que el sobrante ya estaba registrado, la confirmación lo dice", async () => {
    responder();
    postear([lectura("NO_ENCONTRADO", { envio_id: null, guia_lucg: null, bulto_id: null, admite_sobrante: true })], {
      "/api/v1/relaciones/{relacion_id}/sobrantes": {
        id: "s1",
        codigo_leido: "XYZ-77",
        ya_registrado: true,
        avance: { ...CERO, sobrantes: 1 },
      },
    });
    const campo = await abrir();
    await userEvent.type(campo, "XYZ-77{Enter}");
    const dialogo = await screen.findByRole("dialog", { name: "Registrar sobrante" });
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar sobrante" }));
    expect(await screen.findByText(/Sobrante ya registrado: XYZ-77/)).toBeInTheDocument();
    expect(screen.getByTestId("cifra-sobrantes")).toHaveTextContent("1");
  });

  it("«Marcar dañado» exige foto; con causa, origen y foto sube la foto y luego la lectura con el daño", async () => {
    responder();
    postear(
      [
        lectura("RECIBIDO", { codigo_bulto: "B-5", posicion: "1 de 1" }),
        lectura("DANO_REGISTRADO", { codigo_bulto: "B-5", avance: { ...CERO, recibidos: 1, danados: 1 } }),
      ],
      { "/api/v1/relaciones/{relacion_id}/fotos": { foto_id: "f".repeat(64) } },
    );
    const campo = await abrir();
    await userEvent.type(campo, "B-5{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Marcar dañado" }));
    await elegir("Causa", "Bulto dañado");
    await elegir("Origen", "Aliado o tercero");
    const registrarDano = within(screen.getByRole("dialog")).getByRole("button", { name: "Registrar daño" });
    expect(registrarDano).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Foto del daño"), {
      target: { files: [new File(["x"], "golpe.jpg", { type: "image/jpeg" })] },
    });
    expect(registrarDano).toBeEnabled();
    await userEvent.click(registrarDano);
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(2));
    expect(llamadas("/api/v1/relaciones/{relacion_id}/fotos")).toHaveLength(1);
    expect(llamadas(LECTURAS)[1].body.danado).toEqual({
      causa: "DANO",
      origen: "EXTERNO",
      foto_id: "f".repeat(64),
      observacion: null,
    });
    expect(await screen.findByText(/Daño registrado: B-5/)).toBeInTheDocument();
    expect(screen.getByTestId("cifra-danados")).toHaveTextContent("1");
  });

  it("el daño se reenvía con el codigo_bulto recibido, no con la referencia leída, y con una clave nueva", async () => {
    responder();
    postear(
      [lectura("RECIBIDO", { codigo_bulto: "R2#1", posicion: "1 de 2" }), lectura("DANO_REGISTRADO", { codigo_bulto: "R2#1" })],
      { "/api/v1/relaciones/{relacion_id}/fotos": { foto_id: "a".repeat(64) } },
    );
    const campo = await abrir();
    await userEvent.type(campo, "R2{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Marcar dañado" }));
    await elegir("Causa", "Otra novedad (p. ej. rótulo ilegible)");
    await elegir("Origen", "LUCG");
    fireEvent.change(screen.getByLabelText("Foto del daño"), { target: { files: [new File(["x"], "r.jpg")] } });
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Registrar daño" }));
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(2));
    const [primera, dano] = llamadas(LECTURAS);
    expect(primera.body.codigo).toBe("R2");
    expect(dano.body.codigo).toBe("R2#1");
    expect(dano.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(dano.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("si el daño falla por red, el segundo intento lleva la misma clave y la misma hora (HI-01)", async () => {
    responder({ lecturas: [LECTURA_RECIENTE] });
    postear([new TypeError("Failed to fetch"), lectura("DANO_REGISTRADO", { codigo_bulto: "R1" })], {
      "/api/v1/relaciones/{relacion_id}/fotos": { foto_id: "d".repeat(64) },
    });
    await abrir();
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-09T15:00:00Z"));
    await userEvent.click(await screen.findByRole("button", { name: "Marcar dañado R1" }));
    await elegir("Causa", "Bulto dañado");
    await elegir("Origen", "LUCG");
    fireEvent.change(screen.getByLabelText("Foto del daño"), { target: { files: [new File(["x"], "g.jpg")] } });
    const registrarDano = within(screen.getByRole("dialog")).getByRole("button", { name: "Registrar daño" });
    await userEvent.click(registrarDano);
    await screen.findByText(/No pudimos registrar el daño/);
    vi.setSystemTime(new Date("2026-12-09T15:02:00Z"));
    await userEvent.click(registrarDano);
    vi.useRealTimers();
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(2));
    const [primera, segunda] = llamadas(LECTURAS);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(primera.body.hora_dispositivo).toBe("2026-12-09T15:00:00.000Z");
    expect(segunda.body.hora_dispositivo).toBe(primera.body.hora_dispositivo);
  });

  it("«Marcar dañado» en una lectura recibida de «Últimas lecturas» reenvía su codigo_bulto con el daño", async () => {
    const danada = { ...LECTURA_RECIENTE, evento_id: "ev3", bulto_id: "b3", codigo_bulto: "R3", estado_bulto: "CON_DIFERENCIA_RECEPCION" };
    responder({ lecturas: [LECTURA_RECIENTE, danada] });
    postear([lectura("DANO_REGISTRADO", { codigo_bulto: "R1", avance: { ...CERO, recibidos: 2, danados: 1 } })], {
      "/api/v1/relaciones/{relacion_id}/fotos": { foto_id: "c".repeat(64) },
    });
    await abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Marcar dañado R1" }));
    // Un bulto que ya tiene diferencia no ofrece otro daño.
    expect(screen.queryByRole("button", { name: "Marcar dañado R3" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Marcar dañado" })).toHaveTextContent("Bulto R1");
    await elegir("Causa", "Bulto dañado");
    await elegir("Origen", "LUCG");
    fireEvent.change(screen.getByLabelText("Foto del daño"), { target: { files: [new File(["x"], "g.jpg")] } });
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Registrar daño" }));
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(1));
    const [dano] = llamadas(LECTURAS);
    expect(dano.body.codigo).toBe("R1");
    expect(dano.body.danado).toMatchObject({ causa: "DANO", origen: "LUCG", foto_id: "c".repeat(64) });
    expect(dano.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(await screen.findByText(/Daño registrado: R1/)).toBeInTheDocument();
    expect(screen.getByTestId("cifra-danados")).toHaveTextContent("1");
  });

  it("sin conexión el campo se bloquea con «La recepción necesita conexión»", async () => {
    responder();
    const campo = await abrir();
    act(() => onlineManager.setOnline(false));
    expect(campo).toBeDisabled();
    expect(screen.getByText(/La recepción necesita conexión/)).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("«Deshacer» solo aparece con envios.corregir", async () => {
    responder({ permisos: ["envios.recibir"], lecturas: [LECTURA_RECIENTE] });
    await abrir();
    expect(await screen.findByText("R1")).toBeInTheDocument();
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: /Deshacer/ })).not.toBeInTheDocument();
  });

  it("«Deshacer» exige motivo y anula la lectura del bulto", async () => {
    responder({ permisos: ["envios.recibir", "envios.corregir"], lecturas: [LECTURA_RECIENTE] });
    postear([], {
      "/api/v1/relaciones/{relacion_id}/anulaciones": { evento_id: "ev2", bulto_id: "b1", avance: CERO },
    });
    await abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Deshacer lectura de R1" }));
    const confirmar = within(screen.getByRole("alertdialog")).getByRole("button", { name: "Deshacer" });
    expect(confirmar).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Motivo"), "Se leyó el bulto equivocado");
    await userEvent.click(confirmar);
    await waitFor(() => expect(llamadas("/api/v1/relaciones/{relacion_id}/anulaciones")).toHaveLength(1));
    const [anulacion] = llamadas("/api/v1/relaciones/{relacion_id}/anulaciones");
    expect(anulacion.body).toEqual({ bulto_id: "b1", motivo: "Se leyó el bulto equivocado" });
    expect(anulacion.params.header["Idempotency-Key"]).toMatch(UUID);
  });

  it("«Cerrar recepción y emitir acta» confirma con los contadores, cierra y navega al acta", async () => {
    responder();
    postear([], { "/api/v1/relaciones/{relacion_id}/cierres": { id: "acta-9" } });
    await abrir();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar recepción y emitir acta" }));
    const dialogo = screen.getByRole("alertdialog");
    expect(dialogo).toHaveTextContent("0 recibidos, 0 dañados, 0 sobrantes y 6 faltantes de 6 esperados");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Emitir acta" }));
    expect(await screen.findByText("acta abierta")).toBeInTheDocument();
    const [cierre] = llamadas("/api/v1/relaciones/{relacion_id}/cierres");
    expect(cierre.params.header["Idempotency-Key"]).toMatch(UUID);
  });

  it("la cámara usa iniciarEscaneo, envía cada lectura y se apaga al cerrarla", async () => {
    responder();
    postear([lectura("RECIBIDO", { codigo_bulto: "QR-1" })]);
    await abrir();
    await userEvent.click(screen.getByRole("button", { name: "Usar cámara" }));
    await waitFor(() => expect(iniciarEscaneo).toHaveBeenCalledTimes(1));
    await act(async () => lectorCamara?.({ texto: "QR-1", ms: 5 }));
    await waitFor(() => expect(llamadas(LECTURAS)).toHaveLength(1));
    expect(llamadas(LECTURAS)[0].body.codigo).toBe("QR-1");
    await userEvent.click(screen.getByRole("button", { name: "Cerrar cámara" }));
    expect(detener).toHaveBeenCalled();
  });

  it("RECIBIDO_OTRA_RELACION enlaza a la otra relación y AMBIGUO lista los candidatos", async () => {
    responder();
    postear([
      lectura("RECIBIDO_OTRA_RELACION", { relacion_id: "r9", codigo_bulto: "Z-1" }),
      lectura("AMBIGUO", {
        candidatos: [
          { envio_id: "e1", cuenta_id: "c1", guia_lucg: "LUCG-1", estado_operativo: "GUIA_CREADA" },
          { envio_id: "e2", cuenta_id: "c1", guia_lucg: "LUCG-2", estado_operativo: "GUIA_CREADA" },
        ],
      }),
    ]);
    const campo = await abrir();
    await userEvent.type(campo, "Z-1{Enter}");
    expect(await screen.findByRole("link", { name: "Ver la otra relación" })).toHaveAttribute("href", "/consola/relaciones/r9");
    await userEvent.type(campo, "REF{Enter}");
    expect(await screen.findByText("Guía LUCG LUCG-2")).toBeInTheDocument();
  });

  it("LEER_CODIGO_BULTO pide el rótulo de la caja, como alerta y sin botones (D-05)", async () => {
    responder();
    postear([lectura("LEER_CODIGO_BULTO", { bulto_id: null })]);
    const campo = await abrir();
    await userEvent.type(campo, "REF-9{Enter}");
    const texto = await screen.findByText(
      "Este envío tiene un código propio en cada bulto: lee el rótulo de la caja, no la referencia (REF-9).",
    );
    expect(texto.closest('[role="status"]')).toHaveClass("border-estado-alerta");
    expect(screen.queryByRole("button", { name: "Registrar sobrante" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Marcar dañado" })).not.toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("AMBIGUO enlaza cada candidato de otra relación con la fecha; los de la sesión y sin relación no (D-03)", async () => {
    responder();
    const candidato = { envio_id: "e1", cuenta_id: "c1", guia_lucg: "LUCG-1", estado_operativo: "GUIA_CREADA" };
    postear([
      lectura("AMBIGUO", {
        envio_id: null,
        guia_lucg: null,
        bulto_id: null,
        candidatos: [
          { ...candidato, relacion_id: "ra", fecha_anunciada: "2026-12-01" },
          { ...candidato, relacion_id: "rb", fecha_anunciada: "2026-12-08" },
          { ...candidato, envio_id: "e3", guia_lucg: "LUCG-3", relacion_id: null, fecha_anunciada: null },
          { ...candidato, envio_id: "e4", guia_lucg: "LUCG-4", relacion_id: "r1", fecha_anunciada: "2026-12-09" },
        ],
      }),
    ]);
    const campo = await abrir();
    await userEvent.type(campo, "B-1{Enter}");
    expect(
      await screen.findByText(
        "El código B-1 coincide con varios envíos de la cuenta: lee el rótulo de la caja o abre la relación que corresponde.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Guía LUCG LUCG-1, relación del 1 dic 2026" })).toHaveAttribute(
      "href",
      "/consola/relaciones/ra",
    );
    expect(screen.getByRole("link", { name: "Guía LUCG LUCG-1, relación del 8 dic 2026" })).toHaveAttribute(
      "href",
      "/consola/relaciones/rb",
    );
    expect(screen.getByText("Guía LUCG LUCG-3").closest("a")).toBeNull();
    // La sesión es r1: su candidato no se enlaza a la relación que ya está abierta (WR-04).
    expect(screen.getByText("Guía LUCG LUCG-4, en esta relación").closest("a")).toBeNull();
  });

  describe("sobrante con envío y etiqueta a pedido (fase 2.4, D-02, D-08)", () => {
    const SOBRANTES = "/api/v1/relaciones/{relacion_id}/sobrantes";
    const ENVIO_SOBRANTE = "/api/v1/relaciones/{relacion_id}/sobrantes/{novedad_id}/envio";
    const ETIQUETAS = "/api/v1/etiquetas";
    const SOBRANTE = {
      id: "s1",
      codigo_leido: "XYZ-77",
      observacion: null,
      foto_id: null,
      registrado_por: "u1",
      registrado_en: "2026-12-09T15:00:00Z",
      acta_id: null,
      envio_id: null,
      guia_lucg: null,
    };
    const CAPTURA = {
      id: "e9",
      guia_lucg: "LUCG-000900",
      relacion_id: "r1",
      estado_operativo: "RECIBIDO_BODEGA",
      recibido: true,
      bultos: [
        { bulto_id: "b91", posicion: 1, total: 2, codigo_etiqueta: "LUCG-000900-1" },
        { bulto_id: "b92", posicion: 2, total: 2, codigo_etiqueta: "LUCG-000900-2" },
      ],
    };

    /** Registra el sobrante XYZ-77 y abre «Crear envío» desde su aviso. */
    async function abrirEnvioDeSobrante(envio: unknown) {
      postear([lectura("NO_ENCONTRADO", { envio_id: null, guia_lucg: null, bulto_id: null, admite_sobrante: true })], {
        [SOBRANTES]: { ...SOBRANTE, ya_registrado: false, avance: { ...CERO, sobrantes: 1 } },
        [ENVIO_SOBRANTE]: envio,
        [ETIQUETAS]: new Blob(),
      });
      const campo = await abrir();
      await userEvent.type(campo, "XYZ-77{Enter}");
      const registrar = await screen.findByRole("dialog", { name: "Registrar sobrante" });
      await userEvent.click(within(registrar).getByRole("button", { name: "Registrar sobrante" }));
      await userEvent.click(await screen.findByRole("button", { name: "Crear envío de XYZ-77" }));
      return screen.findByRole("dialog", { name: "Crear envío del sobrante" });
    }

    async function llenar(dialogo: HTMLElement) {
      const bultos = within(dialogo).getByLabelText(/^Bultos presentes/);
      await userEvent.clear(bultos);
      await userEvent.type(bultos, "2");
      await userEvent.type(within(dialogo).getByLabelText(/^Destinatario/), "Ana Pérez");
      await userEvent.type(within(dialogo).getByLabelText(/^Teléfono/), "3001234567");
      await userEvent.type(within(dialogo).getByLabelText(/^Dirección/), "Calle 1 # 2-3");
      await userEvent.type(within(dialogo).getByLabelText(/^Municipio/), "Apartadó");
    }

    it("sobrante con envío: «Crear envío» desde el aviso manda los bultos presentes a la ruta del sobrante con Idempotency-Key", async () => {
      responder();
      const dialogo = await abrirEnvioDeSobrante(CAPTURA);
      const crear = within(dialogo).getByRole("button", { name: "Crear envío" });
      expect(crear).toBeDisabled();
      await llenar(dialogo);
      await userEvent.click(crear);
      await waitFor(() => expect(llamadas(ENVIO_SOBRANTE)).toHaveLength(1));
      const [envio] = llamadas(ENVIO_SOBRANTE);
      expect(envio.params.path).toEqual({ relacion_id: "r1", novedad_id: "s1" });
      expect(envio.params.header["Idempotency-Key"]).toMatch(UUID);
      expect(envio.body).toMatchObject({ bultos: 2, destinatario: "Ana Pérez", municipio: "Apartadó", referencia: null });
      expect(envio.body.hora_dispositivo).toEqual(expect.any(String));
    });

    it("sobrante con envío: el resultado muestra la guía, cada bulto con su código e «Imprimir etiquetas»; el aviso pasa a la guía", async () => {
      responder({ permisos: ["envios.recibir", "etiquetas.imprimir"] });
      const dialogo = await abrirEnvioDeSobrante(CAPTURA);
      await llenar(dialogo);
      await userEvent.click(within(dialogo).getByRole("button", { name: "Crear envío" }));
      expect(await within(dialogo).findByText("Envío creado: guía LUCG LUCG-000900")).toBeInTheDocument();
      expect(within(dialogo).getByTestId("resultado-captura")).toHaveTextContent("Bulto 1 de 2 · LUCG-000900-1");
      expect(within(dialogo).getByText("LUCG-000900-2")).toBeInTheDocument();
      await userEvent.click(within(dialogo).getByRole("button", { name: "Imprimir etiquetas" }));
      await waitFor(() => expect(llamadas(ETIQUETAS)).toHaveLength(1));
      expect(llamadas(ETIQUETAS)[0].body).toEqual({ envio_id: "e9", a_pedido: false });
      await userEvent.click(within(dialogo).getByRole("button", { name: "Listo" }));
      await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
      expect(screen.getByText("Guía LUCG-000900")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Crear envío de XYZ-77" })).not.toBeInTheDocument();
    });

    it("sobrante con envío: un 409 SOBRANTE_EN_ACTA muestra su texto y deja el formulario", async () => {
      responder();
      const dialogo = await abrirEnvioDeSobrante({});
      POST.mockImplementation(async (ruta: string) =>
        ruta === ENVIO_SOBRANTE
          ? { data: undefined, error: { title: "SOBRANTE_EN_ACTA" }, response: new Response(null, { status: 409 }) }
          : ok({}),
      );
      await llenar(dialogo);
      await userEvent.click(within(dialogo).getByRole("button", { name: "Crear envío" }));
      expect(
        await within(dialogo).findByText("El sobrante ya está en un acta: crea el envío con «Nuevo envío»."),
      ).toBeInTheDocument();
      expect(within(dialogo).getByLabelText(/^Destinatario/)).toHaveValue("Ana Pérez");
    });

    it("sobrante con envío: en la lista de la sesión, el que ya tiene envío muestra su guía y no ofrece el botón", async () => {
      responder({
        sobrantes: [
          { ...SOBRANTE, id: "s2", codigo_leido: "CON-ENVIO", envio_id: "e5", guia_lucg: "LUCG-000500" },
          { ...SOBRANTE, id: "s3", codigo_leido: "SIN-ENVIO" },
        ],
      });
      await abrir();
      expect(await screen.findByText("Sobrantes de la sesión")).toBeInTheDocument();
      expect(screen.getByText("Guía LUCG-000500")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Crear envío de CON-ENVIO" })).not.toBeInTheDocument();
      await userEvent.click(screen.getByRole("button", { name: "Crear envío de SIN-ENVIO" }));
      expect(await screen.findByRole("dialog", { name: "Crear envío del sobrante" })).toHaveTextContent("SIN-ENVIO");
    });

    it("sobrante con envío: si la API dice que la cuenta exige remitente, el diálogo lo pide desde el principio", async () => {
      // ME-03: la bodega no tiene relaciones.importar ni ve el tipo de la cuenta; lo dice el estado de la recepción.
      responder({ exigeRemitente: true, sobrantes: [SOBRANTE] });
      await abrir();
      await userEvent.click(await screen.findByRole("button", { name: "Crear envío de XYZ-77" }));
      const dialogo = await screen.findByRole("dialog", { name: "Crear envío del sobrante" });
      expect(within(dialogo).getByLabelText("Nombre del remitente")).toBeInTheDocument();
      expect(within(dialogo).getByLabelText("Teléfono del remitente")).toBeInTheDocument();
      expect(GET.mock.calls.some((c) => c[0] === "/api/v1/relaciones/cuentas")).toBe(false);
    });

    it("sobrante con envío: sin exigir remitente no muestra sus campos", async () => {
      responder({ sobrantes: [SOBRANTE] });
      await abrir();
      await userEvent.click(await screen.findByRole("button", { name: "Crear envío de XYZ-77" }));
      const dialogo = await screen.findByRole("dialog", { name: "Crear envío del sobrante" });
      expect(within(dialogo).queryByLabelText("Nombre del remitente")).not.toBeInTheDocument();
    });

    it("sobrante con envío: el remitente que pidió la API no se oculta con otro rechazo", async () => {
      responder();
      const dialogo = await abrirEnvioDeSobrante({});
      const rechazo = (title: string) =>
        POST.mockImplementation(async (ruta: string) =>
          ruta === ENVIO_SOBRANTE
            ? { data: undefined, error: { title }, response: new Response(null, { status: 422 }) }
            : ok({}),
        );
      rechazo("REMITENTE_OBLIGATORIO");
      await llenar(dialogo);
      await userEvent.click(within(dialogo).getByRole("button", { name: "Crear envío" }));
      expect(await within(dialogo).findByText("Falta el remitente")).toBeInTheDocument();
      await userEvent.type(within(dialogo).getByLabelText("Nombre del remitente"), "Quien Envía");
      rechazo("MUNICIPIO_DESCONOCIDO");
      await userEvent.click(within(dialogo).getByRole("button", { name: "Crear envío" }));
      expect(await within(dialogo).findByText("El municipio no está en la cobertura de LUCG")).toBeInTheDocument();
      expect(within(dialogo).getByLabelText("Nombre del remitente")).toHaveValue("Quien Envía");
    });

    it("a pedido: «Etiquetar a pedido» en un AMBIGUO manda a_pedido true con el bulto del candidato", async () => {
      responder({ permisos: ["envios.recibir", "etiquetas.imprimir"] });
      const candidato = { envio_id: "e1", cuenta_id: "c1", guia_lucg: "LUCG-1", estado_operativo: "GUIA_CREADA", relacion_id: "r1" };
      postear(
        [
          lectura("AMBIGUO", {
            envio_id: null,
            guia_lucg: null,
            bulto_id: null,
            candidatos: [
              { ...candidato, bulto_id: "b7", posicion: 1 },
              { ...candidato, envio_id: "e2", guia_lucg: "LUCG-2", bulto_id: null },
            ],
          }),
        ],
        { [ETIQUETAS]: new Blob() },
      );
      const campo = await abrir();
      await userEvent.type(campo, "B-1{Enter}");
      const botones = await screen.findAllByRole("button", { name: /^Etiquetar a pedido/ });
      // Solo el candidato de nivel bulto ofrece la etiqueta.
      expect(botones).toHaveLength(1);
      expect(botones[0]).toHaveAccessibleName("Etiquetar a pedido LUCG-1, bulto 1");
      await userEvent.click(botones[0]);
      await waitFor(() => expect(llamadas(ETIQUETAS)).toHaveLength(1));
      const [etiqueta] = llamadas(ETIQUETAS);
      expect(etiqueta.body).toEqual({ envio_id: "e1", bulto_ids: ["b7"], a_pedido: true });
      expect(etiqueta.params.header["Idempotency-Key"]).toMatch(UUID);
    });

    it("a pedido: una lectura RECIBIDO ofrece «Imprimir etiqueta» del bulto y muestra el rechazo de la API", async () => {
      responder({ permisos: ["envios.recibir", "etiquetas.imprimir"] });
      postear([lectura("RECIBIDO", { codigo_bulto: "C-1", posicion: "1 de 1" })]);
      const campo = await abrir();
      await userEvent.type(campo, "C-1{Enter}");
      const imprimir = await screen.findByRole("button", { name: "Imprimir etiqueta" });
      POST.mockResolvedValue({
        data: undefined,
        error: { title: "CUENTA_CON_CONECTOR" },
        response: new Response(null, { status: 409 }),
      });
      await userEvent.click(imprimir);
      expect(await screen.findByText(/La cuenta usa un conector/)).toBeInTheDocument();
      const [etiqueta] = llamadas(ETIQUETAS);
      expect(etiqueta.body).toEqual({ envio_id: "e1", bulto_ids: ["b1"], a_pedido: true });
    });

    it("a pedido: sin etiquetas.imprimir no se ofrece la etiqueta", async () => {
      responder();
      postear([lectura("RECIBIDO", { codigo_bulto: "C-1", posicion: "1 de 1" })]);
      const campo = await abrir();
      await userEvent.type(campo, "C-1{Enter}");
      await screen.findByText(/Recibido: C-1/);
      expect(screen.queryByRole("button", { name: "Imprimir etiqueta" })).not.toBeInTheDocument();
    });
  });

  it("los motivos por fila de códigos repetidos tienen texto (D-02)", () => {
    expect(textoMotivoFilaRelacion("CODIGO_EN_OTRA_FILA")).toBe(
      "Un código de bulto o la referencia se repite en otra fila del archivo",
    );
    expect(textoMotivoFilaRelacion("CODIGO_DE_OTRO_ENVIO")).toBe("La referencia ya pertenece a otro envío de la cuenta");
  });
});
