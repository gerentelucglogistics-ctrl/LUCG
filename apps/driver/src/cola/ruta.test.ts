import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";

const GET = vi.fn();
vi.mock("../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

import { db, type EventoPendiente, type FotoPendiente } from "../db";
import {
  asegurarUsuario,
  borrarDatosLocales,
  cerrarAvisoCambios,
  descargarRuta,
  leerCambiosPendientes,
  leerRutaActual,
  type RutaDescargada,
} from "./ruta";
import { siguienteSeq } from "./seq";

const HOY = "2026-12-16";
const AYER = "2026-12-15";

type Estado = RutaDescargada["paradas"][number]["bultos"][number]["estado"];

/** Respuesta de /hojas-ruta/mia/descarga: cada parada es una lista de [bulto_id, estado]. */
function respuesta(paradas: [string, Estado][][], version = "v1", fecha = HOY): RutaDescargada {
  return {
    fecha,
    generada_en: `${fecha}T12:00:00Z`,
    version,
    hoja: { id: "h1", numero: 7, estado: "ABIERTA", vehiculo_placa: "ABC123" },
    paradas: paradas.map((bultos, i) => ({
      envio_id: `E${i}`,
      guia_lucg: `LUCG00000012${i}`,
      cuenta: "IMILE",
      destinatario: null,
      telefono: null,
      whatsapp: null,
      direccion: null,
      municipio: null,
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
      bultos: bultos.map(([bulto_id, estado], j) => ({ bulto_id, codigo_mostrado: `LUCG00000012${i}-0${j + 1}`, posicion: `${j + 1} de ${bultos.length}`, estado })),
    })),
    causas: [],
    lecturas: paradas.flatMap((bultos, i) => bultos.map(([bulto_id], j) => ({ codigo: `LUCG00000012${i}-0${j + 1}`, resultado: "BULTO" as const, bulto_id }))),
  };
}

function item(id: string, extra: Partial<EventoPendiente> = {}): EventoPendiente {
  return {
    id,
    usuario_id: "U1",
    tipo: "CUSTODIA_REPARTIDOR",
    fecha: HOY,
    seq: 1,
    hora_dispositivo: `${HOY}T13:00:00Z`,
    payload: { bulto_id: "B1" },
    guia: "LUCG000000120",
    codigo_mostrado: "LUCG000000120-01",
    estado: "pendiente",
    intentos: 0,
    ...extra,
  };
}

function foto(id: string, entrega_id: string, usuario_id = "U1"): FotoPendiente {
  return { id, usuario_id, entrega_id, clase: "FOTO", sha256: "ab", bytes: 1, datos: new Uint8Array([1]).buffer, tipo: "image/jpeg", estado: "pendiente" };
}
const idsFotos = async () => (await db.fotos_pendientes.toArray()).map((f) => f.id).sort();

const TRES: [string, Estado][][] = [[["B1", "ASIGNADO"], ["B2", "EN_PODER_REPARTIDOR"]], [["B3", "ASIGNADO"]]];

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.rutas.clear(), db.bultos_ruta.clear(), db.lecturas.clear(), db.eventos_pendientes.clear(), db.eventos_enviados.clear(), db.fotos_pendientes.clear(), db.borradores.clear(), db.meta.clear()]);
  GET.mockReset();
});

