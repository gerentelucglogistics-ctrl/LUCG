import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { BrowserContext, Locator, Page } from "@playwright/test";
import { expect, test } from "./bypass";
import { apiConSesion, tokenDePagina } from "./consola";
import { esWebKit } from "./driver-sesion";
import type { RutaSinRed } from "./driver-sin-red-datos";
import { escribir, hoyBogota } from "./recepcion-datos";
import {
  asignarPorApi,
  crearHojaPorApi,
  credencialesRepartidor,
  fechaBogota,
  nuevaCorridaRutas,
  prepararRutas,
  type CorridaRutas,
  type Credenciales,
} from "./rutas-datos";

// Datos y ayudas de la compuerta de entrega sin red de 3.3 (R42, R45, D-08, D-20; plan 18). Todo por API con la sesión
// del administrador de e2e. Un repartidor por proyecto (Pitfall 11): _5 en Chromium y _6 en WebKit, distintos de los de
// driver-sin-red (_3, _4), así las dos compuertas corren en paralelo sin revocarse el teléfono ni compartir la hoja.
// Las reglas de entrega (foto y firma, solo el destinatario) se fijan SOLO en una cuenta DIRECTO que crea la corrida, con
// prefijo E2E-ENT y su propio contrato vigente: nunca se tocan las reglas de la cuenta IMILE ni de otras cuentas
// (T-3.3-67b). Ningún token ni correo se imprime: los errores solo llevan método, ruta sin ids y estado.

/** Prefijo de las cuentas y códigos de la corrida de entrega. */
export const PREFIJO_ENTREGA = "E2E-ENT";

/** Reglas del contrato de la cuenta de la corrida: foto y firma exigidas, solo recibe el destinatario. */
const REGLAS_ENTREGA = { evidencias_requeridas: ["foto", "firma"], receptores_permitidos: ["DESTINATARIO"] } as const;

/** JPEG válido para la cámara simulada (fixture sintética de `generar-fixtures.mjs`, sin personas ni documentos). */
const FOTO = path.resolve(__dirname, "fixtures/foto-exif6.jpg");

function exigir(condicion: boolean, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

/** Repartidor de e2e de la compuerta de entrega: _6 en los proyectos de WebKit, _5 en los de Chromium. */
export function sufijoEntrega(): "_5" | "_6" {
  return test.info().project.name.includes("webkit") ? "_6" : "_5";
}

/** Credenciales del repartidor de entrega del proyecto; si faltan variables la prueba se salta con el motivo. */
export function credencialesEntrega(): Credenciales {
  const sufijo = sufijoEntrega();
  const cred = credencialesRepartidor(sufijo);
  const faltan =
    !cred ||
    !process.env.E2E_USER_ADMIN ||
    !process.env.E2E_PASS_ADMIN ||
    !process.env.E2E_SUPABASE_URL ||
    !process.env.E2E_SUPABASE_PUBLISHABLE_KEY ||
    !process.env.BASE_URL_API;
  test.skip(
    faltan,
    `faltan E2E_USER_REPARTIDOR${sufijo}/E2E_PASS_REPARTIDOR${sufijo}, E2E_USER_ADMIN/E2E_PASS_ADMIN, E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY o BASE_URL_API`,
  );
  return cred!;
}

/** Corrida E2E-ENT-<marca>: la cuenta se llama igual que el prefijo, así la guarda puede comprobarlo. */
function corridaEntrega(): CorridaRutas {
  const base = nuevaCorridaRutas();
  const marca = base.prefijo.replace("E2E-RUT-", "");
  const prefijo = `${PREFIJO_ENTREGA}-${marca}`;
  return { ...base, prefijo, nombreCuenta: prefijo, codigos: [`${prefijo}-1`, `${prefijo}-2`] };
}

type CuentaCreada = { id: string; nombre: string; tipo: string };

/**
 * Cuenta DIRECTO de la corrida SIN contrato; la guarda comprueba que es la recién creada (no la de IMILE, tipo DIRECTO,
 * nombre con el prefijo de la corrida) y solo entonces le publica su contrato vigente desde hoy con las reglas de entrega.
 */
async function crearCuentaEntrega(page: Page, c: CorridaRutas): Promise<string> {
  const cuenta = await escribir<CuentaCreada>(page, "POST", "/api/v1/cuentas", { tipo: "DIRECTO", nombre: c.nombreCuenta });
  exigir(cuenta.id !== process.env.E2E_CUENTA_IMILE, "las reglas de entrega nunca se fijan en la cuenta IMILE");
  exigir(cuenta.tipo === "DIRECTO", "la cuenta de la corrida de entrega debe ser DIRECTO");
  exigir(cuenta.nombre.startsWith(`${PREFIJO_ENTREGA}-`) && cuenta.nombre === c.prefijo, "la cuenta no es la de esta corrida (E2E-ENT)");
  await escribir(page, "POST", `/api/v1/cuentas/${cuenta.id}/contratos`, {
    vigente_desde: hoyBogota(),
    // Subcontratista con el operador sintético de los demás e2e (ver crearCuenta en recepcion-datos.ts, D-21).
    modalidad_legal: "SUBCONTRATISTA",
    operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    reglas: REGLAS_ENTREGA,
  });
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: c.correos });
  return cuenta.id;
}

