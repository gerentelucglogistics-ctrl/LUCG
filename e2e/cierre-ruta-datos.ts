import { randomBytes, randomUUID } from "node:crypto";
import type { APIRequestContext, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion } from "./consola";
import { registrarSalida } from "./driver-entrega-datos";
import { escribir, hoyBogota } from "./recepcion-datos";
import {
  asegurarFicha,
  asignarPorApi,
  crearHojaPorApi,
  crearVehiculo,
  credencialesRepartidor,
  fechaBogota,
  nuevaCorridaRutas,
  subirRelacion,
  type CorridaRutas,
  type Credenciales,
  type SufijoRepartidor,
} from "./rutas-datos";
import { sesionPorApi } from "./sesion";

// Datos y ayudas de la compuerta del cierre de ruta de 3.4 (R34, R44, D-09..D-15; plan 19). Todo por API: el
// administrador de e2e prepara la corrida y el repartidor sube su cola por `/sync/eventos` con un teléfono registrado
// por la API (sin la PWA: la consola es lo que se prueba). El grupo de repartidores _9, _10 y _11 (Pitfall 8) existe
// porque una hoja CERRADA es una por repartidor y día: se usa el primero sin hoja CERRADA hoy. Las reglas del contrato
// (intentos_max 1 y recaudo) se fijan SOLO en una cuenta DIRECTO que crea la corrida, con prefijo E2E-CIE: nunca en la
// cuenta IMILE ni en cuentas compartidas (T-3.4-65). Ningún token, correo ni contraseña se imprime.

/** Prefijo de las cuentas y códigos de la corrida del cierre. */
export const PREFIJO_CIERRE = "E2E-CIE";

/** Grupo del cierre de ruta (plan 3.4-18; _15, _16 y _17 del plan 3.5-15 para aguantar más despliegues al día, WR-09). */
const GRUPO: readonly SufijoRepartidor[] = ["_9", "_10", "_11", "_15", "_16", "_17"];

/** Recaudo en efectivo del envío que se entrega (pesos enteros: así lo escribe la relación y lo compara la API). */
export const RECAUDO = 25_000;

/**
 * Reglas del contrato de la corrida: un solo intento (la novedad deja el envío agotado y es el mismo que recibe el
 * intento extra en «Novedades»), recaudo permitido y entrega sin evidencias exigidas (la cola la arma la prueba).
 */
const REGLAS_CIERRE = {
  intentos_max: 1,
  recaudo_permitido: true,
  evidencias_requeridas: [],
  receptores_permitidos: ["DESTINATARIO"],
} as const;

const MUNICIPIO = "Apartadó";
const API = () => process.env.BASE_URL_API ?? "";

