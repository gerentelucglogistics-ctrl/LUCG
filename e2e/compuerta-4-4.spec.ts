import { randomUUID } from "node:crypto";
import type { APIRequestContext, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import {
  comprobar,
  crearCuentaEnsayo,
  detalleDia,
  esperar,
  estadoDia,
  exigir,
  guardar,
  leer,
  mediciones,
  terminarPaso,
} from "./compuerta-4-4-datos";
import { diaAtras, guiaLarga, importar, nuevaMarca, type Cuenta, type Fila } from "./cruce-datos";
import { escribir } from "./recepcion-datos";
import { fechaBogota } from "./rutas-datos";
import { sesionPorApi } from "./sesion";

// Ensayo del arranque y del cruce diario (fase 4.4, D-01..D-10 y D-20), por pasos con COMPUERTA_PASO. Lo corre
// `scripts/compuerta-4-4.sh`; NO entra a dev, e2e:dev ni CI. Los días simulados son pasados: el reloj del servidor no se
// adelanta, así que un archivo cargado hoy solo cubre un día si su rango llega hasta él (ADR-038 §3).
//
//   preparar  cuenta, repartidores, vehículo y tarifas (orden de la lista de verificación de D-21).
//   arranque  mes anterior y actual hasta el primer día simulado, conteo total con un bulto sin leer y NO_UBICADO.
//   dias      d1-d4 limpios, inicio, d5 sin movimiento, d6 en espera, d7 con una diferencia, d8-d14 limpios.
//   cierre    error de la plataforma en d14, reinicio, quién lo marca corregido, el logro y ningún correo.

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["preparar", "arranque", "dias", "cierre"];
const PLACA = "ZZE001";
const REPARTIDORES = ["Ensayo Repartidor Uno", "Ensayo Repartidor Dos"];
/** Los catorce días simulados, d1 el más antiguo y d14 ayer. */
const DIAS = 14;

type Corrida = { cuenta: Cuenta; dias: string[] };

test.use({ screenshot: "off", trace: "off", video: "off" });
test.describe.configure({ mode: "serial", retries: 0 });
test.setTimeout(45 * 60_000);

test.beforeEach(async ({ page }) => {
  test.skip(!PASOS.includes(PASO ?? ""), "se corre con scripts/compuerta-4-4.sh");
  expect(haySesion(), "el proyecto setup dejó la sesión de administrador").toBe(true);
  await page.goto("/consola");
});

/** El primer día del mes anterior al de hoy en Bogotá. */
function inicioMesAnterior(): string {
  const [a, m] = diaAtras(0).split("-").map(Number) as [number, number];
  return new Date(Date.UTC(a, m - 2, 1)).toISOString().slice(0, 10);
}

/** Cada día de `desde` a `hasta`, ambos incluidos. */
function rango(desde: string, hasta: string): string[] {
  const dias: string[] = [];
  for (let t = Date.parse(`${desde}T12:00:00Z`); t <= Date.parse(`${hasta}T12:00:00Z`); t += 86_400_000) {
    dias.push(new Date(t).toISOString().slice(0, 10));
  }
  return dias;
}

test.describe("preparar: lo que el coordinador carga antes de arrancar (D-21)", () => {
  test.skip(PASO !== "preparar", "otro paso");

  test("cuenta con contrato, repartidores, vehículo y tarifas", async ({ page }) => {
    const marca = nuevaMarca();
    const cuenta = await crearCuentaEnsayo(page, marca);
    const contratos = await apiConSesion<unknown[]>(page, "GET", `/api/v1/cuentas/${cuenta.id}/contratos`);
    comprobar(contratos.length === 1, "cuenta nueva «IMILE Ensayo» con su contrato");

    // Repartidores, vehículo y tarifas no son de la cuenta: se crean una vez y las corridas siguientes los reutilizan.
    const fichas = await apiConSesion<{ id: string; nombre: string }[]>(page, "GET", "/api/v1/repartidores");
    const ids: string[] = [];
    for (const [i, nombre] of REPARTIDORES.entries()) {
      const ficha =
        fichas.find((f) => f.nombre === nombre) ??
        (await escribir<{ id: string }>(page, "POST", "/api/v1/repartidores", {
          nombre,
          activo: true,
          municipios: ["05045"],
          documentos: [{ tipo: "LICENCIA", numero: `ENSAYO-LIC-${i + 1}`, vence: fechaBogota(730), categoria: "A2" }],
        }));
      ids.push(ficha.id);
    }
    comprobar(ids.length === REPARTIDORES.length, `${ids.length} repartidores con licencia vigente`);

    const vehiculos = async () => apiConSesion<{ placa: string }[]>(page, "GET", "/api/v1/vehiculos");
    if (!(await vehiculos()).some((v) => v.placa === PLACA)) {
      await escribir(page, "POST", "/api/v1/vehiculos", {
        placa: PLACA,
        tipo: "MOTO",
        capacidad: 100,
        propietario_tipo: "LUCG",
        categoria_licencia_requerida: "A2",
        soat_vence: fechaBogota(730),
        rtm_vence: fechaBogota(730),
        conductores: ids.map((repartidor_id) => ({ repartidor_id, por_defecto: false })),
      });
    }
    comprobar((await vehiculos()).some((v) => v.placa === PLACA), "vehículo con sus conductores");

    for (const [i, id] of ids.entries()) {
      const tarifas = () => apiConSesion<unknown[]>(page, "GET", `/api/v1/repartidores/${id}/tarifas`);
      if ((await tarifas()).length === 0) {
        await escribir(page, "POST", `/api/v1/repartidores/${id}/tarifas`, {
          valor: "3500",
          vigente_desde: inicioMesAnterior(),
        });
      }
      comprobar((await tarifas()).length > 0, `tarifa del repartidor ${i + 1}`);
    }

    const dias = Array.from({ length: DIAS }, (_, i) => diaAtras(DIAS - i));
    guardar("corrida.json", { cuenta, dias } satisfies Corrida);
    terminarPaso();
  });
});

type Envio = { id: string; bultos: { id: string; codigo: string }[]; eventos: { tipo: string; payload: unknown }[] };

/** El envío de una guía o código; null si no hay ninguno (la API responde 404). */
async function envioDe(page: Page, ref: string): Promise<Envio | null> {
  try {
    const r = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
      page,
      "GET",
      `/api/v1/envios/resolver?ref=${encodeURIComponent(ref)}`,
    );
    if (r.resultado !== "ENCONTRADO") return null;
    return await apiConSesion<Envio>(page, "GET", `/api/v1/envios/${r.candidatos[0]!.envio_id}`);
  } catch (e) {
    if (String(e).includes("resolver: HTTP 404")) return null;
    throw e;
  }
}