describe("descargarRuta (D-07, D-08)", () => {
  it("guarda la ruta, 3 bultos con su estado local y sus lecturas; todos son nuevos", async () => {
    GET.mockResolvedValue({ data: respuesta(TRES) });
    const { ruta, cambios } = await descargarRuta();
    expect(GET).toHaveBeenCalledWith("/api/v1/hojas-ruta/mia/descarga");
    expect(ruta).toMatchObject({ fecha: HOY, version: "v1", hoja: { numero: 7 } });
    expect(ruta.descargada_en).toMatch(/Z$/);
    expect(cambios).toEqual({ quitados: 0, nuevos: 3 });
    expect(await db.rutas.count()).toBe(1);
    expect((await db.bultos_ruta.get("B1"))).toMatchObject({ fecha: HOY, envio_id: "E0", guia: "LUCG000000120", estado_local: "por_recibir" });
    expect((await db.bultos_ruta.get("B2"))?.estado_local).toBe("recibido");
    expect(await db.lecturas.where("fecha").equals(HOY).count()).toBe(3);
    expect((await db.meta.get("ultima_descarga"))?.valor).toBe(ruta.descargada_en);
  });

  it("una versión nueva reemplaza la fecha, cuenta quitados y nuevos y conserva recibido_pendiente con ítem pendiente", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await db.eventos_pendientes.add(item("i1"));
    await db.bultos_ruta.update("B1", { estado_local: "recibido_pendiente" });
    GET.mockResolvedValueOnce({ data: respuesta([[["B1", "ASIGNADO"], ["B2", "EN_PODER_REPARTIDOR"]], [["B4", "ASIGNADO"]]], "v2") });
    const { cambios } = await descargarRuta();
    expect(cambios).toEqual({ quitados: 1, nuevos: 1 });
    expect(await db.bultos_ruta.get("B3")).toBeUndefined();
    expect(await db.lecturas.get([HOY, "LUCG000000121-01"])).toMatchObject({ bulto_id: "B4" });
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("recibido_pendiente");
    expect((await leerRutaActual())?.version).toBe("v2");
  });

  it("con la misma versión no reescribe la ruta y no hay cambios", async () => {
    GET.mockResolvedValue({ data: respuesta(TRES) });
    const primera = await descargarRuta();
    await db.bultos_ruta.update("B1", { estado_local: "recibido_pendiente" });
    const segunda = await descargarRuta();
    expect(segunda.cambios).toEqual({ quitados: 0, nuevos: 0 });
    expect(segunda.ruta.descargada_en).toBe(primera.ruta.descargada_en);
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("recibido_pendiente");
  });

  it("guarda las causas de la ruta y reescribe una copia de la misma versión que no las traía (3.4, D-02)", async () => {
    const causas = [{ codigo: "AUSENTE", nombre: "Destinatario ausente", categoria: "Destinatario", exige_foto: true, exige_nota: false }];
    GET.mockResolvedValue({ data: { ...respuesta(TRES), causas } });
    await descargarRuta();
    expect((await leerRutaActual())?.causas).toEqual(causas);
    await db.rutas.update(HOY, { causas: undefined });
    await descargarRuta();
    expect((await leerRutaActual())?.causas).toEqual(causas);
  });

  it.each([
    ["error HTTP", () => GET.mockResolvedValueOnce({ error: { title: "SIN_HOJA" }, response: { status: 404 } })],
    ["sin red", () => GET.mockRejectedValueOnce(new TypeError("Failed to fetch"))],
  ])("%s: lanza RUTA_NO_DESCARGADA y la copia local no cambia", async (_caso, fallar) => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    fallar();
    await expect(descargarRuta()).rejects.toThrow("RUTA_NO_DESCARGADA");
    expect((await leerRutaActual())?.version).toBe("v1");
    expect(await db.bultos_ruta.count()).toBe(3);
  });
});

