import "fake-indexeddb/auto";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DatosEntrega } from "../cola/entrega";
import type { ResultadoGps } from "../cola/gps";
import { db, type BultoRuta, type EventoPendiente, type RutaGuardada } from "../db";
import Entrega from "./Entrega";

const simulado = vi.hoisted(() => ({
  registrarEntrega: vi.fn(),
  tomarPosicion: vi.fn(),
  firmaVacia: true,
}));

vi.mock("../lib", () => ({ supabase: {}, api: {} }));
vi.mock("../cola/sync", () => ({ sincronizar: vi.fn(), cicloCompleto: vi.fn() }));
// `cobraRecaudo` es el real (lee Dexie): la pantalla y la cola deciden el cobro con la misma regla.
vi.mock("../cola/entrega", async (original) => ({
  ...(await original<typeof import("../cola/entrega")>()),
  registrarEntrega: simulado.registrarEntrega,
}));
vi.mock("../cola/gps", () => ({ tomarPosicion: simulado.tomarPosicion }));
vi.mock("../cola/fotos", () => ({
  comprimir: vi.fn(async () => new ArrayBuffer(8)),
  textoMarca: (guia: string) => `${guia} · marca`,
}));
vi.mock("signature_pad", () => ({
  default: class {
    isEmpty = () => simulado.firmaVacia;
    toData = () => (simulado.firmaVacia ? [] : [{ points: [{ x: 1, y: 1 }] }]);
    fromData = vi.fn();
    clear = vi.fn();
    off = vi.fn();
    addEventListener = vi.fn();
    removeEventListener = vi.fn();
  },
}));

const FECHA = "2026-12-17";
type Parada = RutaGuardada["paradas"][number];

const RECEPTORES = [
  { codigo: "DESTINATARIO", nombre: "Destinatario" },
  { codigo: "PORTERIA", nombre: "Portería" },
];

function parada(extra: Partial<Parada> = {}): Parada {
  return {
    envio_id: "e1",
    guia_lucg: "LUCG000000001",
    cuenta: "IMILE",
    destinatario: "Ana Gómez",
    telefono: null,
    whatsapp: null,
    direccion: "Calle 1",
    municipio: "Apartadó",
    zona: null,
    indicaciones: null,
    recaudo: null,
    estado_recaudo: "NO_APLICA",
    reglas_entrega: { evidencias_requeridas: ["foto"], receptores: [RECEPTORES[0]], firma_requerida: false, recaudo_permitido: false },
    mapa: null,
    intentos_usados: 0,
    intentos_maximo: 3,
    intentos_agotados: false,
    fecha_acordada: null,
    bultos: [{ bulto_id: "b1", codigo_mostrado: "LUCG000000001-01", posicion: "1 de 1", estado: "EN_RUTA" }],
    ...extra,
  };
}

const bulto = (id: string, estado_local: BultoRuta["estado_local"] = "en_ruta"): BultoRuta => ({
  bulto_id: id,
  fecha: FECHA,
  envio_id: "e1",
  guia: "LUCG000000001",
  codigo_mostrado: `LUCG000000001-0${id.slice(1)}`,
  posicion: `${id.slice(1)} de 2`,
  estado: "EN_RUTA",
  estado_local,
});

async function guardarRuta(p: Parada, bultos: BultoRuta[] = [bulto("b1")], hoja: RutaGuardada["hoja"] = null) {
  await db.rutas.put({ fecha: FECHA, version: "v1", generada_en: `${FECHA}T12:00:00Z`, descargada_en: `${FECHA}T12:01:00Z`, hoja, paradas: [p] });
  await db.bultos_ruta.bulkPut(bultos);
}

