import { randomInt, randomUUID } from "node:crypto";
import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, tokenDePagina } from "./consola";
import { crearCuenta, escribir, hoyBogota, nuevaCorrida, type Corrida } from "./recepcion-datos";
import { sesionPorApi } from "./sesion";

// Datos sintéticos del e2e de hojas de ruta y vehículos (plan 03.1-17). Por API, con la sesión de administrador de la
// página: una cuenta DIRECTO nueva con UN envío de 2 bultos recibidos y clasificados, las fichas de los repartidores de
// e2e (licencia A2 vigente y municipio) y un vehículo apto por repartidor. Repetibles en el mismo día y entre días: la
// regla de una hoja por repartidor y fecha (D-05) no deja borrar hojas, así que `crearHojaPorApi` es obtener-o-crear,
// las placas son aleatorias con reintento y los vehículos de la corrida no se marcan «por defecto» y se desactivan al
// limpiar. Nada real: prefijo E2E-RUT, placas que empiezan por Z, nombres de prueba; ningún correo en el código.

const MUNICIPIO = "05045"; // Apartadó: el municipio del envío sintético y de las fichas (sin aviso de zona).
const CATEGORIA = "A2";
const TIPO = "MOTO";
const LETRAS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
const INTENTOS_PLACA = 3;

export type CorridaRutas = Corrida & {
  /** Los bultos del envío de la corrida: 2 por defecto; la compuerta de novedad 3.4 usa 1. */
  codigos: [string, ...string[]];
  /** Vehículos creados en la corrida (por API o por la consola): se desactivan al limpiar. */
  vehiculos: string[];
};

/** Credenciales de un repartidor de e2e; null si faltan (las pruebas se saltan con un mensaje). */
export type Credenciales = { email: string; password: string };

/**
 * Sufijo de las variables del repartidor de e2e: "" y "_2" son los de 3.1 (driver-hoja, transferencia); "_3" y "_4" los
 * de la compuerta 3.2 y "_5" y "_6" los de la compuerta de entrega 3.3, uno por proyecto (Chromium y WebKit) para que no
 * se revoquen el teléfono entre sí (Pitfall 11). En 3.4 (Pitfall 8): "_7" y "_8" la compuerta de novedad y "_9", "_10" y
 * "_11" el grupo del cierre de ruta. En 3.5 (Pitfall 9): "_12", "_13" y "_14" el grupo del conflicto sin red y "_15", "_16"
 * y "_17" amplían el grupo del cierre de ruta.
 */
export type SufijoRepartidor =
  | ""
  | "_2"
  | "_3"
  | "_4"
  | "_5"
  | "_6"
  | "_7"
  | "_8"
  | "_9"
  | "_10"
  | "_11"
  | "_12"
  | "_13"
  | "_14"
  | "_15"
  | "_16"
  | "_17";

export const credencialesRepartidor = (sufijo: SufijoRepartidor): Credenciales | null => {
  const email = process.env[`E2E_USER_REPARTIDOR${sufijo}`];
  const password = process.env[`E2E_PASS_REPARTIDOR${sufijo}`];
  return email && password ? { email, password } : null;
};

export type Repartidor = { usuarioId: string; repartidorId: string; nombre: string; vehiculoId: string };

export type Rutas = {
  c: CorridaRutas;
  cuentaId: string;
  envioId: string;
  /** Ids de los bultos en el orden de `c.codigos`. */
  bultos: [string, ...string[]];
  repartidores: Repartidor[];
};