describe("plazo por parada y hora del servidor (D-14, ADR-037 §8)", () => {
  const PLAZO = { fecha_limite: "2026-12-17T04:59:00Z", amarillo_desde: "2026-12-16T16:59:00Z" };
  const conPlazo = (plazo: typeof PLAZO | { fecha_limite: null; amarillo_desde: null }, generada_en = `${HOY}T12:00:00Z`) => {
    const r = respuesta(TRES);
    return { ...r, generada_en, paradas: r.paradas.map((p) => ({ ...p, ...plazo })) };
  };
  const horaServidor = async () => (await db.meta.get("hora_servidor"))?.valor;

  it("guarda `generada_en` en cada descarga correcta, también con la misma versión, y nunca retrocede", async () => {
    GET.mockResolvedValueOnce({ data: conPlazo(PLAZO) });
    await descargarRuta();
    expect(await horaServidor()).toBe(`${HOY}T12:00:00Z`);
    GET.mockResolvedValueOnce({ data: conPlazo(PLAZO, `${HOY}T14:00:00Z`) });
    await descargarRuta();
    expect(await horaServidor()).toBe(`${HOY}T14:00:00Z`);
    GET.mockResolvedValueOnce({ data: conPlazo(PLAZO, `${HOY}T13:00:00Z`) });
    await descargarRuta();
    expect(await horaServidor()).toBe(`${HOY}T14:00:00Z`);
  });

  it("reescribe una copia de la misma versión sin los campos, sin tocar la cola, las lecturas ni los borradores", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    // Como la guardó la app anterior: las paradas sin los dos campos.
    const vieja = respuesta(TRES);
    for (const p of vieja.paradas) {
      delete p.fecha_limite;
      delete p.amarillo_desde;
    }
    GET.mockResolvedValueOnce({ data: vieja });
    await descargarRuta();
    await db.eventos_pendientes.add(item("i1"));
    await db.bultos_ruta.update("B1", { estado_local: "recibido_pendiente" });
    await db.fotos_pendientes.add(foto("f1", "i1"));
    await db.borradores.put({ id: `entrega:${HOY}:E1`, usuario_id: "U1", actualizado_en: new Date().toISOString(), datos: {} });
    const antes = await Promise.all([db.eventos_pendientes.toArray(), db.lecturas.toArray(), db.fotos_pendientes.toArray(), db.borradores.toArray()]);

    GET.mockResolvedValueOnce({ data: conPlazo(PLAZO) });
    const { cambios } = await descargarRuta();

    expect((await leerRutaActual())?.paradas[0]).toMatchObject(PLAZO);
    expect(cambios).toEqual({ quitados: 0, nuevos: 0 });
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("recibido_pendiente");
    expect(await Promise.all([db.eventos_pendientes.toArray(), db.lecturas.toArray(), db.fotos_pendientes.toArray(), db.borradores.toArray()])).toEqual(antes);
  });

  it("con los dos campos en null no reescribe la copia de la misma versión", async () => {
    GET.mockResolvedValue({ data: conPlazo({ fecha_limite: null, amarillo_desde: null }) });
    const primera = await descargarRuta();
    await db.rutas.update(HOY, { descargada_en: "marca" });
    const segunda = await descargarRuta();
    expect(primera.ruta.paradas[0].fecha_limite).toBeNull();
    expect(segunda.ruta.descargada_en).toBe("marca");
  });

  it("una ruta sin paradas está completa: no se reescribe", async () => {
    GET.mockResolvedValue({ data: respuesta([]) });
    await descargarRuta();
    await db.rutas.update(HOY, { descargada_en: "marca" });
    expect((await descargarRuta()).ruta.descargada_en).toBe("marca");
  });
});

describe("descarga que respeta lo pendiente (Pitfall 9)", () => {
  async function conCola(paradas: [string, Estado][][], ...cola: EventoPendiente[]) {
    GET.mockResolvedValueOnce({ data: respuesta([[["B1", "ASIGNADO"]]], "v0") });
    await descargarRuta();
    await db.eventos_pendientes.bulkAdd(cola);
    GET.mockResolvedValueOnce({ data: respuesta(paradas, "v1") });
    await descargarRuta();
  }

  it("una RUTA_INICIADA pendiente deja en_ruta_pendiente aunque el servidor diga EN_PODER_REPARTIDOR", async () => {
    await conCola([[["B1", "EN_PODER_REPARTIDOR"]]], item("r1", { tipo: "RUTA_INICIADA", payload: { bulto_id: "B1" } }));
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("en_ruta_pendiente");
  });

  it("una ENTREGA enviando deja entregado_pendiente en todos sus bultos aunque el servidor diga EN_RUTA", async () => {
    await conCola(
      [[["B1", "EN_RUTA"], ["B2", "EN_RUTA"]]],
      item("x1", { tipo: "ENTREGA", estado: "enviando", payload: { envio_id: "E0", bultos: ["B1", "B2"] } }),
    );
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("entregado_pendiente");
    expect((await db.bultos_ruta.get("B2"))?.estado_local).toBe("entregado_pendiente");
  });

  it("con recepción y RUTA_INICIADA en cola manda el ítem de seq mayor", async () => {
    await conCola(
      [[["B1", "ASIGNADO"]]],
      item("r1", { tipo: "RUTA_INICIADA", seq: 2, payload: { bulto_id: "B1" } }),
      item("c1", { tipo: "CUSTODIA_REPARTIDOR", seq: 1, payload: { bulto_id: "B1" } }),
    );
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("en_ruta_pendiente");
  });

  it("una NOVEDAD o un REPROGRAMADO por subir dejan novedad_pendiente aunque el servidor diga EN_RUTA", async () => {
    await conCola(
      [[["B1", "EN_RUTA"], ["B2", "EN_RUTA"]]],
      item("n1", { tipo: "NOVEDAD", seq: 2, payload: { envio_id: "E0", bultos: ["B1"] } }),
      item("p1", { tipo: "REPROGRAMADO", seq: 3, estado: "enviando", payload: { envio_id: "E0", bultos: ["B2"] } }),
    );
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("novedad_pendiente");
    expect((await db.bultos_ruta.get("B2"))?.estado_local).toBe("novedad_pendiente");
  });

  it("el servidor con CON_NOVEDAD y REPROGRAMADO da con_novedad y reprogramado", async () => {
    await conCola([[["B1", "CON_NOVEDAD"], ["B2", "REPROGRAMADO"]]]);
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("con_novedad");
    expect((await db.bultos_ruta.get("B2"))?.estado_local).toBe("reprogramado");
  });

  it("sin pendientes usa el estado del servidor; un rechazado no protege", async () => {
    await conCola(
      [[["B1", "EN_RUTA"], ["B2", "ENTREGADO"], ["B3", "EN_PODER_REPARTIDOR"]]],
      item("x1", { tipo: "ENTREGA", estado: "rechazado", payload: { envio_id: "E0", bultos: ["B3"] } }),
    );
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("en_ruta");
    expect((await db.bultos_ruta.get("B2"))?.estado_local).toBe("entregado");
    expect((await db.bultos_ruta.get("B3"))?.estado_local).toBe("recibido");
  });
});

