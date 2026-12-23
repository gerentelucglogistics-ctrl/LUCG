import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect as expectBase } from "./bypass";
import { haySesion as hay, testConSesion as test } from "./consola";
import {
  anotar,
  bultosDe,
  cierreDe,
  ENVIOS,
  envioDetalle,
  escribirPrivado,
  exigir,
  guardarCorrida,
  hecho,
  hojaDe,
  intentar,
  KM_REGRESO_H3,
  leerCorrida,
  mismoDia,
  pruebasEntrega,
  pruebasNovedad,
  salida,
  sembrarH3,
  TELEFONOS,
  type ClaveEnvio,
  type Corrida,
  type EventoApi,
  type Evidencia,
  type GpsTelefono,
  type Telefono,
  type TelefonoH3,
} from "./compuerta-3-5-datos";
import { conflictoDelEnvio, detalleConflicto } from "./conflicto-datos";
import { tocar } from "./driver-sesion";
import type { Credenciales } from "./rutas-datos";
import { claveSesion } from "./sesion";

// Compuerta H3 de la fase 3.5 (D-11..D-14; R34, R40..R45) contra la consola y la API de dev, con la sesión del
// coordinador del simulacro. NO forma parte de e2e:dev ni de CI (proyecto `compuerta-dev-3-5`): la corre el agente con
// `scripts/compuerta-3-5.sh <paso> <salida>`, un paso por tramo; entre pasos el humano lleva los teléfonos con
// `03.5-H3-GUIA.md`. El estado queda en `<salida>/corrida.json`.
//
//   COMPUERTA_PASO=preparar   siembra la cuenta de simulacro sin conector, los 4 envíos de A (Android) y de B (iPhone),
//                             sus hojas de HOY y la asignación (D-12). El script genera luego `codigos.html`.
//   [tramo A del humano: instalar, recepción sin señal, «Todo subido», «recepción lista»]
//   COMPUERTA_PASO=salida     la recepción subió (cada bulto en poder de su repartidor) y registra la salida de las dos
//                             hojas (registrar_salida devuelve SALIDA_SIN_BULTOS sin la recepción).
//   [tramo B: guion sin señal, «Todo subido», E4 sin señal sin sincronizar, «conflicto listo»]
//   COMPUERTA_PASO=cerrar     por la API: retorna los bultos en la calle salvo el de E4, FALTANTE del de E4 con observación,
//                             legaliza el recaudo cobrado y registra el regreso con km → hojas CERRADA (D-14).
//   [tramo C: volver la señal, «El coordinador lo revisa», «Entendido», «listo»]
//   COMPUERTA_PASO=verificar  estados, 0 duplicados, 0 pérdidas, evidencias subidas con URL firmada que responde JPEG,
//                             conflicto de E4 ABIERTO (HOJA_CERRADA, 0 fotos pendientes), hora GPS por teléfono (R45,
//                             03.3-HUMAN-UAT 2) y una foto de E1 por teléfono en `<salida>/evidencias/`. Lee
//                             `<salida>/lectura-db.json` (hora GPS y subida_en), que el script deja antes: la API no expone
//                             la prueba de entrega en `/envios/{id}` (WR-06 de 3.3).
//   COMPUERTA_PASO=aplicar    en la consola «Conflictos» → «Aplicar» con motivo, por teléfono; luego E4 ENTREGADO, su prueba
//                             con fotos, el recaudo en poder en la hoja CERRADA y su legalización.
// El script corre `just custodia-dev comparar --cuenta` al final de verificar y aplicar (T-3.5-56).
//
// Datos personales: todo es sintético; sin capturas, trazas ni video; la salida va fuera del repo (700/600). Títulos,
// mensajes y resumen llevan solo códigos, estados, ids y conteos; los correos, claves y coordenadas nunca salen.

const expect = expectBase.configure({ timeout: 30_000 });