function exigir(condicion: boolean, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

/** Errores sin cuerpo ni token: método, ruta sin ids, estado y el código estable del error de dominio. */
async function fallo(metodo: string, ruta: string, r: { status(): number; json(): Promise<unknown> }): Promise<Error> {
  const cuerpo = (await r.json().catch(() => ({}))) as { title?: string };
  return new Error(`${metodo} ${ruta.replace(/[0-9a-f-]{36}/g, ":id")}: HTTP ${r.status()} ${cuerpo.title ?? ""}`.trim());
}

// --- repartidor del grupo -----------------------------------------------------------------------------------

export type RepartidorCierre = { sufijo: SufijoRepartidor; cred: Credenciales };

type UsuarioInterno = { id: string; repartidor_id: string | null };
type HojaResumen = { id: string; estado: string; repartidor_id: string };

/** Id del usuario de un repartidor de e2e, de su propia sesión por API (nunca se imprime). */
async function usuarioDe(request: APIRequestContext, cred: Credenciales): Promise<string> {
  const sesion = (await sesionPorApi(request, cred)) as { user?: { id?: string } };
  exigir(typeof sesion.user?.id === "string", "la sesión del repartidor de e2e no trae el id del usuario");
  return sesion.user.id;
}

/** El repartidor elegido, o por qué no hay ninguno (credenciales que faltan o cupo del día agotado). */
export type EleccionRepartidor = { repartidor: RepartidorCierre; motivo?: undefined } | { repartidor: null; motivo: string };

/**
 * Motivo legible de que no haya repartidor libre (WR-09 de la revisión de 3.4): separa los sufijos sin credenciales
 * (secretos `E2E_USER_REPARTIDOR_n` / `E2E_PASS_REPARTIDOR_n` que faltan) de los que ya cerraron su hoja de hoy.
 * Solo nombra sufijos, nunca correos ni contraseñas.
 */
function motivoSinRepartidor(grupo: string, sinCredenciales: readonly string[], cerraronHoy: readonly string[]): string {
  const partes = [
    ...(sinCredenciales.length ? [`faltan las credenciales de ${sinCredenciales.join(", ")} (E2E_USER/E2E_PASS_REPARTIDOR<n>)`] : []),
    ...(cerraronHoy.length ? [`ya cerraron hoy ${cerraronHoy.join(", ")} (una hoja CERRADA por repartidor y día)`] : []),
  ];
  return `sin repartidor libre del grupo ${grupo}: ${partes.join("; ")}`;
}

/**
 * El primer repartidor del grupo (por defecto el del cierre) con credenciales y sin hoja CERRADA hoy (Pitfall 8). Si no
 * hay, el motivo dice cuáles no tienen credenciales y cuáles ya cerraron hoy. Sin ficha todavía cuenta como libre: no
 * tiene hojas. El conflicto sin red de 3.5 lo usa con su propio grupo (_12, _13, _14).
 */
export async function repartidorLibre(
  admin: Page,
  grupo: readonly SufijoRepartidor[] = GRUPO,
  nombre = "de cierre",
): Promise<EleccionRepartidor> {
  const usuarios = await apiConSesion<UsuarioInterno[]>(admin, "GET", "/api/v1/usuarios?rol=repartidor");
  const hojas = await apiConSesion<HojaResumen[]>(admin, "GET", `/api/v1/hojas-ruta?fecha=${hoyBogota()}`);
  const sinCredenciales: SufijoRepartidor[] = [];
  const cerraronHoy: SufijoRepartidor[] = [];
  for (const sufijo of grupo) {
    const cred = credencialesRepartidor(sufijo);
    if (!cred) {
      sinCredenciales.push(sufijo);
      continue;
    }
    const usuarioId = await usuarioDe(admin.request, cred);
    const ficha = usuarios.find((u) => u.id === usuarioId)?.repartidor_id;
    if (!ficha || !hojas.some((h) => h.repartidor_id === ficha && h.estado === "CERRADA")) return { repartidor: { sufijo, cred } };
    cerraronHoy.push(sufijo);
  }
  return { repartidor: null, motivo: motivoSinRepartidor(nombre, sinCredenciales, cerraronHoy) };
}

// --- teléfono del repartidor por la API ---------------------------------------------------------------------

/** El teléfono simulado: token de la sesión del repartidor y el id del dispositivo registrado con ella. */
export type Telefono = { request: APIRequestContext; token: string; dispositivo: string };

type MiDispositivo = { autorizacion: { estado: string; texto_codigo: string; version: string | null } };

/**
 * Inicia sesión como el repartidor y registra un teléfono con esa sesión (como la PWA al ingresar): acepta antes la
 * autorización publicada si la tiene pendiente (D-05 de 3.2). Registrar reemplaza su teléfono anterior.
 */
export async function telefonoDelRepartidor(request: APIRequestContext, cred: Credenciales): Promise<Telefono> {
  const sesion = (await sesionPorApi(request, cred)) as { access_token?: string };
  exigir(typeof sesion.access_token === "string", "la sesión del repartidor no trae access_token");
  const token = sesion.access_token;
  const dispositivo = `e2e-cierre-${randomUUID()}`;
  const cabeceras = { Authorization: `Bearer ${token}`, "X-Dispositivo-Id": dispositivo };

  const mio = await request.get(`${API()}/api/v1/dispositivos/mio`, { headers: cabeceras });
  if (!mio.ok()) throw await fallo("GET", "/api/v1/dispositivos/mio", mio);
  const { autorizacion } = (await mio.json()) as MiDispositivo;
  if (autorizacion.estado === "PENDIENTE" && autorizacion.version) {
    const ruta = "/api/v1/aceptaciones-legales";
    const r = await request.post(`${API()}${ruta}`, {
      headers: { Authorization: `Bearer ${token}`, "Idempotency-Key": randomUUID() },
      data: {
        texto_codigo: autorizacion.texto_codigo,
        version: autorizacion.version,
        aceptado_en_dispositivo: new Date().toISOString(),
      },
    });
    if (!r.ok()) throw await fallo("POST", ruta, r);
  }
  const ruta = "/api/v1/dispositivos";
  const r = await request.post(`${API()}${ruta}`, {
    headers: { ...cabeceras, "Idempotency-Key": randomUUID() },
    data: { instalada: true, modelo: "E2E cierre" },
  });
  if (!r.ok()) throw await fallo("POST", ruta, r);
  return { request, token, dispositivo };
}

/** Un ítem de la cola del teléfono, armado como la PWA (id del teléfono, hora con zona). */
export type ItemCola = { id: string; tipo: string; hora_dispositivo: string; payload: Record<string, unknown> };
export type ResultadoItem = { id: string; resultado: "aceptado" | "duplicado" | "rechazado"; motivo: string | null };

const item = (tipo: string, payload: Record<string, unknown>): ItemCola => ({
  id: randomUUID(),
  tipo,
  hora_dispositivo: new Date().toISOString(),
  payload,
});

export const custodia = (bultoId: string) => item("CUSTODIA_REPARTIDOR", { bulto_id: bultoId, leido_por: "teclado" });
export const rutaIniciada = (bultoId: string) => item("RUTA_INICIADA", { bulto_id: bultoId });

/** ENTREGA al destinatario sin ubicación (D-04 de 3.3: no la bloquea) y, si se da, el recaudo cobrado en efectivo. */
export const entrega = (envioId: string, bultoId: string, recaudo?: number) =>
  item("ENTREGA", {
    envio_id: envioId,
    bultos: [bultoId],
    receptor: { tipo: "DESTINATARIO", nombre: "Receptor Prueba Cierre", documento_tipo: "CC", documento: "10203040" },
    ubicacion_falta: "SIN_PERMISO",
    ...(recaudo === undefined ? {} : { recaudo: String(recaudo) }),
  });

/** NOVEDAD «Destinatario ausente» con la foto de la fachada declarada (la API exige la foto; no se sube). */
export const novedadAusente = (envioId: string, bultoId: string) =>
  item("NOVEDAD", {
    envio_id: envioId,
    bultos: [bultoId],
    causa: "AUSENTE",
    evidencias: [{ id: randomUUID(), clase: "FOTO", sha256: randomBytes(32).toString("hex"), bytes: 2048 }],
    ubicacion_falta: "SIN_PERMISO",
  });

/**
 * Sube un lote como el repartidor (`Idempotency-Key` = `lote_id`, regla 4) y devuelve el resultado de cada ítem en el
 * orden enviado. `colaRestante` va en `X-Cola-Restante` (D-11): ítems que el teléfono dice tener sin subir.
 */
export async function subirComoRepartidor(tel: Telefono, items: ItemCola[], colaRestante?: number): Promise<ResultadoItem[]> {
  const ruta = "/api/v1/sync/eventos";
  const lote = randomUUID();
  const r = await tel.request.post(`${API()}${ruta}`, {
    headers: {
      Authorization: `Bearer ${tel.token}`,
      "X-Dispositivo-Id": tel.dispositivo,
      "Idempotency-Key": lote,
      ...(colaRestante === undefined ? {} : { "X-Cola-Restante": String(colaRestante) }),
    },
    data: { lote_id: lote, items },
  });
  if (!r.ok()) throw await fallo("POST", ruta, r);
  const { items: resultados } = (await r.json()) as { items: ResultadoItem[] };
  expect(resultados.map((x) => x.id)).toEqual(items.map((x) => x.id));
  return resultados;
}

// --- corrida del cierre -------------------------------------------------------------------------------------

/** Un envío de 1 bulto de la corrida. */
export type EnvioCierre = { envioId: string; bultoId: string; codigo: string; guia: string };

export type Cierre = {
  c: CorridaRutas;
  cuentaId: string;
  hojaId: string;
  repartidorId: string;
  vehiculoId: string;
  /** En orden: [entregado con recaudo, con novedad AUSENTE, sin resolver]. */
  envios: [EnvioCierre, EnvioCierre, EnvioCierre];
  telefono: Telefono;
};

/** Corrida E2E-CIE-<marca> con 3 códigos (un envío de 1 bulto por código); la cuenta se llama como el prefijo. */
function corridaCierre(): CorridaRutas {
  const base = nuevaCorridaRutas();
  const marca = base.prefijo.replace("E2E-RUT-", "");
  const prefijo = `${PREFIJO_CIERRE}-${marca}`;
  return { ...base, prefijo, nombreCuenta: prefijo, codigos: [`${prefijo}-1`, `${prefijo}-2`, `${prefijo}-3`] };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`): 3 envíos de 1 bulto en Apartadó; solo el primero con recaudo. */
function csvCierre(c: CorridaRutas): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...c.codigos.map(
      (codigo, i) =>
        `${c.prefijo}-E${i + 1};1;${codigo};Destinatario Cierre ${i + 1};300000003${i + 1};Calle 3${i + 1} # 3${i + 1}-3${i + 1};${MUNICIPIO};30000;${i === 0 ? RECAUDO : 0};`,
    ),
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

type CuentaCreada = { id: string; nombre: string; tipo: string };

/**
 * Cuenta DIRECTO de la corrida SIN contrato; la guarda comprueba que es la recién creada (no la de IMILE, tipo DIRECTO,
 * nombre con el prefijo de la corrida) y solo entonces le publica su contrato vigente desde hoy con las reglas del cierre.
 */
async function crearCuentaCierre(page: Page, c: CorridaRutas): Promise<string> {
  const cuenta = await escribir<CuentaCreada>(page, "POST", "/api/v1/cuentas", { tipo: "DIRECTO", nombre: c.nombreCuenta });
  exigir(cuenta.id !== process.env.E2E_CUENTA_IMILE, "las reglas del contrato nunca se fijan en la cuenta IMILE");
  exigir(cuenta.tipo === "DIRECTO", "la cuenta de la corrida del cierre debe ser DIRECTO");
  exigir(cuenta.nombre.startsWith(`${PREFIJO_CIERRE}-`) && cuenta.nombre === c.prefijo, "la cuenta no es la de esta corrida (E2E-CIE)");
  await escribir(page, "POST", `/api/v1/cuentas/${cuenta.id}/contratos`, {
    vigente_desde: hoyBogota(),
    // Subcontratista con el operador sintético de los demás e2e (ver crearCuenta en recepcion-datos.ts, D-21).
    modalidad_legal: "SUBCONTRATISTA",
    operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    reglas: REGLAS_CIERRE,
  });
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: c.correos });
  return cuenta.id;
}