describe("aviso de cambios guardado (D-08)", () => {
  const v2: [string, Estado][][] = [[["B1", "ASIGNADO"], ["B2", "EN_PODER_REPARTIDOR"]], [["B4", "ASIGNADO"]]];

  beforeEach(async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
  });

  it("la primera copia del día no deja aviso; una descarga con cambios sí, para el usuario y el día", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    expect(await leerCambiosPendientes(HOY)).toBeNull();
    GET.mockResolvedValueOnce({ data: respuesta(v2, "v2") });
    await descargarRuta();
    expect(await leerCambiosPendientes(HOY)).toEqual({ quitados: 1, nuevos: 1 });
    expect(await leerCambiosPendientes(AYER)).toBeNull();
  });

  it("varias descargas antes de ver el aviso suman; sin cambios no lo tocan; cerrarlo lo borra", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    GET.mockResolvedValueOnce({ data: respuesta(v2, "v2") });
    await descargarRuta();
    GET.mockResolvedValueOnce({ data: respuesta([[["B1", "ASIGNADO"]]], "v3") });
    await descargarRuta();
    expect(await leerCambiosPendientes(HOY)).toEqual({ quitados: 3, nuevos: 1 });
    GET.mockResolvedValueOnce({ data: respuesta([[["B1", "ASIGNADO"]]], "v3") });
    await descargarRuta();
    expect(await leerCambiosPendientes(HOY)).toEqual({ quitados: 3, nuevos: 1 });
    await cerrarAvisoCambios();
    expect(await leerCambiosPendientes(HOY)).toBeNull();
  });

  it("el aviso de otro usuario no se muestra ni se suma", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    GET.mockResolvedValueOnce({ data: respuesta(v2, "v2") });
    await descargarRuta();
    await db.meta.put({ clave: "usuario_id", valor: "U2" });
    expect(await leerCambiosPendientes(HOY)).toBeNull();
    GET.mockResolvedValueOnce({ data: respuesta(TRES, "v3") });
    await descargarRuta();
    expect(await leerCambiosPendientes(HOY)).toEqual({ quitados: 1, nuevos: 1 });
  });
});

