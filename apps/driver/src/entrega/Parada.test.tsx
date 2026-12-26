import "fake-indexeddb/auto";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db, type BultoRuta, type RutaGuardada } from "../db";
import Parada from "./Parada";

// La ruta guardada importa consultas, que crea el cliente de Supabase: aquí no hace falta (la pantalla no llama a la API).
const simulado = vi.hoisted(() => ({ GET: vi.fn(), POST: vi.fn() }));
vi.mock("../lib", () => ({ supabase: {}, api: { GET: simulado.GET, POST: simulado.POST } }));

const FECHA = "2026-12-16";
type ParadaRuta = RutaGuardada["paradas"][number];

const PARADA: ParadaRuta = {
  envio_id: "e1",
  guia_lucg: "LUCG000000001",
  cuenta: "Aliado",
  destinatario: "Ana Gómez",
  telefono: "+573001234567",
  whatsapp: "573001234567",
  direccion: "Calle 1",
  municipio: "Apartadó",
  zona: "Centro",
  indicaciones: "Casa azul",
  recaudo: null,
  estado_recaudo: "NO_APLICA",
  reglas_entrega: { evidencias_requeridas: ["foto"], receptores: [{ codigo: "DESTINATARIO", nombre: "Destinatario" }], firma_requerida: false, recaudo_permitido: false },
  mapa: "https://www.google.com/maps/search/?api=1&query=Calle%201",
  intentos_usados: 0,
  intentos_maximo: 3,
  intentos_agotados: false,
  fecha_acordada: null,
  fecha_limite: null,
  amarillo_desde: null,
  bultos: [
    { bulto_id: "b1", codigo_mostrado: "LUCG000000001-01", posicion: "1 de 2", estado: "EN_PODER_REPARTIDOR" },
    { bulto_id: "b2", codigo_mostrado: "LUCG000000001-02", posicion: "2 de 2", estado: "EN_PODER_REPARTIDOR" },
  ],
};

type EstadoHoja = NonNullable<RutaGuardada["hoja"]>["estado"];

async function guardar(estados: BultoRuta["estado_local"][], parada: ParadaRuta = PARADA, hoja: EstadoHoja = "EN_CURSO") {
  await db.rutas.put({
    fecha: FECHA,
    version: "v1",
    generada_en: `${FECHA}T12:00:00.000Z`,
    descargada_en: `${FECHA}T12:30:00.000Z`,
    hoja: { id: "h1", numero: 1, estado: hoja, vehiculo_placa: "ABC123" },
    paradas: [parada],
  });
  await db.bultos_ruta.bulkPut(
    parada.bultos.map((b, i) => ({
      bulto_id: b.bulto_id,
      fecha: FECHA,
      envio_id: parada.envio_id,
      guia: parada.guia_lucg,
      codigo_mostrado: b.codigo_mostrado,
      posicion: b.posicion,
      estado: b.estado,
      estado_local: estados[i],
    })),
  );
}

function montar(envio = "e1") {
  return render(
    <MemoryRouter initialEntries={[`/parada/${envio}`]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route path="/parada/:envioId" element={<Parada />} />
        <Route path="/parada/:envioId/entrega" element={<p>Pantalla de entrega</p>} />
        <Route path="/parada/:envioId/novedad" element={<p>Pantalla de novedad</p>} />
        <Route path="/" element={<p>Pantalla de Mi hoja</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.rutas.clear(), db.bultos_ruta.clear(), db.meta.clear()]);
  vi.clearAllMocks();
});