const PASO = process.env.COMPUERTA_PASO;
const PASOS = ["preparar", "salida", "cerrar", "verificar", "aplicar"];
const ARCHIVO_DB = "lectura-db.json";
const ARCHIVO_RESUMEN = "resumen.md";
/** Desfase máximo entre la hora del GPS y la hora del teléfono (03.3-HUMAN-UAT 2). */
const DESFASE_GPS_MAX_S = 10 * 60;
const MOTIVO_APLICAR = "Compuerta H3: el repartidor entregó sin señal antes del cierre; se aplica con la prueba del teléfono.";

const credencial = (x: Telefono): Credenciales | null => {
  const email = process.env[`SIMULACRO_USER_${x}`];
  const password = process.env[`SIMULACRO_PASS_${x}`];
  return email && password ? { email, password } : null;
};

// ---------------------------------------------------------------------------------------------------------------
// Ayudas
// ---------------------------------------------------------------------------------------------------------------

/** Id del usuario de la sesión de la consola (el coordinador del simulacro). */
async function usuarioDePagina(page: Page): Promise<string> {
  const crudo = await page.evaluate((k) => localStorage.getItem(k), claveSesion(process.env.E2E_SUPABASE_URL!));
  const id = crudo ? (JSON.parse(crudo) as { user?: { id?: string } }).user?.id : undefined;
  exigir(id, "la consola no tiene sesión");
  return id;
}

const contar = (eventos: EventoApi[], tipo: string, bultoId?: string) =>
  eventos.filter((e) => e.tipo === tipo && (bultoId === undefined || e.bulto_id === bultoId)).length;

/** Día de Bogotá de una hora ISO (para «un INTENTO_FALLIDO por día y envío»). */
const diaBogota = (iso: string) => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date(iso));

/** Una evidencia subida con URL firmada que responde 200 con image/jpeg; devuelve los bytes. */
async function descargarEvidencia(page: Page, ev: Evidencia, contexto: string): Promise<Buffer> {
  expect(ev.subida, `${contexto}: evidencia ${ev.clase} subida`).toBe(true);
  exigir(ev.url, `${contexto}: la evidencia ${ev.clase} no trae URL firmada`);
  const r = await page.request.get(ev.url);
  expect(r.status(), `${contexto}: URL firmada de ${ev.clase}`).toBe(200);
  expect(r.headers()["content-type"], `${contexto}: tipo de ${ev.clase}`).toContain("image/jpeg");
  return r.body();
}

type LecturaDb = {
  eventos: { id: string; envio_id: string; bulto_id: string | null; tipo: string; actor_id: string | null; hora_dispositivo: string | null; gps_hora: string | null }[];
  evidencias: { id: string; envio_id: string; clase: string; subida_en: string | null; de_conflicto: boolean }[];
};

/** Hora GPS de los INTENTO_EXITOSO e INTENTO_FALLIDO de un teléfono (R45): año actual y ≤ 10 min de la del teléfono. */
function gpsDelTelefono(db: LecturaDb, t: TelefonoH3, nombre: Telefono): GpsTelefono {
  const propios = db.eventos.filter((e) => e.actor_id === t.usuario_id && ["INTENTO_EXITOSO", "INTENTO_FALLIDO"].includes(e.tipo));
  const anio = new Date().getUTCFullYear();
  let cumplen = 0;
  let mayor: number | null = null;
  const conGps = propios.filter((e) => e.gps_hora);
  for (const e of conGps) {
    exigir(e.hora_dispositivo, `teléfono ${nombre}: evento ${e.id} con gps y sin hora_dispositivo`);
    const gps = new Date(e.gps_hora!);
    const desfase = Math.abs(gps.getTime() - new Date(e.hora_dispositivo).getTime()) / 1000;
    mayor = Math.max(mayor ?? 0, Math.round(desfase));
    if (gps.getUTCFullYear() === anio && desfase <= DESFASE_GPS_MAX_S) cumplen++;
  }
  return { eventos: propios.length, con_gps: conGps.length, cumplen, mayor_desfase_s: mayor };
}

