import "fake-indexeddb/auto";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { guardarBorrador } from "../cola/borrador";
import type { ResultadoGps } from "../cola/gps";
import type { DatosNovedad } from "../cola/novedad";
import { db, type BultoRuta, type RutaGuardada } from "../db";
import { hoyBogota, sumarDias } from "../hoja/formato";
import Novedad from "./Novedad";

const simulado = vi.hoisted(() => ({ registrarNovedad: vi.fn(), tomarPosicion: vi.fn() }));

vi.mock("../lib", () => ({ supabase: {}, api: {} }));
vi.mock("../cola/sync", () => ({ sincronizar: vi.fn(), cicloCompleto: vi.fn() }));
vi.mock("../cola/novedad", () => ({ registrarNovedad: simulado.registrarNovedad }));
vi.mock("../cola/gps", () => ({ tomarPosicion: simulado.tomarPosicion }));
vi.mock("../cola/fotos", () => ({
  comprimir: vi.fn(async () => new ArrayBuffer(8)),
  textoMarca: (guia: string) => `${guia} · marca`,
}));

const FECHA = "2026-12-17";
type Parada = RutaGuardada["paradas"][number];
type Causa = NonNullable<RutaGuardada["causas"]>[number];
type Hoja = NonNullable<RutaGuardada["hoja"]>;

const CAUSAS: Causa[] = [
  { codigo: "AUSENTE", nombre: "Destinatario ausente", categoria: "Destinatario", exige_foto: true, exige_nota: false },
  { codigo: "DANO", nombre: "Bulto dañado", categoria: "Novedad", exige_foto: true, exige_nota: true },
  { codigo: "OTRO", nombre: "Otra causa", categoria: "Otros", exige_foto: false, exige_nota: true },
  { codigo: "REPROGRAMADO_DESTINATARIO", nombre: "El destinatario pidió otra fecha", categoria: "Destinatario", exige_foto: false, exige_nota: false },
];

const PARADA: Parada = {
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
  reglas_entrega: { evidencias_requeridas: ["foto"], receptores: [{ codigo: "DESTINATARIO", nombre: "Destinatario" }], firma_requerida: false, recaudo_permitido: false },
  mapa: null,
  intentos_usados: 0,
  intentos_maximo: 3,
  intentos_agotados: false,
  fecha_acordada: null,
  bultos: [
    { bulto_id: "b1", codigo_mostrado: "LUCG000000001-01", posicion: "1 de 3", estado: "EN_RUTA" },
    { bulto_id: "b2", codigo_mostrado: "LUCG000000001-02", posicion: "2 de 3", estado: "CON_NOVEDAD" },
    { bulto_id: "b3", codigo_mostrado: "LUCG000000001-03", posicion: "3 de 3", estado: "ENTREGADO" },
  ],
};

const bulto = (id: string, estado_local: BultoRuta["estado_local"]): BultoRuta => ({
  bulto_id: id,
  fecha: FECHA,
  envio_id: "e1",
  guia: "LUCG000000001",
  codigo_mostrado: `LUCG000000001-0${id.slice(1)}`,
  posicion: `${id.slice(1)} de 3`,
  estado: "EN_RUTA",
  estado_local,
});

const EN_CURSO: Hoja = { id: "h1", numero: 1, estado: "EN_CURSO", vehiculo_placa: "ABC123" };

async function guardarRuta({
  bultos = [bulto("b1", "en_ruta"), bulto("b2", "con_novedad"), bulto("b3", "entregado")],
  hoja = EN_CURSO,
  causas = CAUSAS,
  parada = PARADA,
}: { bultos?: BultoRuta[]; hoja?: Hoja; causas?: Causa[] | null; parada?: Parada } = {}) {
  await db.rutas.put({ fecha: FECHA, version: "v1", generada_en: `${FECHA}T12:00:00Z`, descargada_en: `${FECHA}T12:01:00Z`, hoja, paradas: [parada], causas: causas ?? undefined });
  await db.bultos_ruta.bulkPut(bultos);
}