describe("borrado por día (D-09)", () => {
  async function guardarAyer() {
    GET.mockResolvedValueOnce({ data: respuesta([[["A1", "ASIGNADO"]]], "v1", AYER) });
    await descargarRuta();
  }

  it("la ruta de ayer sin pendientes se borra al guardar la de hoy", async () => {
    await guardarAyer();
    await db.eventos_pendientes.add(item("visto", { fecha: AYER, estado: "rechazado", visto: true }));
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    expect(await db.rutas.get(AYER)).toBeUndefined();
    expect(await db.bultos_ruta.where("fecha").equals(AYER).count()).toBe(0);
    expect(await db.lecturas.where("fecha").equals(AYER).count()).toBe(0);
    expect((await leerRutaActual())?.fecha).toBe(HOY);
    expect(await db.eventos_pendientes.get("visto")).toBeUndefined();
  });

  it("al reemplazar un día borra sus rechazados vistos y deja pendientes, enviando y rechazados sin ver (IN-03)", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await db.eventos_pendientes.bulkAdd([
      item("p", { estado: "pendiente" }),
      item("e", { estado: "enviando" }),
      item("r", { estado: "rechazado", visto: false }),
      item("v", { estado: "rechazado", visto: true }),
      item("v-ayer", { fecha: AYER, estado: "rechazado", visto: true }),
    ]);
    GET.mockResolvedValueOnce({ data: respuesta(TRES, "v2") });
    await descargarRuta();
    expect((await db.eventos_pendientes.toArray()).map((e) => e.id).sort()).toEqual(["e", "p", "r", "v-ayer"]);
  });

  it.each([
    ["pendiente", { estado: "pendiente" as const }],
    ["rechazado no visto", { estado: "rechazado" as const }],
  ])("con un ítem %s de ayer la ruta de ayer se conserva", async (_caso, extra) => {
    await guardarAyer();
    await db.eventos_pendientes.add(item("i-ayer", { fecha: AYER, ...extra }));
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    expect(await db.rutas.get(AYER)).toBeDefined();
    expect(await db.bultos_ruta.get("A1")).toBeDefined();
    expect(await db.lecturas.where("fecha").equals(AYER).count()).toBe(1);
  });
});

describe("fotos de entregas rechazadas (IN-03, Pitfall 8)", () => {
  const entrega = (id: string, extra: Partial<EventoPendiente> = {}) => item(id, { tipo: "ENTREGA", payload: { envio_id: "E0", bultos: ["B1"] }, ...extra });

  it("al reemplazar un día borra las fotos de la ENTREGA rechazada y vista; deja las de una sin ver y las de una aceptada", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await db.eventos_pendientes.bulkAdd([entrega("vista", { estado: "rechazado", visto: true }), entrega("sin-ver", { estado: "rechazado", visto: false })]);
    // "aceptada" ya salió de la cola: sus fotos esperan su subida.
    await db.fotos_pendientes.bulkAdd([foto("f-vista", "vista"), foto("f-sin-ver", "sin-ver"), foto("f-aceptada", "aceptada")]);
    GET.mockResolvedValueOnce({ data: respuesta(TRES, "v2") });
    await descargarRuta();
    expect(await db.eventos_pendientes.get("vista")).toBeUndefined();
    expect(await idsFotos()).toEqual(["f-aceptada", "f-sin-ver"]);
  });

  it("al reemplazar un día borra las fotos de la NOVEDAD rechazada y vista; deja las de una sin ver", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    const novedad = (id: string, extra: Partial<EventoPendiente>) => item(id, { tipo: "NOVEDAD", payload: { envio_id: "E0", bultos: ["B1"], causa: "AUSENTE" }, ...extra });
    await db.eventos_pendientes.bulkAdd([novedad("n-vista", { estado: "rechazado", visto: true }), novedad("n-sin-ver", { estado: "rechazado", visto: false })]);
    await db.fotos_pendientes.bulkAdd([foto("f-n-vista", "n-vista"), foto("f-n-sin-ver", "n-sin-ver")]);
    GET.mockResolvedValueOnce({ data: respuesta(TRES, "v2") });
    await descargarRuta();
    expect(await db.eventos_pendientes.get("n-vista")).toBeUndefined();
    expect(await idsFotos()).toEqual(["f-n-sin-ver"]);
  });

  it("borrarDatosLocales borra las fotos de la ENTREGA rechazada y vista del usuario (no bloquean)", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.eventos_pendientes.add(entrega("vista", { estado: "rechazado", visto: true }));
    await db.fotos_pendientes.bulkAdd([foto("f-vista", "vista"), foto("f-firma", "vista")]);
    await borrarDatosLocales();
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await idsFotos()).toEqual([]);
  });

  it("borrarDatosLocales no sale con fotos de una entrega aceptada por subir y no borra nada (WR-05)", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.eventos_pendientes.add(entrega("vista", { estado: "rechazado", visto: true }));
    await db.fotos_pendientes.bulkAdd([foto("f-vista", "vista"), foto("f-aceptada", "aceptada")]);
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
    expect(await db.eventos_pendientes.count()).toBe(1);
    expect(await idsFotos()).toEqual(["f-aceptada", "f-vista"]);
  });

  it("conflicto: al reemplazar un día borra la ENTREGA rechazada con conflicto y vista pero no sus fotos (Pitfall 12)", async () => {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await db.eventos_pendientes.bulkAdd([entrega("conflicto", { estado: "rechazado", conflicto: true, visto: true }), entrega("vista", { estado: "rechazado", visto: true })]);
    await db.fotos_pendientes.bulkAdd([foto("f-conflicto", "conflicto"), foto("f-vista", "vista")]);
    GET.mockResolvedValueOnce({ data: respuesta(TRES, "v2") });
    await descargarRuta();
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await idsFotos()).toEqual(["f-conflicto"]);
  });

  it("conflicto: borrarDatosLocales no sale mientras las fotos de un rechazado con conflicto y visto sigan por subir", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.eventos_pendientes.add(entrega("conflicto", { estado: "rechazado", conflicto: true, visto: true }));
    await db.fotos_pendientes.add(foto("f-conflicto", "conflicto"));
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
    expect(await idsFotos()).toEqual(["f-conflicto"]);
  });

  it("borrarDatosLocales no borra las fotos de la ENTREGA rechazada y vista de otro usuario", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.eventos_pendientes.add(entrega("vista-u9", { usuario_id: "U9", estado: "rechazado", visto: true }));
    await db.fotos_pendientes.add(foto("f-u9", "vista-u9", "U9"));
    await borrarDatosLocales();
    expect(await idsFotos()).toEqual(["f-u9"]);
  });
});