type Conteo = {
  id: string;
  estado: string;
  contenido: { renglones: { grupo: string; envio_id: string | null }[] } | null;
};

test.describe("arranque: carga de los dos meses y conteo total (D-02..D-05)", () => {
  test.skip(PASO !== "arranque", "otro paso");

  test("los archivos, el conteo con un bulto sin leer y su NO_UBICADO", async ({ page }) => {
    const { cuenta } = leer<Corrida>("corrida.json");
    const historia = rango(inicioMesAnterior(), diaAtras(DIAS + 1));
    // Doce guías repartidas en la historia: ocho entregadas el mismo día y cuatro que siguen en bodega.
    const guias = Array.from({ length: 12 }, (_, i) => ({
      guia: `EN${cuenta.marca}-H${i + 1}`,
      dia: historia[Math.floor((i * historia.length) / 12)]!,
      entregada: i < 8,
    }));
    const meses = [...new Set(guias.map((g) => g.dia.slice(0, 7)))];
    for (const mes of meses) {
      const delMes = guias.filter((g) => g.dia.startsWith(mes));
      await importar(page, cuenta, "llegada", delMes.map((g): Fila => [g.guia, `${g.dia} 05:00:00`]));
      const entregas = delMes.filter((g) => g.entregada).map((g): Fila => [g.guia, `${g.dia} 09:00:00`]);
      if (entregas.length > 0) await importar(page, cuenta, "entregas", entregas);
    }
    const envios: Envio[] = [];
    for (const g of guias) {
      const envio = await envioDe(page, g.guia);
      if (envio) envios.push(envio);
    }
    exigir(envios.length === guias.length, `${envios.length} de ${guias.length} envíos nacieron de los archivos de ${meses.length} mes(es)`);
    const enBodega = envios.slice(8);
    const sinLeer = enBodega.at(-1)!;
    const eventosAntes = envios.map((e) => e.eventos.length).join();

    const [bodega] = await apiConSesion<{ id: string }[]>(page, "GET", "/api/v1/inventario/bodegas");
    exigir(Boolean(bodega), "hay una bodega activa");
    const { id } = await escribir<{ id: string }>(page, "POST", "/api/v1/inventario/conteos", { bodega_id: bodega!.id });
    const conteo = () => apiConSesion<Conteo>(page, "GET", `/api/v1/inventario/conteos/${id}`);
    const desconocido = `ENSAYO-${cuenta.marca}-SIN-ENVIO`;
    try {
      const codigos = [...enBodega.slice(0, -1).map((e) => e.bultos[0]!.codigo), desconocido];
      const resultados: string[] = [];
      for (const codigo of codigos) {
        const r = await escribir<{ resultado: string }>(page, "POST", `/api/v1/inventario/conteos/${id}/lecturas`, {
          codigo,
          hora_dispositivo: new Date().toISOString(),
        });
        resultados.push(r.resultado);
      }
      comprobar(
        resultados.join() === "LEIDO,LEIDO,LEIDO,NO_IDENTIFICADO",
        `conteo total: tres bultos leídos y un código sin envío (${resultados.join()})`,
      );
      await escribir(page, "POST", `/api/v1/inventario/conteos/${id}/cierre`, {});
    } finally {
      // Un conteo total abierto impediría el siguiente: si el paso falló antes de cerrarlo, se anula.
      if ((await conteo()).estado === "ABIERTO") {
        await escribir(page, "POST", `/api/v1/inventario/conteos/${id}/anulacion`, { motivo: "Ensayo 4.4 interrumpido" });
      }
    }

    const renglones = (await conteo()).contenido?.renglones ?? [];
    const grupo = (e: Envio) => renglones.find((r) => r.envio_id === e.id)?.grupo;
    comprobar(
      enBodega.slice(0, -1).every((e) => grupo(e) === "PRESENTE") && grupo(sinLeer) === "NO_ENCONTRADO",
      "el conteo cerrado da tres presentes y el no leído como no encontrado",
    );
    const despues = [];
    for (const g of guias) despues.push((await envioDe(page, g.guia))!.eventos.length);
    comprobar(despues.join() === eventosAntes, "el conteo no registró eventos");
    comprobar((await envioDe(page, desconocido)) === null, "el conteo no creó envíos");

    await escribir(page, "POST", "/api/v1/bodega/bloqueos", {
      bulto_id: sinLeer.bultos[0]!.id,
      motivo: "NO_UBICADO",
      conteo_id: id,
      hora_dispositivo: new Date().toISOString(),
    });
    const retenido = (await envioDe(page, guias.at(-1)!.guia))!;
    comprobar(
      retenido.eventos.some((e) => e.tipo === "BLOQUEADO" && JSON.stringify(e.payload).includes("NO_UBICADO")),
      "el no encontrado queda NO_UBICADO",
    );
    terminarPaso();
  });
});