/**
 * Prepara la entrega de una corrida: la cuenta E2E-ENT con sus reglas, el envío de 2 bultos clasificados, la ficha y un
 * vehículo del repartidor del proyecto, la hoja de HOY (obtener-o-crear, D-05) y los 2 bultos asignados. Se llama ANTES
 * de `entrarConRuta`: el teléfono baja la ruta al ingresar.
 */
export async function prepararEntregaSinRed(admin: Page, cred: Credenciales): Promise<RutaSinRed> {
  const c = corridaEntrega();
  const d = await prepararRutas(admin, [cred], [`E2E Entrega ${sufijoEntrega().slice(1)}`], {
    corrida: c,
    crearCuenta: crearCuentaEntrega,
  });
  const r = d.repartidores[0]!;
  const hojaId = await crearHojaPorApi(admin, { repartidorId: r.repartidorId, fecha: fechaBogota(0), vehiculoId: r.vehiculoId });
  for (const bultoId of d.bultos) await asignarPorApi(admin, hojaId, bultoId);
  test.info().annotations.push({ type: "envio", description: d.envioId }, { type: "hoja", description: hojaId });
  return { ...d, hojaId, repartidorId: r.repartidorId, asignados: [...c.codigos] };
}

type Hoja = { id: string; estado: string; vehiculo_id: string };

export const hojaPorApi = (admin: Page, hojaId: string) => apiConSesion<Hoja>(admin, "GET", `/api/v1/hojas-ruta/${hojaId}`);

/**
 * Registra la salida de la hoja por la API, como bodega (D-17). La hoja es una por repartidor y día: si una corrida
 * anterior de hoy ya la sacó, 409 SALIDA_YA_REGISTRADA y la hoja sigue EN_CURSO.
 */
export async function registrarSalida(admin: Page, hojaId: string): Promise<void> {
  const ruta = `/api/v1/hojas-ruta/${hojaId}/salida`;
  const r = await admin.request.fetch(`${process.env.BASE_URL_API ?? ""}${ruta}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(admin)}`, "Idempotency-Key": randomUUID() },
    data: { hora_dispositivo: new Date().toISOString() },
  });
  const cuerpo = (await r.json().catch(() => ({}))) as { title?: string };
  if (!r.ok() && !(r.status() === 409 && cuerpo.title === "SALIDA_YA_REGISTRADA")) {
    throw new Error(`POST /api/v1/hojas-ruta/:id/salida: HTTP ${r.status()} ${cuerpo.title ?? ""}`.trim());
  }
  expect((await hojaPorApi(admin, hojaId)).estado).toBe("EN_CURSO");
}

export type PruebaEntrega = {
  entrega_id: string;
  bultos: string[];
  receptor_tipo: string;
  documento: string;
  evidencias: { id: string; clase: string; subida: boolean }[];
  evidencias_pendientes: number;
};

/** Pruebas de entrega del envío (documento enmascarado, evidencias y cuántas faltan por subir). */
export const entregasDelEnvio = (admin: Page, envioId: string) =>
  apiConSesion<PruebaEntrega[]>(admin, "GET", `/api/v1/envios/${envioId}/entregas`);

/** Estado operativo del envío derivado por la API (A2: ENTREGADO_PARCIAL / ENTREGADO). */
export const estadoDelEnvio = async (admin: Page, envioId: string) =>
  (await apiConSesion<{ estado_operativo: string }>(admin, "GET", `/api/v1/envios/${envioId}`)).estado_operativo;

/** El JPEG de la cámara simulada, con `lastModified` de ahora (la app rechaza fotos viejas de la galería). */
export const fotoSintetica = () => ({ name: "foto.jpg", mimeType: "image/jpeg", buffer: fs.readFileSync(FOTO) });

/**
 * Solo para repetir la corrida en el mismo día: la hoja del repartidor es una por día y no vuelve a ABIERTA, así que si
 * otra corrida de hoy ya registró la salida, la ruta guardada en el teléfono (IndexedDB `lucg-driver`, tabla `rutas`) se
 * marca ABIERTA con otra versión y se recarga SIN red, para que el ciclo no la reemplace antes de comprobar el aviso de
 * D-02. Al volver la red, la descarga real (otra versión) la reemplaza. No se usa `route`: en WebKit no intercepta las
 * peticiones que pasan por el service worker.
 */
