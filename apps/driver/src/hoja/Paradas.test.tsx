import { act, render, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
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
    fecha_limite: null,
    amarillo_desde: null,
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
      <Paradas horaServidor={null}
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
    pintar(<Paradas horaServidor={null} ruta={ruta([parada({ zona: "Centro", destinatario: "Zeta" }), parada({ zona: "Centro", destinatario: "Alfa" })])} bultos={[]} />);
    const nombres = screen.getAllByText(/^(Zeta|Alfa)$/).map((e) => e.textContent);
    expect(nombres).toEqual(["Zeta", "Alfa"]);
  });
});

describe("Paradas (R41, D-10)", () => {
  it("muestra encabezados de municipio y subencabezados de zona en orden", () => {
    pintar(
      <Paradas horaServidor={null}
        ruta={ruta([parada({ municipio: "Turbo" }), parada({ municipio: "Apartadó", zona: "Sur" }), parada({ municipio: "Apartadó", zona: "Norte" })])}
        bultos={[]}
      />,
    );
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual(["Apartadó", "Turbo"]);
    expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual(["Norte", "Sur", "Sin zona"]);
  });

  it("con mapa, teléfono y WhatsApp pone los tres enlaces con los valores de la API", () => {
    pintar(<Paradas horaServidor={null} ruta={ruta([parada({ mapa: MAPA, telefono: "+573001234567", whatsapp: "573001234567" })])} bultos={[]} />);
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
    pintar(<Paradas horaServidor={null} ruta={ruta([parada({ telefono: "+576048281234", whatsapp: null })])} bultos={[]} />);
    expect(screen.getByRole("link", { name: /Llamar/ })).toHaveAttribute("href", "tel:+576048281234");
    expect(screen.queryByRole("link", { name: /WhatsApp/ })).toBeNull();
  });

  it("parada IMILE sin destinatario: guía, municipio y zona, sin ninguna acción", () => {
    pintar(
      <Paradas horaServidor={null}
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
    pintar(<Paradas horaServidor={null} ruta={ruta([parada({ recaudo: "85000.00", estado_recaudo: "PENDIENTE" }), parada()])} bultos={[]} />);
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
    pintar(<Paradas horaServidor={null} ruta={ruta([cobrado, conEntrega])} bultos={[bulto("p1", "entregado_pendiente"), bulto("p2", "en_ruta")]} />);
    expect(screen.queryByText(/^Cobrar/)).not.toBeInTheDocument();
  });

  it("muestra la novedad, el reprogramado y la novedad por subir con su texto", () => {
    const p = parada({
      bultos: ["b1", "b2", "b3"].map((id, i) => ({ bulto_id: id, codigo_mostrado: `Z-0${i + 1}`, posicion: `${i + 1}/3`, estado: "EN_RUTA" as const })),
    });
    pintar(<Paradas horaServidor={null} ruta={ruta([p])} bultos={[bulto("b1", "novedad_pendiente"), bulto("b2", "con_novedad"), bulto("b3", "reprogramado")]} />);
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
    pintar(<Paradas horaServidor={null} ruta={ruta([p])} bultos={[bulto("b1", "recibido_pendiente"), bulto("b3", "recibido")]} />);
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
      <Paradas horaServidor={null}
        ruta={ruta([p])}
        bultos={[bulto("b1", "en_ruta_pendiente"), bulto("b2", "en_ruta"), bulto("b3", "entregado_pendiente"), bulto("b4", "entregado")]}
      />,
    );
    const filas = screen.getAllByRole("listitem").filter((li) => !li.querySelector("li"));
    expect(filas.map((f) => f.lastElementChild?.textContent)).toEqual(["En ruta · por subir", "En ruta", "Entregado · por subir", "Entregado"]);
  });

  it("cada tarjeta enlaza a la pantalla de su parada", () => {
    pintar(<Paradas horaServidor={null} ruta={ruta([parada({ envio_id: "env-x", destinatario: "Ana" })])} bultos={[]} />);
    expect(screen.getByRole("link", { name: "Ana" })).toHaveAttribute("href", "/parada/env-x");
  });

  it("sin paradas muestra el estado vacío", () => {
    pintar(<Paradas horaServidor={null} ruta={ruta([])} bultos={[]} />);
    expect(screen.getByText("No hay paradas en tu ruta")).toBeInTheDocument();
  });
});

