import { render, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import type { BultoRuta, RutaGuardada } from "../db";
import { Paradas } from "./Paradas";

// textos importa consultas, que crea el cliente de Supabase: aquí no hace falta.
vi.mock("../lib", () => ({ supabase: {}, api: {} }));

type Parada = RutaGuardada["paradas"][number];

let n = 0;
function parada(extra: Partial<Parada> = {}): Parada {
  n += 1;
  return {
    envio_id: `env-${n}`,
    guia_lucg: `LUCG-${n}`,
    cuenta: "Aliado",
    destinatario: `Destinatario ${n}`,
    telefono: null,
    whatsapp: null,
    direccion: `Calle ${n}`,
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
    bultos: [{ bulto_id: `b-${n}`, codigo_mostrado: `LUCG-${n}-01`, posicion: "1/1", estado: "ASIGNADO" }],
    ...extra,
  };
}

function ruta(paradas: Parada[]): RutaGuardada {
  return { fecha: "2026-12-16", version: "sha256:x", generada_en: "2026-12-16T12:00:00Z", descargada_en: "2026-12-16T12:01:00Z", hoja: null, paradas };
}

function bulto(id: string, estado_local: BultoRuta["estado_local"]): BultoRuta {
  return { bulto_id: id, fecha: "2026-12-16", envio_id: "e", guia: "G", codigo_mostrado: "C", posicion: "1/1", estado: "ASIGNADO", estado_local };
}

const MAPA = "https://www.google.com/maps/search/?api=1&query=Calle%201%2C%20APARTAD%C3%93%2C%20Antioquia";

/** Las tarjetas enlazan a su parada: necesitan un enrutador. */
const pintar = (ui: ReactElement) => render(<MemoryRouter>{ui}</MemoryRouter>);

const grupos = () => screen.getAllByRole("region").map((r) => r.getAttribute("aria-label"));

describe("agrupación de Paradas (D-11)", () => {
  it("agrupa por municipio y zona en orden alfabético, con «Sin zona» y «Sin municipio» al final", () => {
    pintar(
      <Paradas
        ruta={ruta([
          parada({ municipio: null }),
          parada({ municipio: "Turbo", zona: null }),
          parada({ municipio: "Apartadó", zona: "Sur" }),
          parada({ municipio: "Apartadó", zona: null }),
          parada({ municipio: "Apartadó", zona: "Norte" }),
        ])}
        bultos={[]}
      />,
    );
    expect(grupos()).toEqual([
      "Apartadó",
      "Apartadó, Norte",
      "Apartadó, Sur",
      "Apartadó, Sin zona",
      "Turbo",
      "Turbo, Sin zona",
      "Sin municipio",
      "Sin municipio, Sin zona",
    ]);
  });

  it("no reordena las paradas dentro de una zona (sin optimizar recorrido)", () => {
    pintar(<Paradas ruta={ruta([parada({ zona: "Centro", destinatario: "Zeta" }), parada({ zona: "Centro", destinatario: "Alfa" })])} bultos={[]} />);
    const nombres = screen.getAllByText(/^(Zeta|Alfa)$/).map((e) => e.textContent);
    expect(nombres).toEqual(["Zeta", "Alfa"]);
  });
});

describe("Paradas (R41, D-10)", () => {
  it("muestra encabezados de municipio y subencabezados de zona en orden", () => {
    pintar(
      <Paradas
        ruta={ruta([parada({ municipio: "Turbo" }), parada({ municipio: "Apartadó", zona: "Sur" }), parada({ municipio: "Apartadó", zona: "Norte" })])}
        bultos={[]}
      />,
    );
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Apartadó", "Turbo"]);
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Norte", "Sur", "Sin zona"]);
  });

  it("con mapa, teléfono y WhatsApp pone los tres enlaces con los valores de la API", () => {
    pintar(<Paradas ruta={ruta([parada({ mapa: MAPA, telefono: "+573001234567", whatsapp: "573001234567" })])} bultos={[]} />);
    const mapa = screen.getByRole("link", { name: /Cómo llegar/ });
    expect(mapa).toHaveAttribute("href", MAPA);
    expect(mapa).toHaveAttribute("target", "_blank");
    expect(mapa).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByRole("link", { name: /Llamar/ })).toHaveAttribute("href", "tel:+573001234567");
    const wa = screen.getByRole("link", { name: /WhatsApp/ });
    expect(wa).toHaveAttribute("href", "https://wa.me/573001234567");
    expect(wa).toHaveAttribute("rel", "noopener noreferrer");
  });

  it("con teléfono fijo (sin WhatsApp) no muestra «WhatsApp»", () => {
    pintar(<Paradas ruta={ruta([parada({ telefono: "+576048281234", whatsapp: null })])} bultos={[]} />);
    expect(screen.getByRole("link", { name: /Llamar/ })).toHaveAttribute("href", "tel:+576048281234");
    expect(screen.queryByRole("link", { name: /WhatsApp/ })).toBeNull();
  });

  it("parada IMILE sin destinatario: guía, municipio y zona, sin ninguna acción", () => {
    pintar(
      <Paradas
        ruta={ruta([parada({ guia_lucg: "LUCG-IMILE-9", destinatario: null, direccion: null, municipio: "Carepa", zona: "Centro" })])}
        bultos={[]}
      />,
    );
    expect(screen.getByText("LUCG-IMILE-9")).toBeInTheDocument();
    expect(screen.getByText("Carepa · Centro")).toBeInTheDocument();
    // Solo el enlace a la parada: sin teléfono, WhatsApp ni mapa.
    expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual([expect.stringMatching(/^\/parada\//)]);
  });

  it("con recaudo muestra «Cobrar $85.000»; sin recaudo, nada", () => {
    pintar(<Paradas ruta={ruta([parada({ recaudo: "85000.00", estado_recaudo: "PENDIENTE" }), parada()])} bultos={[]} />);
    const cobros = screen.getAllByText(/^Cobrar/);
    expect(cobros).toHaveLength(1);
    expect(cobros[0].textContent?.replace(/\s/g, " ")).toBe("Cobrar $ 85.000");
  });

  it("IN-04: con el recaudo COBRADO o un bulto entregado ya no dice «Cobrar»", () => {
    const cobrado = parada({ recaudo: "85000.00", estado_recaudo: "COBRADO" });
    const conEntrega = parada({
      recaudo: "50000.00",
      estado_recaudo: "PENDIENTE",
      bultos: [
        { bulto_id: "p1", codigo_mostrado: "Y-01", posicion: "1/2", estado: "EN_RUTA" },
        { bulto_id: "p2", codigo_mostrado: "Y-02", posicion: "2/2", estado: "EN_RUTA" },
      ],
    });
    pintar(<Paradas ruta={ruta([cobrado, conEntrega])} bultos={[bulto("p1", "entregado_pendiente"), bulto("p2", "en_ruta")]} />);
    expect(screen.queryByText(/^Cobrar/)).not.toBeInTheDocument();
  });

  it("muestra la novedad, el reprogramado y la novedad por subir con su texto", () => {
    const p = parada({
      bultos: ["b1", "b2", "b3"].map((id, i) => ({ bulto_id: id, codigo_mostrado: `Z-0${i + 1}`, posicion: `${i + 1}/3`, estado: "EN_RUTA" as const })),
    });
    pintar(<Paradas ruta={ruta([p])} bultos={[bulto("b1", "novedad_pendiente"), bulto("b2", "con_novedad"), bulto("b3", "reprogramado")]} />);
    const filas = screen.getAllByRole("listitem").filter((li) => !li.querySelector("li"));
    expect(filas.map((f) => f.lastElementChild?.textContent)).toEqual(["Novedad · por subir", "Con novedad", "Reprogramado"]);
  });

  it("muestra el estado local de cada bulto", () => {
    const p = parada({
      bultos: [
        { bulto_id: "b1", codigo_mostrado: "X-01", posicion: "1/3", estado: "ASIGNADO" },
        { bulto_id: "b2", codigo_mostrado: "X-02", posicion: "2/3", estado: "ASIGNADO" },
        { bulto_id: "b3", codigo_mostrado: "X-03", posicion: "3/3", estado: "EN_PODER_REPARTIDOR" },
      ],
    });
    pintar(<Paradas ruta={ruta([p])} bultos={[bulto("b1", "recibido_pendiente"), bulto("b3", "recibido")]} />);
    const filas = screen.getAllByRole("listitem").filter((li) => !li.querySelector("li"));
    expect(within(filas[0]).getByText("Recibido (por subir)")).toBeInTheDocument();
    expect(within(filas[1]).getByText("Por recibir")).toBeInTheDocument();
    expect(within(filas[2]).getByText("Recibido")).toBeInTheDocument();
  });

  it("muestra los estados de ruta y entrega con su texto", () => {
    const p = parada({
      bultos: ["b1", "b2", "b3", "b4"].map((id, i) => ({ bulto_id: id, codigo_mostrado: `X-0${i + 1}`, posicion: `${i + 1}/4`, estado: "EN_PODER_REPARTIDOR" as const })),
    });
    pintar(
      <Paradas
        ruta={ruta([p])}
        bultos={[bulto("b1", "en_ruta_pendiente"), bulto("b2", "en_ruta"), bulto("b3", "entregado_pendiente"), bulto("b4", "entregado")]}
      />,
    );
    const filas = screen.getAllByRole("listitem").filter((li) => !li.querySelector("li"));
    expect(filas.map((f) => f.lastElementChild?.textContent)).toEqual(["En ruta · por subir", "En ruta", "Entregado · por subir", "Entregado"]);
  });

  it("cada tarjeta enlaza a la pantalla de su parada", () => {
    pintar(<Paradas ruta={ruta([parada({ envio_id: "env-x", destinatario: "Ana" })])} bultos={[]} />);
    expect(screen.getByRole("link", { name: "Ana" })).toHaveAttribute("href", "/parada/env-x");
  });

  it("sin paradas muestra el estado vacío", () => {
    pintar(<Paradas ruta={ruta([])} bultos={[]} />);
    expect(screen.getByText("No hay paradas en tu ruta")).toBeInTheDocument();
  });
});