export async function simularHojaAbierta(contexto: BrowserContext, page: Page): Promise<void> {
  await contexto.setOffline(true);
  await page.evaluate(
    () =>
      new Promise<void>((ok, mal) => {
        const pedido = indexedDB.open("lucg-driver");
        pedido.onerror = () => mal(pedido.error);
        pedido.onsuccess = () => {
          const tx = pedido.result.transaction("rutas", "readwrite");
          const rutas = tx.objectStore("rutas");
          const todas = rutas.getAll();
          todas.onsuccess = () => {
            for (const r of todas.result as { version: string; hoja: { estado: string } | null }[]) {
              if (r.hoja) r.hoja.estado = "ABIERTA";
              r.version = `${r.version}-simulada`;
              rutas.put(r);
            }
          };
          tx.oncomplete = () => {
            pedido.result.close();
            ok();
          };
          tx.onerror = () => mal(tx.error);
        };
      }),
  );
  await page.reload();
  await expect(page.getByRole("heading", { name: "Mi hoja de hoy" })).toBeVisible({ timeout: 20_000 });
}

/**
 * Deja la corrida sin efectos sobre las siguientes: desasigna lo que siga ASIGNADO del envío y desactiva los vehículos
 * de la corrida salvo el de la hoja, que sigue EN_CURSO hoy y no se puede cambiar (D-05). Lo entregado queda entregado.
 */
export async function limpiarEntrega(admin: Page, ruta: RutaSinRed): Promise<void> {
  const envio = await apiConSesion<{ bultos: { id: string; estado: string; hoja_ruta: { id: string } | null }[] }>(
    admin,
    "GET",
    `/api/v1/envios/${ruta.envioId}`,
  );
  for (const b of envio.bultos) {
    if (b.estado !== "ASIGNADO" || !b.hoja_ruta) continue;
    await escribir(admin, "POST", `/api/v1/hojas-ruta/${b.hoja_ruta.id}/desasignaciones`, {
      bulto_id: b.id,
      hora_dispositivo: new Date().toISOString(),
    });
  }
  const { vehiculo_id } = await hojaPorApi(admin, ruta.hojaId);
  for (const id of ruta.c.vehiculos) {
    if (id !== vehiculo_id) await escribir(admin, "PATCH", `/api/v1/vehiculos/${id}`, { activo: false });
  }
}

// --- firma (compartida por las compuertas de entrega 3.3 y del conflicto 3.5) ---------------------------------

/** Puntos del trazo de firma, en coordenadas de la ventana, dentro de la `caja` del lienzo. */
function trazo(caja: { x: number; y: number; height: number }) {
  const y = caja.y + caja.height / 2;
  const puntos = [{ x: caja.x + 20, y }];
  for (const dx of [60, 100, 140, 180, 220]) {
    const previo = puntos[puntos.length - 1]!;
    const destino = { x: caja.x + dx, y: y + (dx % 80) - 20 };
    for (let i = 1; i <= 4; i++) puntos.push({ x: previo.x + ((destino.x - previo.x) * i) / 4, y: previo.y + ((destino.y - previo.y) * i) / 4 });
  }
  return puntos;
}

/**
 * Firma con un trazo. En Chromium, con el ratón. En WebKit, con el dedo: eventos de puntero `touch` sobre el lienzo,
 * como los entrega Safari en el iPhone. `page.mouse` de WebKit en macOS no es confiable: según la pantalla del equipo
 * entrega coordenadas fuera de la página (clientX negativo) y el trazo no toca el lienzo.
 */
export async function firmar(page: Page, lienzo: Locator) {
  await lienzo.scrollIntoViewIfNeeded();
  const puntos = trazo((await lienzo.boundingBox())!);
  const primero = puntos[0]!;
  const ultimo = puntos[puntos.length - 1]!;
  if (!esWebKit(page)) {
    await page.mouse.move(primero.x, primero.y);
    await page.mouse.down();
    for (const p of puntos.slice(1)) await page.mouse.move(p.x, p.y);
    await page.mouse.up();
    return;
  }
  const dedo = { pointerId: 1, pointerType: "touch", isPrimary: true, bubbles: true, cancelable: true };
  await lienzo.dispatchEvent("pointerdown", { ...dedo, button: 0, buttons: 1, clientX: primero.x, clientY: primero.y });
  for (const p of puntos.slice(1)) {
    await page.waitForTimeout(20); // SignaturePad agrupa los movimientos cada 16 ms
    await lienzo.dispatchEvent("pointermove", { ...dedo, button: -1, buttons: 1, clientX: p.x, clientY: p.y });
  }
  await lienzo.dispatchEvent("pointerup", { ...dedo, button: 0, buttons: 0, clientX: ultimo.x, clientY: ultimo.y });
}

/** Píxeles con tinta en el lienzo de firma. */
export const tintaDelLienzo = (lienzo: Locator) =>
  lienzo.evaluate((c: HTMLCanvasElement) => {
    const datos = c.getContext("2d")!.getImageData(0, 0, c.width, c.height).data;
    let n = 0;
    for (let i = 3; i < datos.length; i += 4) if (datos[i]) n++;
    return n;
  });