function montar() {
  return render(
    <MemoryRouter initialEntries={["/parada/e1/novedad"]}>
      <Routes>
        <Route path="/parada/:envioId/novedad" element={<Novedad />} />
        <Route path="/parada/:envioId" element={<p>Pantalla de la parada</p>} />
        <Route path="/" element={<p>Mi hoja de prueba</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

const guardarBoton = () => screen.findByRole("button", { name: "Guardar novedad" });
const enviado = (): DatosNovedad => simulado.registrarNovedad.mock.calls[0][0] as DatosNovedad;

async function elegir(nombre: string) {
  await userEvent.click(await screen.findByRole("radio", { name: new RegExp(nombre) }));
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

beforeEach(async () => {
  simulado.registrarNovedad.mockReset().mockResolvedValue("novedad-1");
  simulado.tomarPosicion.mockReset().mockResolvedValue({ lat: 7.88, lon: -76.63, precision_m: 9, hora: `${FECHA}T15:00:00.000Z` } satisfies ResultadoGps);
  vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => {});
  globalThis.URL.createObjectURL = vi.fn(() => "blob:x");
  globalThis.URL.revokeObjectURL = vi.fn();
  if (!db.isOpen()) await db.open();
  await Promise.all([db.rutas.clear(), db.bultos_ruta.clear(), db.borradores.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("Novedad (R44, D-01, D-02, D-08)", () => {
  it("lista las causas de la ruta con su categoría; AUSENTE pide fotos con la guía de la fachada", async () => {
    await guardarRuta();
    montar();
    expect(await screen.findByText("¿Por qué no se entregó?")).toBeInTheDocument();
    for (const c of CAUSAS) expect(screen.getByRole("radio", { name: new RegExp(c.nombre) })).toBeInTheDocument();
    expect(screen.getAllByText("Destinatario")).toHaveLength(2);
    expect(screen.queryByRole("button", { name: "Tomar foto" })).not.toBeInTheDocument();
    await elegir("Destinatario ausente");
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    expect(screen.getByText("Toma la fachada o la puerta, sin rostros ni documentos.")).toBeInTheDocument();
    expect(screen.getByLabelText("Observación (opcional)")).toBeInTheDocument();
  });

  it("DANO muestra la guía del bulto dañado; OTRO pide «Observación» obligatoria; REPROGRAMADO_DESTINATARIO no pide nada", async () => {
    await guardarRuta();
    montar();
    await elegir("Bulto dañado");
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    expect(screen.getByText("Toma el bulto dañado, sin rostros ni documentos.")).toBeInTheDocument();
    await elegir("Otra causa");
    expect(screen.queryByRole("button", { name: "Tomar foto" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Observación")).toBeInTheDocument();
    await elegir("El destinatario pidió otra fecha");
    expect(screen.queryByRole("button", { name: "Tomar foto" })).not.toBeInTheDocument();
    expect(screen.getByLabelText("Observación (opcional)")).toBeInTheDocument();
    await userEvent.click(await guardarBoton());
    expect(simulado.registrarNovedad).toHaveBeenCalledTimes(1);
    expect(enviado()).toMatchObject({ causa: "REPROGRAMADO_DESTINATARIO", fotos: [], nota: null });
  });

  it("sin causa avisa «Elige una causa.» junto al campo, enfoca la causa y no encola", async () => {
    await guardarRuta();
    montar();
    await userEvent.click(await guardarBoton());
    expect(await screen.findByText("Elige una causa.")).toBeInTheDocument();
    expect(document.activeElement?.getAttribute("role")).toBe("radio");
    expect(simulado.registrarNovedad).not.toHaveBeenCalled();
  });

  it("causa con foto exigida y sin foto: «Toma al menos una foto.» y no encola", async () => {
    await guardarRuta();
    montar();
    await elegir("Destinatario ausente");
    await userEvent.click(await guardarBoton());
    expect(await screen.findByText("Toma al menos una foto.")).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Tomar foto" }));
    expect(simulado.registrarNovedad).not.toHaveBeenCalled();
  });

  it("causa con nota exigida y sin nota: «Escribe la observación.», foco en el campo y no encola", async () => {
    await guardarRuta();
    montar();
    await elegir("Otra causa");
    await userEvent.click(await guardarBoton());
    expect(await screen.findByText("Escribe la observación.")).toBeInTheDocument();
    expect(document.activeElement).toBe(screen.getByLabelText("Observación"));
    expect(simulado.registrarNovedad).not.toHaveBeenCalled();
  });

  it("con todo válido encola la novedad de los bultos en ruta o con novedad, muestra «Novedad guardada.» y vuelve a la parada", async () => {
    await guardarRuta();
    montar();
    await elegir("Destinatario ausente");
    await tomarFoto();
    await userEvent.type(screen.getByLabelText("Observación (opcional)"), "  Nadie abrió  ");
    await waitFor(() => expect(screen.getByText(/Ubicación ± 9 m/)).toBeInTheDocument());
    await userEvent.click(await guardarBoton());
    expect(simulado.registrarNovedad).toHaveBeenCalledTimes(1);
    const d = enviado();
    expect(d.envio_id).toBe("e1");
    expect(d.bultos).toEqual(["b1", "b2"]);
    expect(d.causa).toBe("AUSENTE");
    expect(d.nota).toBe("Nadie abrió");
    expect(d.fotos).toHaveLength(1);
    expect(d.ubicacion).toEqual({ lat: 7.88, lon: -76.63, precision_m: 9, hora: `${FECHA}T15:00:00.000Z` });
    expect(d.fecha_acordada).toBeUndefined();
    expect(d.reprogramar).toBeUndefined();
    expect(await screen.findByText("Novedad guardada.")).toBeInTheDocument();
    expect(await screen.findByText("Pantalla de la parada", {}, { timeout: 4000 })).toBeInTheDocument();
  });

  it("sin permiso de ubicación guarda igual con la falta SIN_PERMISO", async () => {
    simulado.tomarPosicion.mockResolvedValue({ falta: "SIN_PERMISO" } satisfies ResultadoGps);
    await guardarRuta();
    montar();
    await elegir("El destinatario pidió otra fecha");
    expect(await screen.findByText("Sin ubicación: la novedad se guarda igual.")).toBeInTheDocument();
    await userEvent.click(await guardarBoton());
    expect(enviado().ubicacion).toEqual({ falta: "SIN_PERMISO" });
  });

  it("con la hoja CERRADA no pide la ubicación y dice que no hay bultos para reportar (D-12)", async () => {
    await guardarRuta({ hoja: { ...EN_CURSO, estado: "CERRADA" } });
    montar();
    expect(await screen.findByText("No hay bultos para reportar")).toBeInTheDocument();
    expect(screen.getByText(/Tu hoja ya está cerrada/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar novedad" })).not.toBeInTheDocument();
    expect(simulado.tomarPosicion).not.toHaveBeenCalled();
  });

  it("sin bultos en ruta (ruta sin iniciar) no pide la ubicación y no ofrece guardar", async () => {
    await guardarRuta({ bultos: [bulto("b1", "recibido"), bulto("b2", "recibido"), bulto("b3", "entregado")] });
    montar();
    expect(await screen.findByText("No hay bultos para reportar")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar novedad" })).not.toBeInTheDocument();
    expect(simulado.tomarPosicion).not.toHaveBeenCalled();
  });

  it("«Acordé otra fecha» con fecha manda fecha_acordada; sin fecha, reprogramar (D-08); max = reprogramar_hasta (D-15)", async () => {
    const hoy = hoyBogota();
    const hasta = sumarDias(hoy, 3);
    await guardarRuta({ parada: { ...PARADA, reprogramar_hasta: hasta } });
    montar();
    await elegir("El destinatario pidió otra fecha");
    await userEvent.click(screen.getByRole("checkbox", { name: "Acordé otra fecha" }));
    const campo = screen.getByLabelText("Fecha acordada");
    expect(campo).toHaveAttribute("min", hoy);
    expect(campo).toHaveAttribute("max", hasta);
    expect(screen.queryByText("La nueva fecha la decide el coordinador.")).toBeNull();
    await userEvent.click(await guardarBoton());
    expect(enviado()).toMatchObject({ reprogramar: true });
    expect(enviado().fecha_acordada).toBeUndefined();
  });

  it("una fecha acordada dentro de reprogramar_hasta viaja; una posterior avisa y no encola (D-15)", async () => {
    const hoy = hoyBogota();
    await guardarRuta({ parada: { ...PARADA, reprogramar_hasta: sumarDias(hoy, 3) } });
    montar();
    await elegir("El destinatario pidió otra fecha");
    await userEvent.click(screen.getByRole("checkbox", { name: "Acordé otra fecha" }));
    fireEvent.change(screen.getByLabelText("Fecha acordada"), { target: { value: sumarDias(hoy, 4) } });
    await userEvent.click(await guardarBoton());
    expect(await screen.findByText(/Elige una fecha entre hoy y el/)).toBeInTheDocument();
    expect(simulado.registrarNovedad).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Fecha acordada"), { target: { value: sumarDias(hoy, 2) } });
    await userEvent.click(await guardarBoton());
    expect(enviado()).toMatchObject({ fecha_acordada: sumarDias(hoy, 2) });
    expect(enviado().reprogramar).toBeUndefined();
  });

  it("una ruta guardada sin causas pide descargarla otra vez", async () => {
    await guardarRuta({ causas: null });
    montar();
    expect(await screen.findByText(/Descarga la ruta otra vez para reportar la novedad/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar novedad" })).not.toBeInTheDocument();
  });

  it("si el teléfono no pudo guardar, avisa con «Reintentar»", async () => {
    simulado.registrarNovedad.mockRejectedValueOnce(new Error("FOTO_NO_GUARDADA"));
    await guardarRuta();
    montar();
    await elegir("El destinatario pidió otra fecha");
    await userEvent.click(await guardarBoton());
    expect(await screen.findByText(/No pudimos guardar la novedad en el teléfono/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Novedad guardada.")).toBeInTheDocument();
  });

  it("sumarDias cruza meses y años sin depender de la zona", () => {
    expect(sumarDias("2026-12-28", 7)).toBe("2027-01-04");
    expect(sumarDias("2026-02-27", 2)).toBe("2026-03-01");
  });

  describe("fecha acordada sin reprogramar_hasta: la decide el coordinador (3.5, D-15)", () => {
    it("reprogramar_hasta null: la casilla sigue, no hay selector de fecha y guarda reprogramar sin fecha_acordada", async () => {
      await guardarRuta({ parada: { ...PARADA, reprogramar_hasta: null } });
      montar();
      await elegir("El destinatario pidió otra fecha");
      expect(screen.queryByText("La nueva fecha la decide el coordinador.")).toBeNull();
      await userEvent.click(screen.getByRole("checkbox", { name: "Acordé otra fecha" }));
      expect(screen.queryByLabelText("Fecha acordada")).toBeNull();
      expect(screen.getByText("La nueva fecha la decide el coordinador.")).toBeInTheDocument();
      await userEvent.click(await guardarBoton());
      expect(simulado.registrarNovedad).toHaveBeenCalledTimes(1);
      expect(enviado()).toMatchObject({ reprogramar: true });
      expect(enviado().fecha_acordada).toBeUndefined();
    });

    it("ruta descargada antes de 3.5 (sin el campo): igual que null, reprogramar sin fecha", async () => {
      await guardarRuta();
      montar();
      await elegir("El destinatario pidió otra fecha");
      await userEvent.click(screen.getByRole("checkbox", { name: "Acordé otra fecha" }));
      expect(screen.queryByLabelText("Fecha acordada")).toBeNull();
      expect(screen.getByText("La nueva fecha la decide el coordinador.")).toBeInTheDocument();
      await userEvent.click(await guardarBoton());
      expect(enviado()).toMatchObject({ reprogramar: true });
      expect(enviado().fecha_acordada).toBeUndefined();
    });

    it("un borrador con fecha y una ruta sin reprogramar_hasta no manda la fecha: reprogramar", async () => {
      await guardarRuta({ parada: { ...PARADA, reprogramar_hasta: null } });
      await guardarBorrador(`novedad:${FECHA}:e1`, { causa: "REPROGRAMADO_DESTINATARIO", nota: "", fotos: [], acordo: true, fecha: sumarDias(hoyBogota(), 2) });
      montar();
      expect(await screen.findByText("La nueva fecha la decide el coordinador.")).toBeInTheDocument();
      await userEvent.click(await guardarBoton());
      expect(enviado()).toMatchObject({ reprogramar: true });
      expect(enviado().fecha_acordada).toBeUndefined();
    });
  });
});