/** ¿Los tramos A, B y C los jugaron teléfonos emulados (plan 23)? Lo dicen los pasos `tramo-* <A|B>: OK`. */
const conTelefonosEmulados = (c: Corrida) => TELEFONOS.some((t) => hecho(c, `tramo-c ${t}`));

/**
 * Lo que `verificar` no puede dar por cumplido con teléfonos emulados (plan 23): se anota como SUSTITUIDO, nunca como
 * cumplido, y queda en 03.5-HUMAN-UAT.md.
 */
function sustituidos(c: Corrida): string[] {
  if (!conTelefonosEmulados(c)) return [];
  return [
    "## Sustituido por teléfonos emulados (plan 23; pendiente en 03.5-HUMAN-UAT.md)",
    "",
    "- D-13 modelo y versión: Pixel 7 (Chromium) e iPhone 15 (WebKit) emulados por Playwright, no teléfonos reales.",
    "- Hora GPS (R45, 03.3-HUMAN-UAT 2): la posición es la geolocalización emulada; el chequeo de año y desfase pasa,",
    "  pero no prueba un GPS real (en WebKit el teléfono usa su propia hora si la del GPS no es creíble).",
    "- persist(): el valor anotado en tramo-a es el del navegador emulado, no el de Android ni iPhone reales.",
    "- Cámara sin galería: se comprobó `capture` en el campo y la foto es sintética; no se abrió una cámara real.",
    "- Marca de agua (R45): la foto de E1 en evidencias/ viene de la foto sintética; revisar la franja igual.",
    "- Recepción: los códigos se escribieron (no se escanearon con la cámara); el «cierre forzado» fue cerrar y reabrir",
    "  la página sin red, no desde las apps recientes del sistema.",
    "- «Cómo llegar», «Llamar» y «WhatsApp»: se comprobó que los enlaces existen; no se abrieron Maps, marcador ni WhatsApp.",
    "- iPhone sin instalar: Safari emulado sin `navigator.standalone` muestra «Instala la app para trabajar»; falta Safari real.",
    "- Lista guiada: los teléfonos emulados no marcan los 18 pasos de «Compuerta 3.5» (los marca una persona).",
    "",
  ];
}

// ---------------------------------------------------------------------------------------------------------------
// Pruebas
// ---------------------------------------------------------------------------------------------------------------

test.describe.configure({ mode: "serial" });
test.use({ screenshot: "off", trace: "off", video: "off" });

test.beforeEach(() => {
  test.skip(!hay(), "sin sesión de e2e (el setup se omitió por falta de variables)");
  exigir(PASOS.includes(PASO ?? ""), `COMPUERTA_PASO debe ser uno de: ${PASOS.join(", ")}`);
  exigir(process.env.BASE_URL_API, "falta BASE_URL_API");
  exigir(process.env.E2E_SUPABASE_URL, "falta E2E_SUPABASE_URL");
  exigir(credencial("A") && credencial("B"), "faltan SIMULACRO_USER_A/B o SIMULACRO_PASS_A/B (repartidores del simulacro)");
});

test.describe("preparar: cuenta de simulacro, 4 envíos por teléfono y hojas de hoy asignadas", () => {
  test.skip(PASO !== "preparar", "otro paso");

  test("siembra por la API (D-12)", async ({ page }) => {
    test.setTimeout(8 * 60_000);
    const carpeta = salida();
    exigir(!fs.existsSync(path.join(carpeta, "corrida.json")), "la salida ya tiene una corrida: usa otra carpeta");
    await page.goto("/consola");
    const corrida = await sembrarH3(page, { A: credencial("A")!, B: credencial("B")! }, await usuarioDePagina(page));
    guardarCorrida(carpeta, corrida);
    const hojas = TELEFONOS.map((t) => `${t}=${corrida.telefonos[t].hoja_numero}`).join(",");
    anotar(carpeta, corrida, `preparar: OK cuenta=${corrida.cuenta_id} envios=8 bultos=10 hojas=${hojas}`);
  });
});