function montar() {
  return render(
    <MemoryRouter initialEntries={["/parada/e1/entrega"]}>
      <Routes>
        <Route path="/parada/:envioId/entrega" element={<Entrega />} />
        <Route path="/" element={<p>Mi hoja de prueba</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

const guardarBoton = () => screen.findByRole("button", { name: "Guardar entrega" });

async function llenar({ receptor = "Destinatario", nombre = "Ana Gómez", documento = "1234567" } = {}) {
  await userEvent.click(await screen.findByRole("radio", { name: receptor }));
  if (nombre) await userEvent.type(screen.getByLabelText("Nombre de quien recibe"), nombre);
  await userEvent.click(screen.getByRole("radio", { name: /Cédula de ciudadanía/ }));
  if (documento) await userEvent.type(screen.getByLabelText("Número de documento"), documento);
}

async function tomarFoto() {
  await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
  const guia = screen.queryByRole("button", { name: "Entendido, tomar foto" });
  if (guia) await userEvent.click(guia);
  await act(async () => {
    fireEvent.change(screen.getByTestId("entrada-foto"), { target: { files: [new File([new Uint8Array([1])], "f.jpg", { type: "image/jpeg", lastModified: Date.now() })] } });
  });
  await screen.findByRole("img", { name: /Foto/ });
}

async function guardar() {
  const b = await guardarBoton();
  await waitFor(() => expect(b).not.toHaveAttribute("aria-busy"));
  await userEvent.click(b);
}

const enviado = (): DatosEntrega => simulado.registrarEntrega.mock.calls[0][0] as DatosEntrega;

beforeEach(async () => {
  simulado.registrarEntrega.mockReset().mockResolvedValue("item-1");
  simulado.tomarPosicion.mockReset().mockResolvedValue({ lat: 7.88, lon: -76.63, precision_m: 12.4, hora: `${FECHA}T15:00:00.000Z` } satisfies ResultadoGps);
  simulado.firmaVacia = true;
  vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => {});
  globalThis.URL.createObjectURL = vi.fn(() => "blob:x");
  globalThis.URL.revokeObjectURL = vi.fn();
  if (!db.isOpen()) await db.open();
  await Promise.all([db.rutas.clear(), db.bultos_ruta.clear(), db.eventos_pendientes.clear(), db.borradores.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Entrega (R42)", () => {
  it("un bulto con foto: sin casillas ni firma; guarda con el bulto, el receptor y la ubicación", async () => {
    await guardarRuta(parada());
    montar();
    await guardarBoton();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.queryByText("Firma de quien recibe")).not.toBeInTheDocument();
    await llenar();
    await tomarFoto();
    await guardar();
    expect(simulado.registrarEntrega).toHaveBeenCalledTimes(1);
    const d = enviado();
    expect(d.envio_id).toBe("e1");
    expect(d.bultos).toEqual(["b1"]);
    expect(d.receptor).toEqual({ tipo: "DESTINATARIO", nombre: "Ana Gómez", documento_tipo: "CC", documento: "1234567" });
    expect(d.ubicacion).toEqual({ lat: 7.88, lon: -76.63, precision_m: 12.4, hora: `${FECHA}T15:00:00.000Z` });
    expect(d.fotos).toHaveLength(1);
    expect(d.firma).toBeNull();
    expect(d.recaudo).toBe(false);
    expect(await screen.findByText("Entregada · por subir")).toBeInTheDocument();
  });

  it("dos bultos vienen marcados; desmarcar uno avisa la entrega parcial y envía solo el marcado", async () => {
    await guardarRuta(parada(), [bulto("b1"), bulto("b2", "en_ruta_pendiente")]);
    montar();
    await guardarBoton();
    const casillas = screen.getAllByRole("checkbox");
    expect(casillas).toHaveLength(2);
    casillas.forEach((c) => expect(c).toBeChecked());
    await userEvent.click(screen.getByLabelText(/LUCG000000001-02/));
    expect(screen.getByText(/Entrega parcial: 1 de 2 bultos/)).toBeInTheDocument();
    await llenar();
    await tomarFoto();
    await guardar();
    expect(enviado().bultos).toEqual(["b1"]);
  });

  it("solo ofrece los receptores de reglas_entrega", async () => {
    const reglas = { ...parada().reglas_entrega, receptores: RECEPTORES };
    await guardarRuta(parada({ reglas_entrega: reglas }));
    montar();
    await guardarBoton();
    expect(screen.getByRole("radio", { name: "Destinatario" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Portería" })).toBeInTheDocument();
    expect(screen.queryByRole("radio", { name: /Vecino/ })).not.toBeInTheDocument();
    // 2 receptores + 6 tipos de documento.
    expect(screen.getAllByRole("radio")).toHaveLength(8);
  });

  it("sin documento: error en el campo y foco en él; con 2 caracteres también", async () => {
    await guardarRuta(parada());
    montar();
    await llenar({ documento: "" });
    await tomarFoto();
    await guardar();
    const campo = screen.getByLabelText("Número de documento");
    expect(await screen.findByText("Escribe el número de documento.")).toBeInTheDocument();
    expect(campo).toHaveFocus();
    await userEvent.type(campo, "12");
    await guardar();
    expect(await screen.findByText("El documento lleva de 3 a 20 letras o números.")).toBeInTheDocument();
    expect(campo).toHaveFocus();
    expect(simulado.registrarEntrega).not.toHaveBeenCalled();
  });

  it("con foto exigida y sin foto: «Falta la foto»", async () => {
    await guardarRuta(parada());
    montar();
    await llenar();
    await guardar();
    expect(await screen.findByText("Falta la foto.")).toBeInTheDocument();
    expect(simulado.registrarEntrega).not.toHaveBeenCalled();
  });

  it("con firma exigida: vacía da «Falta la firma»; firmada viaja como JPEG", async () => {
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ scale: vi.fn(), fillRect: vi.fn(), drawImage: vi.fn() } as never);
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => cb({ arrayBuffer: async () => new ArrayBuffer(5) } as Blob));
    await guardarRuta(parada({ reglas_entrega: { evidencias_requeridas: ["firma"], receptores: [RECEPTORES[0]], firma_requerida: true, recaudo_permitido: false } }));
    montar();
    await llenar();
    await guardar();
    expect(await screen.findByText("Falta la firma.")).toBeInTheDocument();
    expect(simulado.registrarEntrega).not.toHaveBeenCalled();
    simulado.firmaVacia = false;
    await guardar();
    await waitFor(() => expect(simulado.registrarEntrega).toHaveBeenCalledTimes(1));
    expect(enviado().firma?.byteLength).toBe(5);
    expect(enviado().fotos).toEqual([]);
  });

  it("envía el documento normalizado y el nombre recortado", async () => {
    await guardarRuta(parada());
    montar();
    await llenar({ nombre: "  Ana Gómez  ", documento: "1.234.567-8" });
    await tomarFoto();
    await guardar();
    expect(enviado().receptor.documento).toBe("12345678");
    expect(enviado().receptor.nombre).toBe("Ana Gómez");
  });

  it("documento «1 234 567» se normaliza; «12/34» y un nombre de 1 carácter dan error", async () => {
    await guardarRuta(parada());
    montar();
    await llenar({ nombre: "A", documento: "12/34" });
    await tomarFoto();
    await guardar();
    expect(await screen.findByText(/El nombre debe tener entre 2 y 120/)).toBeInTheDocument();
    expect(screen.getByText("El documento lleva de 3 a 20 letras o números.")).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre de quien recibe")).toHaveFocus();
    await userEvent.type(screen.getByLabelText("Nombre de quien recibe"), "na");
    const doc = screen.getByLabelText("Número de documento");
    await userEvent.clear(doc);
    await userEvent.type(doc, "1 234 567");
    await guardar();
    expect(enviado().receptor.documento).toBe("1234567");
  });

  it("observaciones con maxLength 500 y contador", async () => {
    await guardarRuta(parada());
    montar();
    const area = await screen.findByLabelText(/Observaciones/);
    expect(area).toHaveAttribute("maxLength", "500");
    expect(screen.getByLabelText("Nombre de quien recibe")).toHaveAttribute("maxLength", "120");
    fireEvent.change(area, { target: { value: "Dejado en portería" } });
    expect(screen.getByText("18 de 500")).toBeInTheDocument();
  });

  it("ruta guardada sin reglas_entrega (app de 3.2): pide descargarla otra vez, sin guardar", async () => {
    const vieja = parada();
    delete (vieja as Partial<Parada>).reglas_entrega;
    await guardarRuta(vieja);
    montar();
    expect(await screen.findByText(/Descarga la ruta otra vez para entregar/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Mi hoja/ })).toHaveAttribute("href", "/");
    expect(screen.queryByRole("button", { name: "Guardar entrega" })).not.toBeInTheDocument();
  });

  it("recaudo PENDIENTE: casilla fija «Recibí $ 50.000 en efectivo» obligatoria y sin campo de valor", async () => {
    await guardarRuta(parada({ recaudo: "50000.00", estado_recaudo: "PENDIENTE" }));
    montar();
    const casilla = await screen.findByRole("checkbox", { name: /Recibí \$\s50\.000 en efectivo/ });
    expect(casilla).not.toBeChecked();
    expect(screen.queryByLabelText(/Valor recibido/)).not.toBeInTheDocument();
    expect(screen.queryByRole("spinbutton")).not.toBeInTheDocument();
    await llenar();
    await tomarFoto();
    await guardar();
    expect(await screen.findByText("Confirma que recibiste el dinero.")).toBeInTheDocument();
    expect(simulado.registrarEntrega).not.toHaveBeenCalled();
    await userEvent.click(casilla);
    await guardar();
    expect(enviado().recaudo).toBe(true);
  });

  it("recaudo COBRADO: la casilla no aparece", async () => {
    await guardarRuta(parada({ recaudo: "50000.00", estado_recaudo: "COBRADO" }));
    montar();
    await guardarBoton();
    expect(screen.queryByText(/Recibí/)).not.toBeInTheDocument();
  });

  describe("segunda parcial sin cobro", () => {
    const conCobro = () => parada({ recaudo: "50000.00", estado_recaudo: "PENDIENTE" });

    it("segunda parcial sin cobro: otro bulto del envío ya entregado_pendiente", async () => {
      await guardarRuta(conCobro(), [bulto("b1", "entregado_pendiente"), bulto("b2")]);
      montar();
      await guardarBoton();
      await waitFor(() => expect(screen.getByRole("button", { name: "Guardar entrega" })).not.toHaveAttribute("aria-busy"));
      expect(screen.queryByText(/Recibí/)).not.toBeInTheDocument();
    });

    it("segunda parcial sin cobro: la primera entrega con recaudo sigue en cola", async () => {
      const item: EventoPendiente = {
        id: "i1",
        usuario_id: "U1",
        tipo: "ENTREGA",
        fecha: FECHA,
        seq: 1,
        hora_dispositivo: `${FECHA}T14:00:00.000Z`,
        payload: { envio_id: "e1", bultos: ["b0"], recaudo: "50000.00" },
        guia: "LUCG000000001",
        codigo_mostrado: "LUCG000000001-00",
        estado: "pendiente",
        intentos: 0,
      };
      await db.eventos_pendientes.add(item);
      await guardarRuta(conCobro(), [bulto("b1"), bulto("b2")]);
      montar();
      await guardarBoton();
      await waitFor(() => expect(screen.getByRole("button", { name: "Guardar entrega" })).not.toHaveAttribute("aria-busy"));
      expect(screen.queryByText(/Recibí/)).not.toBeInTheDocument();
    });
  });

  it("ubicación: «Buscando ubicación…» y, sin permiso, la entrega se guarda igual", async () => {
    let resolver: (r: ResultadoGps) => void = () => {};
    simulado.tomarPosicion.mockReturnValue(new Promise<ResultadoGps>((r) => (resolver = r)));
    await guardarRuta(parada());
    montar();
    expect(await screen.findByText("Buscando ubicación…")).toBeInTheDocument();
    await act(async () => resolver({ falta: "SIN_PERMISO" }));
    expect(screen.getByText("Sin ubicación: la entrega se guarda igual.")).toBeInTheDocument();
    await llenar();
    await tomarFoto();
    const b = await guardarBoton();
    expect(b).toBeEnabled();
    await guardar();
    expect(enviado().ubicacion).toEqual({ falta: "SIN_PERMISO" });
  });

  it("guarda el borrador antes de la cámara y lo restaura al volver", async () => {
    await guardarRuta(parada());
    const { unmount } = montar();
    await llenar({ documento: "98765" });
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    await userEvent.click(screen.getByRole("button", { name: "Entendido, tomar foto" }));
    await waitFor(async () =>
      expect(await db.borradores.get(`entrega:${FECHA}:e1`)).toMatchObject({ usuario_id: "U1", datos: { documento: "98765", receptor: "DESTINATARIO" } }),
    );
    unmount();
    montar();
    await waitFor(() => expect(screen.getByLabelText("Número de documento")).toHaveValue("98765"));
    expect(screen.getByLabelText("Nombre de quien recibe")).toHaveValue("Ana Gómez");
    expect(screen.getByRole("radio", { name: "Destinatario" })).toBeChecked();
  });

  it("CR-01: el borrador de otro usuario no se restaura y se borra", async () => {
    await guardarRuta(parada());
    const datosAjenos = { desmarcados: [], receptor: "DESTINATARIO", nombre: "Otra", documento_tipo: "CC", documento: "55555", observaciones: "", fotos: [], firma: [], recibido: false };
    await db.borradores.put({ id: `entrega:${FECHA}:e1`, usuario_id: "U2", actualizado_en: new Date().toISOString(), datos: datosAjenos });
    montar();
    await screen.findByRole("radio", { name: "Destinatario" });
    await waitFor(async () => expect(await db.borradores.get(`entrega:${FECHA}:e1`)).toBeUndefined());
    expect(screen.getByLabelText("Número de documento")).toHaveValue("");
    expect(screen.getByLabelText("Nombre de quien recibe")).toHaveValue("");
  });

  it("si guardar falla avisa con «Reintentar» y no marca la entrega", async () => {
    simulado.registrarEntrega.mockRejectedValueOnce(new Error("BULTO_NO_EN_RUTA"));
    await guardarRuta(parada());
    montar();
    await llenar();
    await tomarFoto();
    await guardar();
    expect(await screen.findByText(/No pudimos guardar la entrega/)).toBeInTheDocument();
    expect(screen.queryByText("Entregada · por subir")).not.toBeInTheDocument();
  });

  it("parada que no está en la ruta: estado vacío con enlace a «Mi hoja»", async () => {
    await guardarRuta(parada({ envio_id: "otro" }), []);
    montar();
    expect(await screen.findByText("Esta parada no está en tu ruta")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Mi hoja/ })).toHaveAttribute("href", "/");
  });

  describe("IN-02, D-03 y D-12 (3.4)", () => {
    it("sin bultos en ruta no pide la ubicación", async () => {
      await guardarRuta(parada(), [bulto("b1", "recibido")]);
      montar();
      expect(await screen.findByText("No hay bultos en ruta para entregar")).toBeInTheDocument();
      expect(simulado.tomarPosicion).not.toHaveBeenCalled();
    });

    it("con la hoja CERRADA no ofrece entregar ni pide la ubicación", async () => {
      await guardarRuta(parada(), [bulto("b1")], { id: "h1", numero: 1, estado: "CERRADA", vehiculo_placa: "ABC123" });
      montar();
      expect(await screen.findByText(/Tu hoja ya está cerrada/)).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: "Guardar entrega" })).not.toBeInTheDocument();
      expect(simulado.tomarPosicion).not.toHaveBeenCalled();
    });

    it("después de una novedad sigue entregando el bulto que tiene el repartidor (reintento del mismo día)", async () => {
      await guardarRuta(parada(), [bulto("b1", "con_novedad"), bulto("b2", "novedad_pendiente")], { id: "h1", numero: 1, estado: "EN_CURSO", vehiculo_placa: "ABC123" });
      montar();
      await guardarBoton();
      expect(screen.getAllByRole("checkbox")).toHaveLength(2);
      expect(simulado.tomarPosicion).toHaveBeenCalledTimes(1);
      await llenar();
      await tomarFoto();
      await guardar();
      expect(enviado().bultos).toEqual(["b1", "b2"]);
    });
  });
});