describe("Parada (D-01, R42)", () => {
  it("con bultos en ruta muestra guía, destinatario, bultos y «Entregar», que lleva a la entrega", async () => {
    await guardar(["en_ruta", "en_ruta_pendiente"]);
    montar();
    expect(await screen.findByRole("heading", { name: "Ana Gómez" })).toBeInTheDocument();
    expect(screen.getByText("LUCG000000001")).toBeInTheDocument();
    expect(screen.getByText("Calle 1")).toBeInTheDocument();
    expect(screen.getByText("Apartadó · Centro")).toBeInTheDocument();
    const bultos = screen.getByRole("region", { name: "Bultos" });
    const filas = within(bultos).getAllByRole("listitem");
    expect(filas.map((f) => f.lastElementChild?.textContent)).toEqual(["En ruta", "En ruta · por subir"]);
    expect(screen.getByRole("link", { name: /Llamar/ })).toHaveAttribute("href", "tel:+573001234567");
    const entregar = screen.getByRole("link", { name: "Entregar" });
    expect(entregar).toHaveAttribute("href", "/parada/e1/entrega");
    await userEvent.setup().click(entregar);
    expect(await screen.findByText("Pantalla de entrega")).toBeInTheDocument();
    // Lee del teléfono: nunca pide la parada a la API.
    expect(simulado.GET).not.toHaveBeenCalled();
  });

  it("con una parte entregada y otra en ruta sigue ofreciendo «Entregar»", async () => {
    await guardar(["entregado_pendiente", "en_ruta"]);
    montar();
    expect(await screen.findByRole("link", { name: "Entregar" })).toBeInTheDocument();
    expect(screen.queryByText(/^Entregada/)).not.toBeInTheDocument();
  });

  it("con todos entregados por subir dice «Entregada · por subir» y no ofrece «Entregar»", async () => {
    await guardar(["entregado_pendiente", "entregado"]);
    montar();
    expect(await screen.findByText("Entregada · por subir")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Entregar" })).not.toBeInTheDocument();
  });

  it("con todos entregados y subidos dice «Entregada»", async () => {
    await guardar(["entregado", "entregado"]);
    montar();
    expect(await screen.findByText("Entregada")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Entregar" })).not.toBeInTheDocument();
  });

  it("con bultos recibidos y la ruta sin iniciar pide iniciar la ruta", async () => {
    await guardar(["recibido", "recibido_pendiente"]);
    montar();
    expect(await screen.findByText("Inicia la ruta para entregar")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Entregar" })).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("link", { name: "Ir a «Mi hoja»" }));
    expect(await screen.findByText("Pantalla de Mi hoja")).toBeInTheDocument();
  });

  it("parada IMILE sin destinatario muestra la guía y el aviso de que no trae datos", async () => {
    await guardar(["en_ruta", "en_ruta"], { ...PARADA, destinatario: null, direccion: null, telefono: null, whatsapp: null, mapa: null, indicaciones: null });
    montar();
    expect(await screen.findByRole("heading", { name: "LUCG000000001" })).toBeInTheDocument();
    expect(screen.getByText(/no trae nombre ni dirección del destinatario/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Llamar/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Entregar" })).toBeInTheDocument();
  });

  it("con recaudo muestra el valor a cobrar", async () => {
    await guardar(["en_ruta", "en_ruta"], { ...PARADA, recaudo: "85000.00", estado_recaudo: "PENDIENTE" });
    montar();
    expect((await screen.findByText(/^Cobrar/)).textContent?.replace(/\s/g, " ")).toBe("Cobrar $ 85.000");
  });

  it("un envío que no está en la ruta guardada muestra el estado vacío con enlace a «Mi hoja»", async () => {
    await guardar(["en_ruta", "en_ruta"]);
    montar("otro");
    expect(await screen.findByText("Esta parada no está en tu ruta")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a «Mi hoja»" })).toHaveAttribute("href", "/");
  });

  it("sin ruta guardada también muestra el estado vacío", async () => {
    montar();
    expect(await screen.findByText("Esta parada no está en tu ruta")).toBeInTheDocument();
  });

  describe("novedad, reintento e intentos (3.4)", () => {
    it("con bultos en ruta ofrece «Reportar novedad» (secundario) encima de «Entregar»", async () => {
      await guardar(["en_ruta", "en_ruta"]);
      montar();
      const novedad = await screen.findByRole("link", { name: "Reportar novedad" });
      const entregar = screen.getByRole("link", { name: "Entregar" });
      expect(novedad).toHaveAttribute("href", "/parada/e1/novedad");
      expect(novedad.compareDocumentPosition(entregar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      await userEvent.setup().click(novedad);
      expect(await screen.findByText("Pantalla de novedad")).toBeInTheDocument();
    });

    it.each([
      [["con_novedad", "con_novedad"]],
      [["novedad_pendiente", "entregado_pendiente"]],
      [["reprogramado", "reprogramado"]],
    ] as BultoRuta["estado_local"][][][])("con bultos %j y la hoja EN_CURSO sigue ofreciendo «Entregar» y «Reportar novedad» (D-03)", async (estados) => {
      await guardar(estados);
      montar();
      expect(await screen.findByRole("link", { name: "Entregar" })).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Reportar novedad" })).toBeInTheDocument();
    });

    it("con todos entregados no ofrece ninguna de las dos acciones", async () => {
      await guardar(["entregado", "entregado_pendiente"]);
      montar();
      expect(await screen.findByText("Entregada · por subir")).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Reportar novedad" })).not.toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Entregar" })).not.toBeInTheDocument();
    });

    it("con la hoja CERRADA no ofrece «Entregar» ni «Reportar novedad» (D-12)", async () => {
      await guardar(["con_novedad", "en_ruta"], PARADA, "CERRADA");
      montar();
      expect(await screen.findByText(/Tu hoja ya está cerrada/)).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Entregar" })).not.toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Reportar novedad" })).not.toBeInTheDocument();
    });

    it("muestra «Intento 1 de 3» y la fecha acordada en Bogotá", async () => {
      await guardar(["con_novedad", "con_novedad"], { ...PARADA, intentos_usados: 1, fecha_acordada: "2026-12-20" });
      montar();
      expect(await screen.findByText("Intento 1 de 3")).toBeInTheDocument();
      expect(screen.getByText("Pendiente de reintento · 20 dic 2026")).toBeInTheDocument();
    });

    it("sin intentos usados no muestra la línea de intentos; agotados dice «Intentos agotados»", async () => {
      await guardar(["en_ruta", "en_ruta"]);
      const { unmount } = montar();
      await screen.findByRole("link", { name: "Entregar" });
      expect(screen.queryByText(/^Intento/)).not.toBeInTheDocument();
      unmount();
      await guardar(["con_novedad", "con_novedad"], { ...PARADA, intentos_usados: 3, intentos_agotados: true });
      montar();
      expect(await screen.findByText("Intentos agotados")).toBeInTheDocument();
      expect(screen.queryByText(/^Intento \d/)).not.toBeInTheDocument();
    });

    it("IN-04: con el recaudo COBRADO no dice «Cobrar»", async () => {
      await guardar(["en_ruta", "en_ruta"], { ...PARADA, recaudo: "85000.00", estado_recaudo: "COBRADO" });
      montar();
      await screen.findByRole("link", { name: "Entregar" });
      expect(screen.queryByText(/^Cobrar/)).not.toBeInTheDocument();
    });

    it("IN-04: con un bulto entregado no vuelve a decir «Cobrar» aunque el recaudo siga PENDIENTE", async () => {
      await guardar(["entregado_pendiente", "en_ruta"], { ...PARADA, recaudo: "85000.00", estado_recaudo: "PENDIENTE" });
      montar();
      await screen.findByRole("link", { name: "Entregar" });
      expect(screen.queryByText(/^Cobrar/)).not.toBeInTheDocument();
    });
  });

  describe("semáforo de la parada (D-14)", () => {
    const VENCIDA: ParadaRuta = { ...PARADA, fecha_limite: "2020-12-25T04:59:00Z", amarillo_desde: "2020-12-24T17:00:00Z" };
    const listo = () => screen.findByRole("heading", { name: "Ana Gómez" });

    it("entre el nombre y la guía pone «Vencido» con su límite y deja «Entregar» y «Reportar novedad»", async () => {
      await guardar(["en_ruta", "en_ruta"], VENCIDA);
      montar();
      await listo();
      const tarjeta = screen.getByRole("heading", { name: "Ana Gómez" }).parentElement?.textContent ?? "";
      expect(tarjeta).toMatch(/Ana Gómez.*Vencido.*Límite: 24 dic, 23:59.*venció hace .*LUCG000000001/);
      expect(screen.getByRole("link", { name: "Entregar" })).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Reportar novedad" })).toBeInTheDocument();
    });

    it("con `null` dice «Sin plazo»", async () => {
      await guardar(["en_ruta", "en_ruta"]);
      montar();
      expect(await screen.findByText("Sin plazo")).toBeInTheDocument();
    });

    it("en una ruta guardada sin los campos no muestra nada", async () => {
      const vieja = { ...PARADA };
      delete vieja.fecha_limite;
      delete vieja.amarillo_desde;
      await guardar(["en_ruta", "en_ruta"], vieja);
      montar();
      await listo();
      expect(screen.queryByText(/Sin plazo|Límite/)).not.toBeInTheDocument();
    });

    it("usa la hora del servidor guardada cuando el reloj va atrasado", async () => {
      await db.meta.put({ clave: "hora_servidor", valor: "2099-12-26T00:00:00Z" });
      await guardar(["en_ruta", "en_ruta"], { ...PARADA, fecha_limite: "2099-12-25T04:59:00Z", amarillo_desde: null });
      montar();
      expect(await screen.findByText("Vencido")).toBeInTheDocument();
    });

    it.each([
      ["todo entregado y por subir", ["entregado", "entregado_pendiente"], "EN_CURSO"],
      ["la hoja CERRADA", ["en_ruta", "en_ruta"], "CERRADA"],
    ] as const)("con %s no se muestra", async (_caso, estados, hoja) => {
      await guardar([...estados], VENCIDA, hoja);
      montar();
      await listo();
      expect(screen.queryByText(/Vencido|Límite/)).not.toBeInTheDocument();
    });
  });
});