test.describe("salida: recepción sincronizada y salida de las dos hojas", () => {
  test.skip(PASO !== "salida", "otro paso");

  test("cada bulto en poder de su repartidor y salida registrada (D-14)", async ({ page }) => {
    test.setTimeout(3 * 60_000);
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, "preparar"), "falta el paso preparar");
    mismoDia(c);
    await page.goto("/consola");

    for (const t of TELEFONOS) {
      const tel = c.telefonos[t];
      for (const k of ENVIOS) {
        const envio = await envioDetalle(page, tel.envios[k].envio_id);
        for (const b of tel.envios[k].bultos) {
          const x = envio.bultos.find((y) => y.id === b.id)!;
          expect(
            `${x.custodia_tipo}:${x.custodia_id === tel.usuario_id}`,
            `teléfono ${t} ${k}: la recepción de ${b.codigo} no subió (¿«Todo subido» en el teléfono?)`,
          ).toBe("REPARTIDOR:true");
        }
      }
      const r = await intentar(page, `/api/v1/hojas-ruta/${tel.hoja_id}/salida`, { hora_dispositivo: new Date().toISOString() });
      exigir(r.status < 300 || r.titulo === "SALIDA_YA_REGISTRADA", `salida de la hoja de ${t}: HTTP ${r.status} ${r.titulo}`);
      expect((await hojaDe(page, tel.hoja_id)).estado, `hoja de ${t}`).toBe("EN_CURSO");
    }
    anotar(carpeta, c, "salida: OK recepcion=10/10 hojas=EN_CURSO");
  });
});

test.describe("cerrar: retornos, FALTANTE de E4, legalización y regreso", () => {
  test.skip(PASO !== "cerrar", "otro paso");

  test("hojas CERRADA con E4 en la calle sin subir (D-14)", async ({ page }) => {
    test.setTimeout(4 * 60_000);
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, "salida"), "falta el paso salida");
    mismoDia(c);
    await page.goto("/consola");

    const lineas: string[] = [];
    for (const t of TELEFONOS) {
      const tel = c.telefonos[t];
      const e4 = tel.envios.E4.bultos[0]!;
      const envioE4 = await envioDetalle(page, tel.envios.E4.envio_id);
      // Si la entrega de E4 ya subió, el teléfono sincronizó antes de tiempo: no habría conflicto (avisar, no seguir).
      expect(envioE4.bultos[0]!.estado, `teléfono ${t}: E4 no debe estar entregado todavía (no sincronizar E4)`).not.toBe("ENTREGADO");

      const cierre = await cierreDe(page, tel.hoja_id);
      expect(cierre.hoja.estado, `hoja de ${t}`).toBe("EN_CURSO");
      const codigoDe = new Map(bultosDe(tel).map((b) => [b.id, b.codigo]));
      let retornados = 0;
      for (const b of cierre.sin_resolver.filter((x) => x.bulto_id !== e4.id)) {
        const codigo = codigoDe.get(b.bulto_id);
        exigir(codigo, `teléfono ${t}: hay un bulto sin resolver que no es de la corrida`);
        const r = await intentar(page, `/api/v1/hojas-ruta/${tel.hoja_id}/retornos`, { codigo, hora_dispositivo: new Date().toISOString() });
        const resultado = (r.cuerpo as { resultado?: string }).resultado;
        exigir(r.status < 300 && resultado === "RETORNADO", `retorno en la hoja de ${t}: HTTP ${r.status} ${r.titulo || resultado}`);
        retornados++;
      }
      const faltante = await intentar(page, `/api/v1/hojas-ruta/${tel.hoja_id}/faltantes`, {
        bulto_id: e4.id,
        observacion: "Compuerta H3: el repartidor no volvió con el bulto de E4 (entregado sin señal, sin subir).",
      });
      exigir(faltante.status < 300, `FALTANTE de E4 en la hoja de ${t}: HTTP ${faltante.status} ${faltante.titulo}`);

      const antes = await cierreDe(page, tel.hoja_id);
      const porLegalizar = (antes.recaudo ?? []).map((x) => x.envio_id);
      if (porLegalizar.length) {
        const l = await intentar(page, `/api/v1/hojas-ruta/${tel.hoja_id}/legalizaciones`, { envios: porLegalizar });
        exigir(l.status < 300, `legalización en la hoja de ${t}: HTTP ${l.status} ${l.titulo}`);
      }
      const regreso = await intentar(page, `/api/v1/hojas-ruta/${tel.hoja_id}/regreso`, {
        km: KM_REGRESO_H3,
        hora_dispositivo: new Date().toISOString(),
      });
      exigir(regreso.status < 300, `regreso de la hoja de ${t}: HTTP ${regreso.status} ${regreso.titulo}`);
      expect((await hojaDe(page, tel.hoja_id)).estado, `hoja de ${t}`).toBe("CERRADA");
      lineas.push(
        `${t}: retornados=${retornados} faltante=E4 legalizados=${porLegalizar.length} aviso_telefono=${antes.telefono?.aviso ?? "ninguno"}`,
      );
    }
    anotar(carpeta, c, `cerrar: OK hojas=CERRADA ${lineas.join(" | ")}`);
  });
});