/** Hoy + `dias` en America/Bogota (AAAA-MM-DD). */
export function fechaBogota(dias: number): string {
  const d = new Date(`${hoyBogota()}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dias);
  return d.toISOString().slice(0, 10);
}

export function nuevaCorridaRutas(): CorridaRutas {
  const base = nuevaCorrida(false);
  const marca = base.prefijo.replace("E2E-REC-", "");
  const prefijo = `E2E-RUT-${marca}`;
  return {
    ...base,
    prefijo,
    nombreCuenta: `E2E Rutas ${marca}`,
    codigos: [`${prefijo}-1`, `${prefijo}-2`],
    vehiculos: [],
  };
}

/** Placa sintética AAA00A: Z, dos letras, dos dígitos y una letra aleatorios (17 576 000 combinaciones). */
export function placaSintetica(): string {
  const letra = () => LETRAS[randomInt(LETRAS.length)]!;
  return `Z${letra()}${letra()}${randomInt(10)}${randomInt(10)}${letra()}`;
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`): un envío con un bulto por código de la corrida, en Apartadó. */
function csvRelacion(c: CorridaRutas): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    `${c.prefijo}-E;${c.codigos.length};"${c.codigos.join(";")}";Destinatario Rutas;3000000021;Calle 21 # 21-21;Apartadó;30000;0;`,
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

/** Errores sin cuerpo ni token: método, ruta sin ids, estado y el código estable del error de dominio. */
async function fallo(metodo: string, ruta: string, r: { status(): number; json(): Promise<unknown> }): Promise<Error> {
  const cuerpo = (await r.json().catch(() => ({}))) as { title?: string };
  return new Error(`${metodo} ${ruta.replace(/[0-9a-f-]{36}/g, ":id")}: HTTP ${r.status()} ${cuerpo.title ?? ""}`.trim());
}

/** Sube la relación .csv de la corrida (por defecto, la de un envío con los códigos de la corrida) y devuelve su id. */
export async function subirRelacion(page: Page, c: CorridaRutas, cuentaId: string, csv: Buffer = csvRelacion(c)): Promise<string> {
  const ruta = "/api/v1/relaciones";
  const r = await page.request.fetch(`${process.env.BASE_URL_API ?? ""}${ruta}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    multipart: {
      archivo: { name: `${c.prefijo}.csv`, mimeType: "text/csv", buffer: csv },
      cuenta_id: cuentaId,
      fecha_anunciada: hoyBogota(),
    },
  });
  if (!r.ok()) throw await fallo("POST", ruta, r);
  return ((await r.json()) as { id: string }).id;
}

type EnvioBultos = { bultos: { id: string; codigo: string; estado: string; hoja_ruta: { id: string } | null }[] };

/** Crea la cuenta DIRECTO de la corrida y devuelve su id (por defecto, `crearCuenta` de recepcion-datos). */
export type CreadorCuenta = (page: Page, c: CorridaRutas) => Promise<string>;

/** Cuenta, relación, recepción y clasificación (zona propuesta) del envío de 2 bultos. Devuelve el envío y sus bultos. */
async function prepararEnvio(page: Page, c: CorridaRutas, crear: CreadorCuenta) {
  const cuentaId = await crear(page, c);
  const relacionId = await subirRelacion(page, c, cuentaId);
  // El worker procesa la relación y la deja ABIERTA con su envío.
  await expect
    .poll(
      async () => {
        const r = await apiConSesion<{ estado: string; envios_creados: number }>(page, "GET", `/api/v1/relaciones/${relacionId}`);
        return `${r.estado}:${r.envios_creados}`;
      },
      { timeout: 60_000, intervals: [500, 1_000, 2_000] },
    )
    .toBe("ABIERTA:1");
  for (const codigo of c.codigos) {
    const r = await escribir<{ resultado: string }>(page, "POST", `/api/v1/relaciones/${relacionId}/lecturas`, {
      codigo,
      hora_dispositivo: new Date().toISOString(),
    });
    expect(r.resultado).toBe("RECIBIDO");
  }
  const resuelto = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
    page,
    "GET",
    `/api/v1/envios/resolver?ref=${encodeURIComponent(c.codigos[0])}`,
  );
  expect(resuelto.resultado).toBe("ENCONTRADO");
  const envioId = resuelto.candidatos[0]!.envio_id;
  const zona = await apiConSesion<{ zona_propuesta: { id: string } | null }>(page, "GET", `/api/v1/bodega/envios/${envioId}/zona`);
  expect(zona.zona_propuesta, "el municipio de prueba debe tener una sola zona activa").not.toBeNull();
  const envio = await apiConSesion<EnvioBultos>(page, "GET", `/api/v1/envios/${envioId}`);
  const bultos = c.codigos.map((codigo) => envio.bultos.find((b) => b.codigo === codigo)!.id) as Rutas["bultos"];
  for (const bulto_id of bultos) {
    await escribir(page, "POST", "/api/v1/bodega/clasificaciones", {
      bulto_id,
      zona_id: zona.zona_propuesta!.id,
      hora_dispositivo: new Date().toISOString(),
    });
  }
  return { cuentaId, envioId, bultos };
}

type UsuarioInterno = { id: string; roles: string[]; repartidor_id: string | null };
type Ficha = { id: string; nombre: string };

/**
 * Ficha del repartidor de e2e ligada a su usuario, activa, con LICENCIA A2 vigente y el municipio de la corrida:
 * la crea y la liga si el usuario no tiene ficha, o la actualiza si ya la tiene. El id del usuario sale de su propia
 * sesión por API (nunca se imprime); el usuario lo crea `sembrar-usuario-repartidor.sh`.
 */
export async function asegurarFicha(page: Page, cred: Credenciales, nombre: string): Promise<Omit<Repartidor, "vehiculoId">> {
  const sesion = (await sesionPorApi(page.request, cred)) as { user?: { id?: string } };
  const usuarioId = sesion.user?.id;
  if (!usuarioId) throw new Error("la sesión del repartidor de e2e no trae el id del usuario");
  const usuarios = await apiConSesion<UsuarioInterno[]>(page, "GET", "/api/v1/usuarios?rol=repartidor");
  const usuario = usuarios.find((u) => u.id === usuarioId);
  if (!usuario) throw new Error("el repartidor de e2e no está en app.usuarios con rol repartidor (sembrar-usuario-repartidor.sh)");
  const datos = {
    activo: true,
    documentos: [{ tipo: "LICENCIA", numero: `E2E-LIC-${nombre.slice(-1)}`, vence: fechaBogota(730), categoria: CATEGORIA }],
    municipios: [MUNICIPIO],
  };
  if (usuario.repartidor_id) {
    const ficha = await escribir<Ficha>(page, "PATCH", `/api/v1/repartidores/${usuario.repartidor_id}`, datos);
    return { usuarioId, repartidorId: ficha.id, nombre: ficha.nombre };
  }
  const ficha = await escribir<Ficha>(page, "POST", "/api/v1/repartidores", { nombre, ...datos });
  await escribir(page, "PATCH", `/api/v1/usuarios/${usuarioId}`, { roles: usuario.roles, repartidor_id: ficha.id });
  return { usuarioId, repartidorId: ficha.id, nombre: ficha.nombre };
}

export type DatosVehiculo = { conductor: string; soatVence: string };

/**
 * Vehículo de la corrida (MOTO, licencia A2, RTM vigente) con el repartidor como conductor autorizado y SIN marca «por
 * defecto» (corridas repetidas no chocan con POR_DEFECTO_DUPLICADO; la hoja recibe el vehiculo_id explícito). Ante 409
 * PLACA_DUPLICADA reintenta con otra placa, hasta 3 veces. Queda en `c.vehiculos` para desactivarlo al limpiar.
 */
export async function crearVehiculo(page: Page, c: CorridaRutas, d: DatosVehiculo): Promise<{ id: string; placa: string }> {
  for (let intento = 1; ; intento++) {
    try {
      const v = await escribir<{ id: string; placa: string }>(page, "POST", "/api/v1/vehiculos", {
        placa: placaSintetica(),
        tipo: TIPO,
        capacidad: 30,
        propietario_tipo: "LUCG",
        categoria_licencia_requerida: CATEGORIA,
        soat_vence: d.soatVence,
        rtm_vence: fechaBogota(730),
        conductores: [{ repartidor_id: d.conductor, por_defecto: false }],
      });
      c.vehiculos.push(v.id);
      return v;
    } catch (e) {
      if (intento >= INTENTOS_PLACA || !String(e).includes("PLACA_DUPLICADA")) throw e;
    }
  }
}

/**
 * Prepara por API la corrida: cuenta y envío de 2 bultos clasificados, la ficha de cada repartidor dado (en orden: A, B)
 * y un vehículo apto por repartidor. `nombres` son los de las fichas nuevas (la compuerta usa los suyos para no chocar
 * con los repartidores de e2e en los selectores de la consola). La página ya debe tener la sesión de administrador.
 * `opciones` deja usar otra corrida y otra forma de crear la cuenta (la compuerta de entrega 3.3 fija sus reglas).
 */
export async function prepararRutas(
  page: Page,
  creds: Credenciales[],
  nombres: readonly string[] = ["E2E Repartidor A", "E2E Repartidor B"],
  opciones: { corrida?: CorridaRutas; crearCuenta?: CreadorCuenta } = {},
): Promise<Rutas> {
  const c = opciones.corrida ?? nuevaCorridaRutas();
  const { cuentaId, envioId, bultos } = await prepararEnvio(page, c, opciones.crearCuenta ?? crearCuenta);
  const repartidores: Repartidor[] = [];
  for (const [i, cred] of creds.entries()) {
    const ficha = await asegurarFicha(page, cred, nombres[i]!);
    const v = await crearVehiculo(page, c, { conductor: ficha.repartidorId, soatVence: fechaBogota(730) });
    repartidores.push({ ...ficha, vehiculoId: v.id });
  }
  return { c, cuentaId, envioId, bultos, repartidores };
}

type Hoja = { id: string; estado: string; vehiculo_id: string };

/**
 * Obtener-o-crear la hoja del repartidor en `fecha` (D-05: una por repartidor y fecha, no se borran). 201 → la nueva;
 * 409 HOJA_YA_EXISTE → la existente y, si sigue ABIERTA con otro vehículo (p. ej. uno que desactivó la limpieza de una
 * corrida anterior), se le pone el vehículo apto de esta corrida con PATCH /vehiculo. EN_CURSO se devuelve tal cual;
 * cualquier otro error se propaga. Devuelve el id de la hoja.
 */
export async function crearHojaPorApi(
  page: Page,
  { repartidorId, fecha, vehiculoId }: { repartidorId: string; fecha: string; vehiculoId: string },
): Promise<string> {
  const ruta = "/api/v1/hojas-ruta";
  const r = await page.request.fetch(`${process.env.BASE_URL_API ?? ""}${ruta}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    data: { repartidor_id: repartidorId, fecha, vehiculo_id: vehiculoId },
  });
  if (r.status() === 201) return ((await r.json()) as Hoja).id;
  const cuerpo = (await r.json().catch(() => ({}))) as { title?: string; extra?: { hoja_ruta_id?: string } };
  const id = cuerpo.extra?.hoja_ruta_id;
  if (r.status() !== 409 || cuerpo.title !== "HOJA_YA_EXISTE" || !id) {
    throw new Error(`POST ${ruta}: HTTP ${r.status()} ${cuerpo.title ?? ""}`.trim());
  }
  const hoja = await apiConSesion<Hoja>(page, "GET", `${ruta}/${id}`);
  if (hoja.estado === "ABIERTA" && hoja.vehiculo_id !== vehiculoId) {
    await escribir(page, "PATCH", `${ruta}/${id}/vehiculo`, { vehiculo_id: vehiculoId });
  }
  return id;
}