describe("borradores con el documento del receptor (CR-01)", () => {
  const ahora = () => new Date().toISOString();
  const borrador = (id: string, usuario_id = "U1") => ({ id, usuario_id, actualizado_en: ahora(), datos: { documento: "12345678" } });

  it("asegurarUsuario con otro usuario borra los borradores y las copias enviadas del anterior", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.borradores.put(borrador(`entrega:${HOY}:E1`));
    await db.eventos_enviados.add({ ...item("e0"), estado: "aceptado", enviado_en: `${HOY}T14:00:00Z` });
    await asegurarUsuario("U2");
    expect(await db.borradores.count()).toBe(0);
    expect(await db.eventos_enviados.count()).toBe(0);
  });

  it("asegurarUsuario con el mismo usuario conserva su borrador (vuelta de la cámara)", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.borradores.put(borrador(`entrega:${HOY}:E1`));
    await asegurarUsuario("U1");
    expect(await db.borradores.count()).toBe(1);
  });

  it("borrarDatosLocales (salir o revocación) borra los borradores", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.borradores.put(borrador(`entrega:${HOY}:E1`));
    await borrarDatosLocales({ conservarTelefono: true });
    expect(await db.borradores.count()).toBe(0);
  });

  it("descargarRuta borra los borradores de entrega de días anteriores y deja el de hoy", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    await db.borradores.bulkPut([borrador(`entrega:${AYER}:E1`), borrador(`entrega:${HOY}:E2`)]);
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    expect(await db.borradores.toCollection().primaryKeys()).toEqual([`entrega:${HOY}:E2`]);
  });
});