/** Relación, recepción y clasificación (zona propuesta) de los 3 envíos de la corrida. */
async function prepararEnvios(admin: Page, c: CorridaRutas, cuentaId: string): Promise<Cierre["envios"]> {
  const relacionId = await subirRelacion(admin, c, cuentaId, csvCierre(c));
  await expect
    .poll(
      async () => {
        const r = await apiConSesion<{ estado: string; envios_creados: number }>(admin, "GET", `/api/v1/relaciones/${relacionId}`);
        return `${r.estado}:${r.envios_creados}`;
      },
      { timeout: 60_000, intervals: [500, 1_000, 2_000] },
    )
    .toBe(`ABIERTA:${c.codigos.length}`);
  const envios: EnvioCierre[] = [];
  for (const codigo of c.codigos) {
    const leido = await escribir<{ resultado: string }>(admin, "POST", `/api/v1/relaciones/${relacionId}/lecturas`, {
      codigo,
      hora_dispositivo: new Date().toISOString(),
    });
    expect(leido.resultado).toBe("RECIBIDO");
    const resuelto = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
      admin,
      "GET",
      `/api/v1/envios/resolver?ref=${encodeURIComponent(codigo)}`,
    );
    expect(resuelto.resultado).toBe("ENCONTRADO");
    const envioId = resuelto.candidatos[0]!.envio_id;
    const envio = await apiConSesion<{ guia_lucg: string; bultos: { id: string; codigo: string }[] }>(
      admin,
      "GET",
      `/api/v1/envios/${envioId}`,
    );
    const bultoId = envio.bultos.find((b) => b.codigo === codigo)!.id;
    const zona = await apiConSesion<{ zona_propuesta: { id: string } | null }>(admin, "GET", `/api/v1/bodega/envios/${envioId}/zona`);
    expect(zona.zona_propuesta, "el municipio de prueba debe tener una sola zona activa").not.toBeNull();
    await escribir(admin, "POST", "/api/v1/bodega/clasificaciones", {
      bulto_id: bultoId,
      zona_id: zona.zona_propuesta!.id,
      hora_dispositivo: new Date().toISOString(),
    });
    envios.push({ envioId, bultoId, codigo, guia: envio.guia_lucg });
  }
  return envios as Cierre["envios"];
}