/** Asigna un bulto a la hoja por API (ASIGNADO), con su propia Idempotency-Key. */
export async function asignarPorApi(page: Page, hojaId: string, bultoId: string): Promise<void> {
  const r = await escribir<{ resultado: string }>(page, "POST", `/api/v1/hojas-ruta/${hojaId}/asignaciones`, {
    bulto_id: bultoId,
    hora_dispositivo: new Date().toISOString(),
  });
  expect(["ASIGNADO", "EN_ESTA_HOJA"]).toContain(r.resultado);
}

/** Elige una opción de un Selector (Radix) por su etiqueta. */
export async function elegir(page: Page, dentro: Locator, etiqueta: string, opcion: string | RegExp) {
  await dentro.getByLabel(etiqueta, { exact: true }).click();
  await page.getByRole("option", { name: opcion, exact: typeof opcion === "string" }).click();
}

type Catalogos = { tipos: { codigo: string; nombre: string }[]; categorias: { codigo: string; nombre: string }[] };

export type VehiculoConsola = { conductor: string; soatVence: string; capacidad?: number };

/**
 * Crea un vehículo por la consola (MOTO, licencia A2, el conductor por el nombre de su ficha, sin «por defecto») desde
 * la pantalla de Vehículos ya abierta. Ante «placa duplicada» prueba otra placa, hasta 3 veces. Queda en `c.vehiculos`.
 */