test.describe("verificar: estados, duplicados, pérdidas, evidencias, conflicto y hora GPS", () => {
  test.skip(PASO !== "verificar", "otro paso");

  test("lo que llevaron los teléfonos llegó una sola vez y entero", async ({ page }) => {
    test.setTimeout(5 * 60_000);
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, "cerrar"), "falta el paso cerrar");
    const rutaDb = path.join(carpeta, ARCHIVO_DB);
    exigir(fs.existsSync(rutaDb), `falta ${ARCHIVO_DB} (lo deja el script antes de este paso)`);
    const db = JSON.parse(fs.readFileSync(rutaDb, "utf8")) as LecturaDb;
    await page.goto("/consola");

    const evidenciasDir = path.join(carpeta, "evidencias");
    fs.mkdirSync(evidenciasDir, { recursive: true, mode: 0o700 });
    const resumen: string[] = [];
    const telefonos = { ...c.telefonos };

    for (const t of TELEFONOS) {
      const tel = c.telefonos[t];
      const det = {} as Record<ClaveEnvio, Awaited<ReturnType<typeof envioDetalle>>>;
      for (const k of ENVIOS) det[k] = await envioDetalle(page, tel.envios[k].envio_id);
      const estadoBulto = (k: ClaveEnvio, i = 0) => det[k].bultos.find((b) => b.id === tel.envios[k].bultos[i]!.id)!.estado;

      // Estados esperados por envío (el guion de D-12).
      expect(estadoBulto("E1"), `${t} E1`).toBe("ENTREGADO");
      const e2 = [estadoBulto("E2", 0), estadoBulto("E2", 1)];
      expect(e2.filter((x) => x === "ENTREGADO"), `${t} E2: un bulto entregado (parcial)`).toHaveLength(1);
      const e2Otro = e2.find((x) => x !== "ENTREGADO")!;
      expect(["EN_PODER_REPARTIDOR", "EN_RUTA", "FALTANTE"], `${t} E2: el otro bulto volvió a bodega`).not.toContain(e2Otro);
      expect(estadoBulto("E3"), `${t} E3 (segunda visita)`).toBe("ENTREGADO");
      expect(estadoBulto("E4"), `${t} E4 antes de aplicar`).toBe("FALTANTE");

      // 0 duplicados: un INTENTO_EXITOSO por bulto entregado, un INTENTO_FALLIDO por día y envío, un RECAUDO_COBRADO por envío.
      for (const b of bultosDe(tel)) {
        const exitos = contar(det[b.clave].eventos, "INTENTO_EXITOSO", b.id);
        expect(exitos, `${t} ${b.clave}: INTENTO_EXITOSO de ${b.codigo}`).toBeLessThanOrEqual(1);
      }
      for (const k of ENVIOS) {
        // La novedad deja un INTENTO_FALLIDO por bulto: por día y envío, a lo sumo uno por bulto.
        const claves = det[k].eventos
          .filter((e) => e.tipo === "INTENTO_FALLIDO")
          .map((e) => `${diaBogota(e.hora_dispositivo ?? e.hora_servidor)}:${e.bulto_id}`);
        expect(claves.length, `${t} ${k}: INTENTO_FALLIDO repetido en un día`).toBe(new Set(claves).size);
        expect(contar(det[k].eventos, "RECAUDO_COBRADO"), `${t} ${k}: RECAUDO_COBRADO`).toBeLessThanOrEqual(1);
      }

      // 0 pérdidas: cada paso del guion tiene su evento.
      for (const b of bultosDe(tel)) {
        expect(contar(det[b.clave].eventos, "CUSTODIA_REPARTIDOR", b.id), `${t} ${b.codigo}: recepción`).toBe(1);
        expect(contar(det[b.clave].eventos, "RUTA_INICIADA", b.id), `${t} ${b.codigo}: inicio de ruta`).toBeGreaterThanOrEqual(1);
      }
      expect(contar(det.E1.eventos, "INTENTO_EXITOSO"), `${t} E1: entrega`).toBe(1);
      expect(contar(det.E2.eventos, "INTENTO_EXITOSO"), `${t} E2: entrega parcial`).toBe(1);
      expect(contar(det.E2.eventos, "RETORNO_BODEGA"), `${t} E2: retorno del bulto no entregado`).toBe(1);
      expect(contar(det.E3.eventos, "INTENTO_FALLIDO"), `${t} E3: novedad`).toBe(1);
      expect(contar(det.E3.eventos, "REPROGRAMADO"), `${t} E3: fecha acordada`).toBeGreaterThanOrEqual(1);
      expect(contar(det.E3.eventos, "INTENTO_EXITOSO"), `${t} E3: segunda visita`).toBe(1);
      expect(contar(det.E3.eventos, "RECAUDO_COBRADO"), `${t} E3: recaudo`).toBe(1);
      expect(contar(det.E3.eventos, "RECAUDO_LEGALIZADO"), `${t} E3: legalización`).toBe(1);
      expect(contar(det.E4.eventos, "INTENTO_EXITOSO"), `${t} E4: la entrega rechazada no es evento`).toBe(0);
      expect(contar(det.E4.eventos, "FALTANTE"), `${t} E4: FALTANTE`).toBe(1);
      const cierre = await cierreDe(page, tel.hoja_id);
      expect(cierre.hoja.estado, `hoja de ${t}`).toBe("CERRADA");
      expect(cierre.telefono?.pendientes_reportados, `${t}: pendientes reportados por el teléfono`).toBe(0);

      // Evidencias: todas con subida_en (base) y su URL firmada responde JPEG (API).
      const propias = db.evidencias.filter((e) => ENVIOS.some((k) => tel.envios[k].envio_id === e.envio_id));
      expect(propias.length, `${t}: evidencias de la corrida`).toBeGreaterThan(0);
      expect(propias.filter((e) => !e.subida_en).map((e) => e.clase), `${t}: evidencias sin subida_en`).toEqual([]);
      let urls = 0;
      let fotoE1: Buffer | null = null;
      for (const k of ENVIOS) {
        const pruebas = [...(await pruebasEntrega(page, tel.envios[k].envio_id)), ...(await pruebasNovedad(page, tel.envios[k].envio_id))];
        for (const p of pruebas) {
          for (const ev of p.evidencias) {
            const bytes = await descargarEvidencia(page, ev, `${t} ${k}`);
            urls++;
            if (k === "E1" && ev.clase === "FOTO" && !fotoE1) fotoE1 = bytes;
          }
        }
      }
      exigir(fotoE1, `${t}: E1 no tiene foto`);
      // Foto de E1 para revisar la franja con guía y hora (R45); fuera del repo, 700/600.
      fs.writeFileSync(path.join(evidenciasDir, `e1-telefono-${t.toLowerCase()}.jpg`), fotoE1, { mode: 0o600 });

      // Conflicto de E4: uno, ABIERTO, HOJA_CERRADA, 0 fotos pendientes y sus fotos firmadas.
      const conflictos = await conflictoDelEnvio(page, tel.envios.E4.envio_id);
      expect(conflictos, `${t} E4: un conflicto`).toHaveLength(1);
      const cf = conflictos[0]!;
      expect(`${cf.tipo}:${cf.motivo}:${cf.estado}`, `${t} E4: conflicto`).toBe("ENTREGA:HOJA_CERRADA:ABIERTO");
      const dc = await detalleConflicto(page, cf.id);
      expect(dc.evidencias_pendientes, `${t} E4: fotos pendientes del conflicto`).toBe(0);
      for (const ev of dc.evidencias as Evidencia[]) {
        await descargarEvidencia(page, ev, `${t} E4 conflicto`);
        urls++;
      }

      // Hora GPS (R45, 03.3-HUMAN-UAT 2): en el año actual y a ≤ 10 min de la hora_dispositivo del evento.
      const gps = gpsDelTelefono(db, tel, t);
      telefonos[t] = { ...tel, gps };
      expect(gps.cumplen, `${t}: eventos con gps cuya hora GPS no cumple (año o desfase > 10 min)`).toBe(gps.con_gps);
      if (t === "B") expect(gps.con_gps, "iPhone (B): al menos un evento con gps").toBeGreaterThanOrEqual(1);

      resumen.push(
        `- Teléfono ${t} (${tel.sistema}), hoja N.º ${tel.hoja_numero}: E1 ENTREGADO, E2 ${e2.join("+")}, E3 ENTREGADO, E4 FALTANTE` +
          ` con conflicto ${cf.id} ABIERTO; evidencias=${propias.length} urls_jpeg=${urls}; gps ${gps.cumplen}/${gps.con_gps} de ${gps.eventos}` +
          ` (mayor desfase ${gps.mayor_desfase_s ?? "—"} s); pendientes_reportados=0`,
      );
    }

    const conGps = { ...c, telefonos };
    guardarCorrida(carpeta, conGps);
    const final = anotar(carpeta, conGps, "verificar: OK");
    escribirPrivado(
      carpeta,
      ARCHIVO_RESUMEN,
      [
        "# Compuerta H3 de 3.5: resumen sin datos personales",
        "",
        `- Cuenta ${c.cuenta_id} (${c.prefijo}); fecha ${c.fecha}`,
        ...resumen,
        `- Fotos de E1 para revisar la marca de agua: ${evidenciasDir}`,
        "",
        "## Pasos",
        "",
        ...final.pasos.map((p) => `- ${p}`),
        "",
        ...sustituidos(final),
      ].join("\n"),
    );
  });
});