type CierreApi = { sin_resolver: { bulto_id: string }[] };

/**
 * Una corrida anterior de hoy que falló a medias puede dejar la hoja EN_CURSO con bultos sin resolver, y entonces el
 * regreso nunca se habilita. Esos bultos (de otras corridas) se confirman FALTANTE con observación antes de empezar.
 */
async function resolverRestosDeHoy(admin: Page, hojaId: string, propios: string[]): Promise<void> {
  const cierre = await apiConSesion<CierreApi>(admin, "GET", `/api/v1/hojas-ruta/${hojaId}/cierre`);
  for (const b of cierre.sin_resolver.filter((x) => !propios.includes(x.bulto_id))) {
    await escribir(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/faltantes`, {
      bulto_id: b.bulto_id,
      observacion: "Corrida e2e anterior sin terminar.",
    });
  }
}

/**
 * Prepara la hoja del cierre: cuenta E2E-CIE con su contrato, 3 envíos de 1 bulto clasificados, ficha y vehículo del
 * repartidor, la hoja de HOY (obtener-o-crear, D-05) con los 3 asignados, recibidos por el teléfono y con la salida
 * registrada; después el teléfono sube RUTA_INICIADA de los 3, la ENTREGA del primero con su recaudo y la NOVEDAD
 * AUSENTE del segundo, avisando que le queda 1 ítem sin subir (`X-Cola-Restante: 1`). El tercero queda en la calle.
 */
export async function prepararCierre(admin: Page, r: RepartidorCierre): Promise<Cierre> {
  const c = corridaCierre();
  const cuentaId = await crearCuentaCierre(admin, c);
  const envios = await prepararEnvios(admin, c, cuentaId);
  const ficha = await asegurarFicha(admin, r.cred, `E2E Cierre ${r.sufijo.slice(1)}`);
  const vehiculo = await crearVehiculo(admin, c, { conductor: ficha.repartidorId, soatVence: fechaBogota(730) });
  const hojaId = await crearHojaPorApi(admin, { repartidorId: ficha.repartidorId, fecha: fechaBogota(0), vehiculoId: vehiculo.id });
  for (const e of envios) await asignarPorApi(admin, hojaId, e.bultoId);

  const telefono = await telefonoDelRepartidor(admin.request, r.cred);
  const recibidos = await subirComoRepartidor(telefono, envios.map((e) => custodia(e.bultoId)));
  expect(recibidos.map((x) => x.resultado)).toEqual(["aceptado", "aceptado", "aceptado"]);
  await registrarSalida(admin, hojaId);
  await resolverRestosDeHoy(admin, hojaId, envios.map((e) => e.bultoId));

  const [entregado, conNovedad] = envios;
  const ruta = await subirComoRepartidor(
    telefono,
    [
      ...envios.map((e) => rutaIniciada(e.bultoId)),
      entrega(entregado.envioId, entregado.bultoId, RECAUDO),
      novedadAusente(conNovedad.envioId, conNovedad.bultoId),
    ],
    1,
  );
  expect(ruta.map((x) => `${x.resultado}${x.motivo ? `:${x.motivo}` : ""}`)).toEqual(Array(5).fill("aceptado"));
  return { c, cuentaId, hojaId, repartidorId: ficha.repartidorId, vehiculoId: vehiculo.id, envios, telefono };
}

/** Estado de un bulto derivado por la API. */
export async function estadoDelBulto(admin: Page, envio: EnvioCierre): Promise<string> {
  const e = await apiConSesion<{ bultos: { id: string; estado: string }[] }>(admin, "GET", `/api/v1/envios/${envio.envioId}`);
  return e.bultos.find((b) => b.id === envio.bultoId)!.estado;
}

/** Lectura de asignación (no escribe nada) de un código en una hoja: ASIGNABLE, INTENTOS_AGOTADOS, … */
export async function lecturaDeAsignacion(admin: Page, hojaId: string, codigo: string): Promise<string> {
  const r = await apiConSesion<{ resultado: string }>(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/lecturas`, {
    codigo,
    hora_dispositivo: new Date().toISOString(),
  });
  return r.resultado;
}