export async function crearVehiculoEnConsola(
  page: Page,
  c: CorridaRutas,
  { conductor, soatVence, capacidad = 30 }: VehiculoConsola,
): Promise<{ id: string; placa: string }> {
  const catalogos = await apiConSesion<Catalogos>(page, "GET", "/api/v1/vehiculos/catalogos");
  const tipo = catalogos.tipos.find((t) => t.codigo === TIPO)!.nombre;
  const categoria = catalogos.categorias.find((x) => x.codigo === CATEGORIA)!.nombre;
  await page.getByRole("button", { name: "Nuevo vehículo", exact: true }).click();
  const dialogo = page.getByRole("dialog", { name: "Nuevo vehículo" });
  await elegir(page, dialogo, "Tipo de vehículo", tipo);
  await elegir(page, dialogo, "Categoría de licencia requerida", categoria);
  await dialogo.getByLabel("Capacidad en bultos", { exact: true }).fill(String(capacidad));
  await dialogo.getByLabel("Vencimiento del SOAT", { exact: true }).fill(soatVence);
  await dialogo.getByLabel("Vencimiento de la revisión técnico-mecánica", { exact: true }).fill(fechaBogota(730));
  await elegir(page, dialogo, "Agregar conductor", conductor);
  await dialogo.getByRole("button", { name: "Agregar", exact: true }).click();
  for (let intento = 1; ; intento++) {
    const placa = placaSintetica();
    await dialogo.getByLabel("Placa", { exact: true }).fill(placa);
    await dialogo.getByRole("button", { name: "Guardar", exact: true }).click();
    const creado = page.getByText("Vehículo creado.");
    const duplicada = dialogo.getByLabel("Placa", { exact: true }).and(page.locator('[aria-invalid="true"]'));
    await expect(creado.or(duplicada)).toBeVisible();
    if (await creado.isVisible()) {
      const id = await vehiculoPorPlaca(page, placa);
      expect(id, "el vehículo creado aparece en la lista").toBeTruthy();
      c.vehiculos.push(id!);
      return { id: id!, placa };
    }
    if (intento >= INTENTOS_PLACA) throw new Error("placa duplicada tres veces seguidas");
  }
}