/** Dos guías que llegan el día d`n`; la primera se entrega ese día, sin hoja de ruta. */
const llegadas = (marca: string, dia: string, n: number): Fila[] => [
  [`EN${marca}-D${n}-1`, `${dia} 05:00:00`],
  [`EN${marca}-D${n}-2`, `${dia} 05:01:00`],
];
const entregas = (marca: string, dia: string, n: number): Fila[] => [[`EN${marca}-D${n}-1`, `${dia} 09:00:00`]];

/** Los archivos de los días d`desde` a d`hasta`: uno de llegada y uno de entregas. */
const lote = (marca: string, dias: string[], desde: number, hasta: number) => {
  const numeros = Array.from({ length: hasta - desde + 1 }, (_, i) => desde + i);
  return {
    llegada: numeros.flatMap((n) => llegadas(marca, dias[n - 1]!, n)),
    entregas: numeros.flatMap((n) => entregas(marca, dias[n - 1]!, n)),
  };
};

type DiaLista = { dia: string; efecto: string; numero: number | null; entregas_sin_hoja: number | null };
type Avance = {
  situacion: string;
  numero: number;
  completado_el: string | null;
  casillas: unknown[];
  aviso: { tipo: string; dia: string } | null;
  reinicio: { error: string; corregido_el: string; vuelve_a_empezar: string } | null;
};