describe("asegurarUsuario", () => {
  it("con otro usuario borra rutas, bultos y lecturas, guarda el nuevo y deja la cola del anterior", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await db.eventos_pendientes.add(item("i1"));
    await asegurarUsuario("U2");
    expect(await db.rutas.count()).toBe(0);
    expect(await db.bultos_ruta.count()).toBe(0);
    expect(await db.lecturas.count()).toBe(0);
    expect((await db.meta.get("usuario_id"))?.valor).toBe("U2");
    expect((await db.eventos_pendientes.get("i1"))?.usuario_id).toBe("U1");
  });

  it("con otro usuario borra el estado del teléfono, la autorización y el aviso de cambios del anterior (WR-04)", async () => {
    await db.meta.bulkPut([
      { clave: "usuario_id", valor: "U1" },
      { clave: "dispositivo_id", valor: "D1" },
      { clave: "seq", valor: 7 },
      { clave: "telefono", valor: "ACTIVO" },
      { clave: "motivo_revocacion", valor: "COORDINADOR" },
      { clave: "autorizacion", valor: { estado: "ACEPTADA", texto_codigo: "AUTORIZACION_REPARTIDOR", version: "1.0" } },
      { clave: "cambios_ruta", valor: { usuario_id: "U1", fecha: HOY, quitados: 1, nuevos: 0 } },
    ]);
    await asegurarUsuario("U2");
    expect(Object.fromEntries((await db.meta.toArray()).map((m) => [m.clave, m.valor]))).toEqual({ usuario_id: "U2", dispositivo_id: "D1", seq: 7 });
  });

  it("con el mismo usuario conserva el estado del teléfono", async () => {
    await db.meta.bulkPut([
      { clave: "usuario_id", valor: "U1" },
      { clave: "telefono", valor: "ACTIVO" },
    ]);
    await asegurarUsuario("U1");
    expect((await db.meta.get("telefono"))?.valor).toBe("ACTIVO");
  });

  it("con el mismo usuario no borra nada", async () => {
    await db.meta.put({ clave: "usuario_id", valor: "U1" });
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await asegurarUsuario("U1");
    expect(await db.bultos_ruta.count()).toBe(3);
  });
});