test.describe("aplicar: el coordinador aplica la entrega de E4 desde «Conflictos»", () => {
  test.skip(PASO !== "aplicar", "otro paso");

  test("E4 ENTREGADO con su prueba, recaudo en poder en la hoja CERRADA y legalizado", async ({ page }) => {
    test.setTimeout(5 * 60_000);
    const carpeta = salida();
    const c = leerCorrida(carpeta);
    exigir(hecho(c, "verificar"), "falta el paso verificar");
    const lineas: string[] = [];
    await page.goto("/consola");

    for (const t of TELEFONOS) {
      const tel = c.telefonos[t];
      const e4 = tel.envios.E4;
      // Repetir el paso no aplica dos veces: un conflicto ya APLICADO solo se comprueba.
      const [cf] = await conflictoDelEnvio(page, e4.envio_id);
      exigir(cf, `${t} E4: no hay conflicto`);
      if (cf.estado === "ABIERTO") {
        await page.goto(`/consola/rutas/conflictos?envio=${e4.envio_id}`);
        await expect(page.getByRole("heading", { name: "Conflictos", exact: true })).toBeVisible();
        await tocar(page, page.getByRole("button", { name: `Aplicar ${e4.guia}`, exact: true }));
        const dialogo = page.getByRole("dialog", { name: "Aplicar" });
        await dialogo.getByLabel("Motivo").fill(MOTIVO_APLICAR);
        await tocar(page, dialogo.getByRole("button", { name: "Aplicar", exact: true }));
        await expect(page.getByText(`Se aplicó la entrega del envío ${e4.guia}.`)).toBeVisible();
      }
      const despues = (await conflictoDelEnvio(page, e4.envio_id))[0]!;
      expect(despues.estado, `${t} E4: conflicto`).toBe("APLICADO");

      const envio = await envioDetalle(page, e4.envio_id);
      expect(envio.estado_operativo, `${t} E4`).toBe("ENTREGADO");
      expect(
        envio.eventos.filter((e) => e.tipo === "CORRECCION" && e.payload.conflicto_id === despues.id),
        `${t} E4: una CORRECCION del conflicto`,
      ).toHaveLength(1);
      expect(contar(envio.eventos, "RECAUDO_COBRADO"), `${t} E4: un RECAUDO_COBRADO`).toBe(1);

      const pruebas = await pruebasEntrega(page, e4.envio_id);
      expect(pruebas, `${t} E4: una prueba de entrega`).toHaveLength(1);
      const fotos = pruebas[0]!.evidencias.filter((x) => x.clase === "FOTO");
      expect(fotos.length, `${t} E4: fotos de la prueba`).toBeGreaterThanOrEqual(1);
      for (const ev of pruebas[0]!.evidencias) await descargarEvidencia(page, ev, `${t} E4 prueba`);

      // Recaudo de E4 en poder en la hoja CERRADA y su legalización.
      const cierre = await cierreDe(page, tel.hoja_id);
      expect(cierre.hoja.estado, `hoja de ${t}`).toBe("CERRADA");
      if (envio.estado_recaudo !== "LEGALIZADO") {
        expect((cierre.recaudo ?? []).map((x) => x.envio_id), `${t} E4: recaudo en poder en la hoja`).toContain(e4.envio_id);
        const l = await intentar(page, `/api/v1/hojas-ruta/${tel.hoja_id}/legalizaciones`, { envios: [e4.envio_id] });
        exigir(l.status < 300, `legalización de E4 en la hoja de ${t}: HTTP ${l.status} ${l.titulo}`);
        const r = (l.cuerpo as { resultados?: { resultado: string }[] }).resultados?.[0]?.resultado;
        expect(r, `${t} E4: legalización`).toBe("LEGALIZADO");
      }
      const legalizado = await envioDetalle(page, e4.envio_id);
      expect(legalizado.estado_recaudo, `${t} E4: recaudo`).toBe("LEGALIZADO");
      expect(contar(legalizado.eventos, "RECAUDO_LEGALIZADO"), `${t} E4: un RECAUDO_LEGALIZADO`).toBe(1);
      lineas.push(`${t}: conflicto ${despues.id} APLICADO, E4 ENTREGADO, recaudo LEGALIZADO`);
    }
    anotar(carpeta, c, `aplicar: OK ${lineas.join(" | ")}`);
    fs.appendFileSync(path.join(carpeta, ARCHIVO_RESUMEN), lineas.map((l) => `- aplicar ${l}\n`).join(""));
  });
});