const avanceDe = (page: Page, cuentaId: string) =>
  apiConSesion<Avance>(page, "GET", `/api/v1/cruce/avance?cuenta_id=${cuentaId}`);

/** Lo que cada día simulado hace con los días seguidos: `SUMA1 … NO_SUMA …`. */
async function efectos(page: Page, cuentaId: string, dias: string[]): Promise<string[]> {
  const { items } = await apiConSesion<{ items: DiaLista[] }>(page, "GET", `/api/v1/cruce/dias?cuenta_id=${cuentaId}`);
  return dias.map((dia) => {
    const d = items.find((x) => x.dia === dia);
    return d ? `${d.efecto}${d.numero ?? ""}` : "sin medir";
  });
}

/** Espera el mismo estado en cada día de d`desde` a d`hasta`. */
async function esperarDias(page: Page, c: Corrida, desde: number, hasta: number, estado: string, que: string) {
  const dias = c.dias.slice(desde - 1, hasta);
  await esperar(que, dias.map(() => estado).join(" "), async () => {
    const vistos = [];
    for (const dia of dias) vistos.push(await estadoDia(page, c.cuenta.id, dia));
    return vistos.join(" ");
  });
}

test.describe("dias: cada resultado del cruce y los diez días (D-06..D-10, D-14)", () => {
  test.skip(PASO !== "dias", "otro paso");

  test("catorce días cargados en orden", async ({ page }) => {
    const c = leer<Corrida>("corrida.json");
    const { cuenta, dias } = c;
    const marca = cuenta.marca;
    const dia = (n: number) => dias[n - 1]!;
    const cargar = async (desde: number, hasta: number, extra: Fila[] = []) => {
      const archivos = lote(marca, dias, desde, hasta);
      await importar(page, cuenta, "llegada", [...archivos.llegada, ...extra]);
      await importar(page, cuenta, "entregas", archivos.entregas);
    };

    await cargar(1, 4);
    await esperarDias(page, c, 1, 4, "SIN_DIFERENCIAS:0", "d1 a d4 sin diferencias");
    await esperarDias(page, c, 6, 6, "EN_ESPERA:ENTREGAS+LLEGADA", "d6 en espera: ningún archivo llega a él");

    await escribir(page, "POST", `/api/v1/cruce/inicio?cuenta_id=${cuenta.id}`, { dia: dia(1) });
    // Los días de antes del inicio y de más de siete atrás no se habían recontado: el inicio manda volver a medirlos.
    await esperar("inicio registrado en d1 y sus días recontados", "4 recontados", async () => {
      let recontados = 0;
      for (const d of dias.slice(0, 4)) {
        const det = await detalleDia(page, cuenta.id, d);
        if (det && !det.midiendo && det.reconteo && det.reconteo.estado !== "PENDIENTE") recontados += 1;
      }
      return `${recontados} recontados`;
    });
    const sumados = (await efectos(page, cuenta.id, dias.slice(0, 4))).join(" ");
    comprobar(sumados === "SUMA1 SUMA2 SUMA3 SUMA4", `d1 a d4 suman (${sumados})`);

    // d6: sus llegadas, cuando ningún archivo de entregas de la cuenta llega hasta él.
    await importar(page, cuenta, "llegada", llegadas(marca, dia(6), 6));
    await esperarDias(page, c, 6, 6, "EN_ESPERA:ENTREGAS", "d6 en espera: solo falta el archivo de entregas");
    const enEspera = (await detalleDia(page, cuenta.id, dia(6)))!;
    comprobar(
      enEspera.diferencias === null &&
        enEspera.sin_causa === null &&
        enEspera.entregas_sin_hoja === null &&
        enEspera.comparacion.length === 0,
      "d6 en espera va sin cifras",
    );
    const primera = JSON.stringify(mediciones(enEspera)[0]);

    await importar(page, cuenta, "entregas", entregas(marca, dia(6), 6));
    await esperarDias(page, c, 6, 6, "SIN_DIFERENCIAS:0", "d6 se completa al llegar su archivo de entregas");
    const completo = (await detalleDia(page, cuenta.id, dia(6)))!;
    const ultima = mediciones(completo).at(-1)!;
    comprobar(
      ultima.motivo_medicion === "ARCHIVO_ENTREGAS" && ultima.resultado_anterior === "EN_ESPERA",
      `la medición nueva dice por qué y qué decía antes (${ultima.motivo_medicion}, ${ultima.resultado_anterior})`,
    );
    comprobar(JSON.stringify(mediciones(completo)[0]) === primera, "la primera medición de d6 sigue intacta");
    await esperarDias(page, c, 5, 5, "SIN_MOVIMIENTO:0", "d5 sin movimiento: ya hay archivos de los dos tipos que lo pasan");

    await cargar(7, 14, [[guiaLarga(`EN${marca}-D7`), `${dia(7)} 05:30:00`]]);
    await esperarDias(page, c, 7, 7, "POR_EXPLICAR:1", "d7 con una diferencia: una guía que el importador rechaza");
    await esperarDias(page, c, 8, 14, "SIN_DIFERENCIAS:0", "d8 a d14 sin diferencias");

    const antes = await efectos(page, cuenta.id, dias);
    comprobar(antes[4] === "NO_SUMA", `el día sin movimiento no suma ni interrumpe (${antes[4]})`);
    comprobar(antes[6] === "DETIENE" && antes[7] === "POR_DEFINIR", `d7 detiene y d8 queda por definir (${antes[6]}, ${antes[7]})`);
    const detenido = await avanceDe(page, cuenta.id);
    comprobar(
      detenido.numero === 5 && detenido.aviso?.tipo === "POR_EXPLICAR" && detenido.aviso.dia === dia(7),
      `el avance se detiene en 5 y avisa del día por explicar (${detenido.numero}, ${detenido.aviso?.tipo})`,
    );
    const limpio = (await detalleDia(page, cuenta.id, dia(8)))!;
    comprobar(
      (limpio.entregas_sin_hoja ?? 0) > 0 && limpio.diferencias === 0,
      `entregas sin hoja de ruta aparte, sin contar como diferencia (${limpio.entregas_sin_hoja})`,
    );

    const conDiferencia = (await detalleDia(page, cuenta.id, dia(7)))!;
    const anotadas = await escribir<{ cantidad: number; lote_id: string | null }>(
      page,
      "POST",
      `/api/v1/cruce/dias/${dia(7)}/causas?cuenta_id=${cuenta.id}`,
      {
        medicion_id: conDiferencia.medicion_id,
        causa: "ERROR_IMILE",
        nota: "Ensayo: guía más larga de lo que admite la plataforma",
        filtro: {},
      },
    );
    comprobar(anotadas.cantidad === 1 && anotadas.lote_id !== null, `causa anotada en lote (${anotadas.cantidad})`);
    await esperarDias(page, c, 7, 7, "EXPLICADO:1", "d7 explicado");

    await esperar("diez días completos; el día diez es d11", `COMPLETO ${dia(11)}`, async () => {
      const a = await avanceDe(page, cuenta.id);
      return `${a.situacion} ${a.completado_el}`;
    });
    const completos = await avanceDe(page, cuenta.id);
    comprobar(completos.numero === 13 && completos.casillas.length === 10, `13 días seguidos y diez casillas (${completos.numero})`);
    const despues = await efectos(page, cuenta.id, dias);
    comprobar(despues[6] === "SUMA6" && despues[13] === "SUMA13", `d7 recupera su número (${despues[6]}, ${despues[13]})`);
    terminarPaso();
  });
});