describe("borrarDatosLocales (D-04, D-09)", () => {
  async function poblar() {
    GET.mockResolvedValueOnce({ data: respuesta(TRES) });
    await descargarRuta();
    await db.meta.bulkPut([
      { clave: "usuario_id", valor: "U1" },
      { clave: "dispositivo_id", valor: "D1" },
      { clave: "seq", valor: 4 },
      { clave: "persistente", valor: true },
    ]);
    await db.eventos_enviados.add({ ...item("e0"), estado: "aceptado", enviado_en: `${HOY}T14:00:00Z` });
  }

  const metaDe = async () => Object.fromEntries((await db.meta.toArray()).map((m) => [m.clave, m.valor]));
  const CONSERVADA = { dispositivo_id: "D1", seq: 4, persistente: true };

  it("con la cola vacía borra todo salvo dispositivo_id, seq y persistente (D-18, IN-04)", async () => {
    await poblar();
    await borrarDatosLocales();
    expect(await db.rutas.count()).toBe(0);
    expect(await db.bultos_ruta.count()).toBe(0);
    expect(await db.lecturas.count()).toBe(0);
    expect(await db.eventos_enviados.count()).toBe(0);
    expect(await metaDe()).toEqual(CONSERVADA);
  });

  it("tras la revocación conserva el estado del teléfono para seguir mostrando «Teléfono desactivado»", async () => {
    await poblar();
    await db.meta.bulkPut([
      { clave: "telefono", valor: "REVOCADO" },
      { clave: "motivo_revocacion", valor: "COORDINADOR" },
    ]);
    await borrarDatosLocales({ conservarTelefono: true });
    expect(await db.bultos_ruta.count()).toBe(0);
    expect(await metaDe()).toEqual({ ...CONSERVADA, telefono: "REVOCADO", motivo_revocacion: "COORDINADOR" });
  });

  it("con un pendiente del usuario de la sesión lanza HAY_PENDIENTES y no borra nada", async () => {
    await poblar();
    await db.eventos_pendientes.add(item("i1"));
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
    expect(await db.bultos_ruta.count()).toBe(3);
    expect(await db.eventos_enviados.count()).toBe(1);
    expect(await db.meta.count()).toBe(6);
  });

  it("con un rechazo sin ver del usuario de la sesión lanza HAY_PENDIENTES", async () => {
    await poblar();
    await db.eventos_pendientes.add(item("i1", { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: false }));
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
  });

  it("los ítems de otro usuario no bloquean y se quedan en la cola esperando a su dueño (CR-01)", async () => {
    await poblar();
    await db.eventos_pendientes.bulkAdd([
      item("i1", { usuario_id: "U9" }),
      item("i2", { usuario_id: "U9", estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: false }),
    ]);
    await borrarDatosLocales();
    expect(await db.bultos_ruta.count()).toBe(0);
    expect(await metaDe()).toEqual(CONSERVADA);
    expect((await db.eventos_pendientes.toArray()).map((e) => [e.id, e.usuario_id, e.estado])).toEqual([
      ["i1", "U9", "pendiente"],
      ["i2", "U9", "rechazado"],
    ]);
  });

  it("borra los rechazados vistos del usuario que sale y nunca los ítems de otro (IN-03, CR-01)", async () => {
    await poblar();
    await db.eventos_pendientes.bulkAdd([
      item("v1", { estado: "rechazado", visto: true }),
      item("v1-ayer", { fecha: AYER, estado: "rechazado", visto: true }),
      item("p9", { usuario_id: "U9" }),
      item("e9", { usuario_id: "U9", estado: "enviando" }),
      item("r9", { usuario_id: "U9", estado: "rechazado", visto: false }),
      item("v9", { usuario_id: "U9", estado: "rechazado", visto: true }),
    ]);
    await borrarDatosLocales();
    expect((await db.eventos_pendientes.toArray()).map((e) => e.id).sort()).toEqual(["e9", "p9", "r9", "v9"]);
  });

  it("salir, ingresar con otro usuario y volver: el ítem nuevo va después de los pendientes viejos (D-18)", async () => {
    await poblar();
    await db.meta.put({ clave: "seq", valor: 9 });
    await db.eventos_pendientes.add(item("viejo", { usuario_id: "U9", seq: 5 }));
    await borrarDatosLocales();
    await asegurarUsuario("U2");
    await borrarDatosLocales();
    await asegurarUsuario("U9");
    const seq = await db.transaction("rw", db.eventos_pendientes, db.meta, siguienteSeq);
    expect(seq).toBe(10);
  });

  it("con fotos o firmas del usuario por subir lanza HAY_PENDIENTES y no borra nada (WR-05)", async () => {
    await poblar();
    await db.fotos_pendientes.add(foto("F1", "ENT-ACEPTADA"));
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
    await expect(borrarDatosLocales({ conservarTelefono: true })).rejects.toThrow("HAY_PENDIENTES");
    expect(await db.bultos_ruta.count()).toBe(3);
    expect(await idsFotos()).toEqual(["F1"]);
  });

  it("con una foto del usuario rechazada sin ver lanza HAY_PENDIENTES; sin fotos suyas sale (WR-05)", async () => {
    await poblar();
    await db.fotos_pendientes.add({ ...foto("F1", "ENT-ACEPTADA"), estado: "rechazada", motivo: "EVIDENCIA_DISTINTA" });
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
    await db.fotos_pendientes.delete("F1"); // «Entendido»
    await db.fotos_pendientes.add(foto("F2", "ENT-OTRO", "U2"));
    await borrarDatosLocales();
    expect(await db.bultos_ruta.count()).toBe(0);
    expect(await idsFotos()).toEqual(["F2"]); // las de otro usuario esperan a su dueño
  });

  it("tras la revocación también conserva seq y persistente", async () => {
    await poblar();
    await db.meta.put({ clave: "telefono", valor: "REVOCADO" });
    await borrarDatosLocales({ conservarTelefono: true });
    expect(await metaDe()).toMatchObject(CONSERVADA);
  });

  it("sin meta.usuario_id cualquier ítem por terminar bloquea", async () => {
    await poblar();
    await db.meta.delete("usuario_id");
    await db.eventos_pendientes.add(item("i1", { usuario_id: "U9" }));
    await expect(borrarDatosLocales()).rejects.toThrow("HAY_PENDIENTES");
  });
});

describe("leerRutaActual", () => {
  it("devuelve undefined sin ruta y la de fecha más reciente después", async () => {
    expect(await leerRutaActual()).toBeUndefined();
    await db.eventos_pendientes.add(item("i-ayer", { fecha: AYER }));
    GET.mockResolvedValueOnce({ data: respuesta([[["A1", "ASIGNADO"]]], "v1", AYER) });
    await descargarRuta();
    GET.mockResolvedValueOnce({ data: respuesta(TRES, "v9", HOY) });
    await descargarRuta();
    expect(await db.rutas.count()).toBe(2);
    expect((await leerRutaActual())?.fecha).toBe(HOY);
  });
});