describe("semáforo por parada (D-14)", () => {
  const LIMITE = "2026-12-25T04:59:00Z"; // 24 dic, 23:59 en Bogotá
  const AMARILLO = "2026-12-24T17:00:00Z";
  const conPlazo = (extra: Partial<Parada> = {}) => parada({ fecha_limite: LIMITE, amarillo_desde: AMARILLO, ...extra });
  const semaforo = () => screen.queryByText("Límite: 24 dic, 23:59");

  const reloj = (iso: string) => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(iso));
  };
  const avanzarA = (iso: string) => act(() => void vi.advanceTimersByTime(Date.parse(iso) - Date.now()));
  afterEach(() => vi.useRealTimers());

  const pintarUna = (p: Parada, bultos: BultoRuta[] = [], r: Partial<RutaGuardada> = {}) =>
    pintar(<Paradas ruta={{ ...ruta([p]), ...r }} bultos={bultos} horaServidor={null} />);

  it("entre el nombre y la guía pone el nivel, el límite sin año y el tiempo", () => {
    reloj("2026-12-23T04:59:00Z");
    pintarUna(conPlazo({ destinatario: "Ana", guia_lucg: "LUCG-9" }));
    const tarjeta = screen.getAllByRole("listitem")[0].textContent ?? "";
    expect(tarjeta).toMatch(/Ana.*Dentro del plazo.*Límite: 24 dic, 23:59.*quedan 2 días.*LUCG-9/);
  });

  it("sin señal pasa de verde a amarillo y a «Vencido» cuando llega la hora", () => {
    reloj("2026-12-24T16:59:00Z");
    pintarUna(conPlazo());
    expect(screen.getByText("Dentro del plazo")).toBeInTheDocument();
    avanzarA(AMARILLO);
    expect(screen.getByText("Por vencer")).toBeInTheDocument();
    avanzarA(LIMITE);
    expect(screen.getByText("Por vencer")).toBeInTheDocument();
    avanzarA("2026-12-25T05:00:00Z");
    expect(screen.getByText("Vencido")).toBeInTheDocument();
    expect(screen.getByText("venció hace 1 min")).toBeInTheDocument();
  });

  it("con el reloj atrasado manda la hora del servidor y el vencido no vuelve a verde", () => {
    reloj("2026-12-20T12:00:00Z");
    pintar(<Paradas ruta={ruta([conPlazo()])} bultos={[]} horaServidor="2026-12-26T12:00:00Z" />);
    expect(screen.getByText("Vencido")).toBeInTheDocument();
  });

  it("con `null` dice «Sin plazo», sin semáforo", () => {
    pintarUna(parada());
    expect(screen.getByText("Sin plazo")).toBeInTheDocument();
    expect(screen.queryByText(/Límite/)).not.toBeInTheDocument();
  });

  it("en una ruta guardada sin los campos no muestra nada, tampoco «Sin plazo»", () => {
    const vieja = parada();
    delete vieja.fecha_limite;
    delete vieja.amarillo_desde;
    pintarUna(vieja);
    expect(screen.queryByText(/Sin plazo|Límite/)).not.toBeInTheDocument();
  });

  const DOS: Parada["bultos"] = [
    { bulto_id: "s1", codigo_mostrado: "S-01", posicion: "1/2", estado: "EN_RUTA" },
    { bulto_id: "s2", codigo_mostrado: "S-02", posicion: "2/2", estado: "EN_RUTA" },
  ];

  it.each([
    ["todo entregado", ["entregado", "entregado"]],
    ["todo entregado y por subir", ["entregado", "entregado_pendiente"]],
  ] as const)("con %s no se muestra", (_caso, [a, b]) => {
    pintarUna(conPlazo({ bultos: DOS }), [bulto("s1", a), bulto("s2", b)]);
    expect(semaforo()).not.toBeInTheDocument();
  });

  it.each(["en_ruta", "con_novedad", "novedad_pendiente"] as const)("con un bulto entregado y otro %s sí se muestra", (otro) => {
    pintarUna(conPlazo({ bultos: DOS }), [bulto("s1", "entregado"), bulto("s2", otro)]);
    expect(semaforo()).toBeInTheDocument();
  });

  it("con la hoja CERRADA no se muestra", () => {
    pintarUna(conPlazo(), [], { hoja: { id: "h1", numero: 1, estado: "CERRADA", vehiculo_placa: "ABC123" } });
    expect(semaforo()).not.toBeInTheDocument();
  });

  it("una parada vencida no cambia el orden ni los botones", () => {
    reloj("2026-12-26T12:00:00Z");
    const extra = { zona: "Centro", telefono: "+573001234567" };
    pintar(
      <Paradas
        ruta={ruta([parada({ ...extra, destinatario: "Zeta" }), conPlazo({ ...extra, destinatario: "Alfa" })])}
        bultos={[]}
        horaServidor={null}
      />,
    );
    expect(screen.getAllByRole("link", { name: /^(Zeta|Alfa)$/ }).map((e) => e.textContent)).toEqual(["Zeta", "Alfa"]);
    expect(screen.getAllByRole("link", { name: /Llamar/ })).toHaveLength(2);
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