/** Cabeceras de una escritura de quien coordina, con su propia sesión. */
async function comoCoordinador(request: APIRequestContext) {
  const sesion = (await sesionPorApi(request, {
    email: process.env.E2E_USER_COORDINADOR!,
    password: process.env.E2E_PASS_COORDINADOR!,
  })) as unknown as { access_token: string };
  return { Authorization: `Bearer ${sesion.access_token}`, "Idempotency-Key": randomUUID() };
}

test.describe("cierre: error de la plataforma, logro y ningún correo (D-07, D-08)", () => {
  test.skip(PASO !== "cierre", "otro paso");

  test("el error reinicia, solo el superadministrador lo marca corregido y el logro sigue", async ({ page, request }) => {
    const { cuenta, dias } = leer<Corrida>("corrida.json");
    const api = process.env.BASE_URL_API;
    const d14 = dias[13]!;
    const logro = dias[10]!;
    const corregido = `/api/v1/cruce/dias/${d14}/error-corregido?cuenta_id=${cuenta.id}`;

    const antes = await avanceDe(page, cuenta.id);
    exigir(antes.situacion === "COMPLETO" && antes.completado_el === logro, "parte de los diez días ya completos");

    // La diferencia del último día llega con un archivo tardío.
    await importar(page, cuenta, "llegada", [[guiaLarga(`EN${cuenta.marca}-D14`), `${d14} 05:30:00`]]);
    await esperar("d14 cambia al llegar un archivo tardío", "POR_EXPLICAR:1", () => estadoDia(page, cuenta.id, d14));
    const det = (await detalleDia(page, cuenta.id, d14))!;
    await escribir(page, "POST", `/api/v1/cruce/dias/${d14}/causas?cuenta_id=${cuenta.id}`, {
      medicion_id: det.medicion_id,
      causa: "ERROR_PLATAFORMA",
      nota: "Ensayo: error de la plataforma simulado",
      filtro: {},
    });
    await esperar("d14 queda con error de la plataforma", "ERROR_PLATAFORMA:1", () => estadoDia(page, cuenta.id, d14));
    const [efecto] = await efectos(page, cuenta.id, [d14]);
    const roto = await avanceDe(page, cuenta.id);
    comprobar(
      efecto === "REINICIA" && roto.numero === 0 && roto.aviso?.tipo === "ERROR_PLATAFORMA",
      `el error vuelve a empezar la cuenta (${efecto}, ${roto.numero})`,
    );

    const intento = await page.request.fetch(`${api}${corregido}`, {
      method: "POST",
      headers: await comoCoordinador(request),
      data: { nota: "Ensayo: el coordinador intenta marcarlo" },
    });
    comprobar(intento.status() === 403, `el coordinador no puede marcarlo corregido (HTTP ${intento.status()})`);
    comprobar(
      (await detalleDia(page, cuenta.id, d14))!.error_plataforma?.corregido_en === null,
      "tras el intento sigue sin corregir",
    );

    await escribir(page, "POST", corregido, { nota: "Ensayo: error corregido por el superadministrador" });
    const marcado = (await detalleDia(page, cuenta.id, d14))!;
    const despues = await avanceDe(page, cuenta.id);
    comprobar(
      Boolean(marcado.error_plataforma?.corregido_en) &&
        despues.reinicio?.error === d14 &&
        despues.reinicio.vuelve_a_empezar === fechaBogota(1),
      "el superadministrador sí, y los días vuelven a empezar mañana",
    );
    comprobar((await efectos(page, cuenta.id, [d14]))[0] === "REINICIA", "d14 sigue reiniciando aunque esté corregido");
    comprobar(despues.situacion === "COMPLETO" && despues.completado_el === logro, "el logro de los diez días sigue");

    const reportes = await apiConSesion<{ total: number }>(page, "GET", `/api/v1/reportes/diarios?cuenta_id=${cuenta.id}`);
    comprobar(reportes.total === 0, `la cuenta no generó reportes ni correos de reporte (${reportes.total})`);

    await esperar("no queda ninguna medición en la cola", "0 en cola", async () => {
      let enCola = 0;
      for (const d of dias) if ((await detalleDia(page, cuenta.id, d))?.midiendo) enCola += 1;
      return `${enCola} en cola`;
    });
    terminarPaso();
  });
});