/** Lector de código de barras en modo teclado: escribe el código y envía Enter en el campo de la consola. */
export async function leerConLector(page: Page, codigo: string) {
  await page.getByLabel("Código del bulto o guía").focus();
  await page.keyboard.type(codigo);
  await page.keyboard.press("Enter");
}

/** Id del vehículo con esa placa (lo creó la consola en la corrida). */
export async function vehiculoPorPlaca(page: Page, placa: string): Promise<string | undefined> {
  const lista = await apiConSesion<{ id: string; placa: string }[]>(page, "GET", "/api/v1/vehiculos");
  return lista.find((v) => v.placa === placa)?.id;
}

/**
 * Deja la corrida sin efectos sobre las siguientes: desasigna lo que siga ASIGNADO de su envío y desactiva sus
 * vehículos. Lo que el repartidor ya recibió queda en su poder (no se deshace: no hay borrado de eventos).
 */
export async function limpiarRutas(page: Page, d: Pick<Rutas, "c" | "envioId">): Promise<void> {
  const envio = await apiConSesion<EnvioBultos>(page, "GET", `/api/v1/envios/${d.envioId}`);
  for (const b of envio.bultos) {
    if (b.estado !== "ASIGNADO" || !b.hoja_ruta) continue;
    await escribir(page, "POST", `/api/v1/hojas-ruta/${b.hoja_ruta.id}/desasignaciones`, {
      bulto_id: b.id,
      hora_dispositivo: new Date().toISOString(),
    });
  }
  for (const id of d.c.vehiculos) {
    await escribir(page, "PATCH", `/api/v1/vehiculos/${id}`, { activo: false });
  }
}

/** Contexto de API con la sesión del administrador de e2e, para specs sin el storageState del setup (driver). */
export async function sesionAdmin(request: APIRequestContext) {
  const email = process.env.E2E_USER_ADMIN;
  const password = process.env.E2E_PASS_ADMIN;
  if (!email || !password) throw new Error("faltan E2E_USER_ADMIN o E2E_PASS_ADMIN");
  return sesionPorApi(request, { email, password });
}
