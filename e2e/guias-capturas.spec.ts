import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { devices, type Browser, type Locator, type Page } from "@playwright/test";
import { expect } from "./bypass";
import { entrega, novedadAusente, rutaIniciada, custodia, subirComoRepartidor, telefonoDelRepartidor } from "./cierre-ruta-datos";
import { apiConSesion, haySesion, testConSesion as test } from "./consola";
import { importar, type Fila } from "./cruce-datos";
import { fotoSintetica, registrarSalida } from "./driver-entrega-datos";
import { contextoConSesion, escribirCodigo, esperarEstado, sesionDe, type DestinoDriver } from "./driver-sesion";
import { escribir, hoyBogota } from "./recepcion-datos";
import { asignarPorApi, crearHojaPorApi, elegir, fechaBogota, leerConLector, subirRelacion, type CorridaRutas, type Credenciales } from "./rutas-datos";
import { sesionPorApi } from "./sesion";

// Capturas de las guías en PDF (D-11; plan 04.4-22). Cada recorte queda en docs/guias/<rol>/capturas como PNG a 2x y un
// JSON con su tamaño en px de CSS, el texto más pequeño, el texto visible y la caja de cada control: con eso
// scripts/guias-pdf.cjs pone los números y comprueba la guía.
//
// SOLO contra la base local con datos ficticios (T-4.4-47, T-4.4-48): si la web o la API no son de esta máquina se salta
// sin guardar nada. La siembra es `sembrar-practica.sh local`; lo que ella no trae (hoja en curso, novedad, conflicto,
// conteo y un cruce con diferencias) se prepara aquí por la API y la segunda corrida del día lo reutiliza. Nada del
// diálogo que se fotografía se guarda.

const WEB = process.env.BASE_URL_WEB ?? "http://localhost:5173";
const API = process.env.BASE_URL_API ?? "";
const DRIVER = process.env.BASE_URL_DRIVER ?? "http://localhost:5174";
const LOCAL = /^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?(\/|$)/;
const RAIZ = path.resolve(__dirname, "..");

const NOMBRES = ["Repartidor Uno", "Repartidor Dos", "Repartidor Tres", "Repartidor Cuatro"];
const CUENTA_PRACTICA = "IMILE Práctica";
const CUENTA_TIENDA = "Tienda de Práctica";
const CUENTA_CRUCE = "IMILE Práctica Cruce";
const PLACA = "ZZP001";
const RECAUDO = 25_000;

test.use({ screenshot: "off", trace: "off", video: "off" });

type Lado = "izquierda" | "derecha" | "arriba" | "abajo";
type Control = { el: Locator; lado: Lado };

/**
 * Recorta la zona que cubren `zona` y guarda el PNG con su JSON. Las cajas de `controles` van relativas al recorte, en el
 * orden en que la guía los numera.
 */
async function capturar(page: Page, rol: string, nombre: string, zona: Locator[], controles: Control[], margen = 16) {
  await page.evaluate(() => {
    window.scrollTo(0, 0);
    (document.activeElement as HTMLElement | null)?.blur();
  });
  await page.mouse.move(0, 0);
  const caja = async (l: Locator) => {
    await expect(l).toBeVisible();
    return (await l.boundingBox())!;
  };
  const cajas = [];
  for (const z of zona) cajas.push(await caja(z));
  const x = Math.max(0, Math.floor(Math.min(...cajas.map((c) => c.x)) - margen));
  const y = Math.max(0, Math.floor(Math.min(...cajas.map((c) => c.y)) - margen));
  const recorte = {
    x,
    y,
    // Lo que una tabla ancha deja fuera de la pantalla no sale: se recorta en el borde.
    width: Math.min(Math.ceil(Math.max(...cajas.map((c) => c.x + c.width)) + margen), page.viewportSize()!.width) - x,
    height: Math.ceil(Math.max(...cajas.map((c) => c.y + c.height)) + margen) - y,
  };
  const marcas = [];
  for (const { el, lado } of controles) {
    const c = await caja(el);
    expect(c.x >= x && c.x + c.width <= x + recorte.width, `${nombre}: un control queda fuera del recorte`).toBe(true);
    marcas.push({
      x: Math.round(c.x - x),
      y: Math.round(c.y - y),
      ancho: Math.round(c.width),
      alto: Math.round(c.height),
      lado,
    });
  }
  // El texto que queda dentro del recorte: el más pequeño (para los 10px impresos) y todo junto (para el comprobador).
  const { textoMinimo, texto } = await page.evaluate((r) => {
    // Con un diálogo abierto, lo de atrás no cuenta.
    const raiz = document.querySelector('[role="dialog"], [role="alertdialog"]') ?? document.body;
    const nodos = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT);
    const trozos: string[] = [];
    let minimo = Infinity;
    const anotar = (t: string, el: Element, c: DOMRect) => {
      const dentro = c.right > r.x && c.left < r.x + r.width && c.bottom > r.y && c.top < r.y + r.height;
      // Lo de un solo píxel es texto para el lector de pantalla.
      if (!t.trim() || !dentro || c.width <= 1 || c.height <= 1) return;
      const estilo = getComputedStyle(el);
      if (estilo.visibility === "hidden" || estilo.opacity === "0") return;
      trozos.push(t.trim());
      minimo = Math.min(minimo, parseFloat(estilo.fontSize));
    };
    for (let n = nodos.nextNode(); n; n = nodos.nextNode()) {
      const rango = document.createRange();
      rango.selectNodeContents(n);
      anotar(n.textContent ?? "", n.parentElement!, rango.getBoundingClientRect());
    }
    for (const campo of raiz.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea")) {
      anotar(campo.value || campo.placeholder, campo, campo.getBoundingClientRect());
    }
    return { textoMinimo: minimo, texto: trozos.join(" ") };
  }, recorte);

  const carpeta = path.join(RAIZ, "docs/guias", rol, "capturas");
  fs.mkdirSync(carpeta, { recursive: true });
  await page.screenshot({ path: path.join(carpeta, `${nombre}.png`), clip: recorte, animations: "disabled", caret: "hide" });
  const datos = { ancho: recorte.width, alto: recorte.height, textoMinimo, texto, controles: marcas };
  fs.writeFileSync(path.join(carpeta, `${nombre}.json`), `${JSON.stringify(datos, null, 1)}\n`);
}

/** Deja en la tabla solo las primeras `cuantas` filas que contengan `texto`: lo de otras corridas no sale en la captura. */
async function soloFilas(tabla: Locator, texto: string, cuantas = 1) {
  await expect(tabla.getByRole("row").filter({ hasText: texto }).first()).toBeVisible();
  await tabla.evaluate(
    (t, [buscado, n]) => {
      let vistas = 0;
      for (const fila of t.querySelectorAll<HTMLElement>("tbody tr")) {
        if (!fila.innerText.includes(buscado as string) || vistas >= (n as number)) fila.style.display = "none";
        else vistas += 1;
      }
    },
    [texto, cuantas] as const,
  );
}

/**
 * Desplaza a la derecha la tabla que no cabe, como haría quien la usa; la primera columna queda fija. Las celdas que
 * quedan a medias bajo esa columna se ocultan: un resto de palabra parecería texto cortado.
 */
const alFinal = (tabla: Locator) =>
  tabla.evaluate((t) => {
    for (let e = t.parentElement; e; e = e.parentElement) if (e.scrollWidth > e.clientWidth) e.scrollLeft = e.scrollWidth;
    for (const fila of t.querySelectorAll("tr")) {
      const [fija, ...resto] = [...fila.querySelectorAll<HTMLElement>("th, td")];
      const borde = fija!.getBoundingClientRect().right;
      for (const celda of resto) if (celda.getBoundingClientRect().left < borde - 1) celda.style.visibility = "hidden";
    }
  });

const principal = (page: Page) => page.getByRole("main");
const titulo = (page: Page, nombre: string | RegExp) => principal(page).getByRole("heading", { level: 1, name: nombre });
/** El rótulo del campo de lectura: entra en la zona para que no quede cortado. */
const rotuloCodigo = (page: Page) => page.getByText("Código del bulto o guía", { exact: true });
const boton = (donde: Page | Locator, nombre: string | RegExp) => donde.getByRole("button", { name: nombre, exact: true });

async function ir(page: Page, ruta: string, h1: string | RegExp) {
  await page.goto(`/consola/${ruta}`);
  await expect(titulo(page, h1)).toBeVisible({ timeout: 20_000 });
}

type Cuenta = { id: string; nombre: string };
type Ficha = { id: string; nombre: string };
type Hoja = { id: string; estado: string; repartidor_id: string };
type BultoCierre = { guia: string; codigo_mostrado: string };
type Cierre = { sin_resolver: BultoCierre[]; retornados: BultoCierre[]; recaudo: unknown[] };

const credenciales = (i: number) => ({ email: `practica.repartidor${i + 1}@example.test`, password: CLAVE });
/** Una clave por corrida: la siembra la vuelve a fijar en los usuarios de práctica. No se guarda ni se imprime. */
const CLAVE = `Practica-${randomUUID()}`;

/** `sembrar-practica.sh local --usuarios`: cuenta, repartidores, vehículo, archivos de IMILE y usuarios de práctica. */
function sembrar(carpeta: string) {
  let secreta = process.env.SUPABASE_SECRET_KEY;
  if (!secreta) {
    const estado = execFileSync("supabase", ["status", "-o", "env"], { cwd: RAIZ, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] });
    secreta = estado.match(/^SECRET_KEY="?([^"\n]*)"?$/m)?.[1];
  }
  expect(Boolean(secreta), "no hay clave secreta del Supabase local").toBe(true);
  const usuarios: Record<string, string> = {
    PRACTICA_USER_COORDINADOR: "practica.coordinador@example.test",
    PRACTICA_PASS_COORDINADOR: CLAVE,
    PRACTICA_USER_BODEGA: "practica.bodega@example.test",
    PRACTICA_PASS_BODEGA: CLAVE,
  };
  NOMBRES.forEach((_, i) => {
    usuarios[`PRACTICA_USER_REPARTIDOR_${i + 1}`] = credenciales(i).email;
    usuarios[`PRACTICA_PASS_REPARTIDOR_${i + 1}`] = CLAVE;
  });
  execFileSync("bash", ["scripts/sembrar-practica.sh", "local", carpeta, "--usuarios"], {
    cwd: RAIZ,
    stdio: "pipe",
    timeout: 600_000,
    env: {
      ...process.env,
      ...usuarios,
      API_URL: API,
      SUPABASE_URL: process.env.E2E_SUPABASE_URL,
      SUPABASE_PUBLISHABLE_KEY: process.env.E2E_SUPABASE_PUBLISHABLE_KEY,
      SUPABASE_SECRET_KEY: secreta,
    },
  });
}

const cuentas = (page: Page) => apiConSesion<Cuenta[]>(page, "GET", "/api/v1/cuentas");

async function cuentaPorNombre(page: Page, nombre: string): Promise<string> {
  const c = (await cuentas(page)).find((x) => x.nombre === nombre);
  expect(c, `falta la cuenta ${nombre}`).toBeTruthy();
  return c!.id;
}

/** La cuenta con ese nombre o una nueva con contrato desde hoy. */
async function asegurarCuenta(page: Page, nombre: string, tipo: "DIRECTO" | "ALIADO", reglas?: object): Promise<string> {
  const c = (await cuentas(page)).find((x) => x.nombre === nombre);
  if (c) return c.id;
  const creada = await escribir<Cuenta>(page, "POST", "/api/v1/cuentas", {
    tipo,
    nombre,
    contrato_inicial: {
      vigente_desde: hoyBogota(),
      reglas,
      modalidad_legal: "SUBCONTRATISTA",
      operador_responsable: { razon_social: "Operador de prueba", nit: "900000000-1" },
    },
  });
  return creada.id;
}

/** `n` envíos de la tienda recibidos y clasificados en bodega, listos para una hoja. El primero es contra entrega. */
async function enviosEnBodega(page: Page, cuentaId: string, n: number, clasificar = true) {
  const marca = Date.now().toString(36).toUpperCase().slice(-5);
  const codigos = Array.from({ length: n }, (_, i) => `TIENDA-${marca}-${i + 1}`);
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...codigos.map(
      (c, i) => `${c};1;${c};Destinatario de prueba ${i + 1};3000000000;Calle de prueba ${i + 1};Apartadó;50000;${i === 0 ? RECAUDO : 0};`,
    ),
  ];
  const corrida = { prefijo: `relacion-${marca}` } as CorridaRutas;
  const relacion = await subirRelacion(page, corrida, cuentaId, Buffer.from(`\uFEFF${filas.join("\r\n")}\r\n`, "utf8"));
  await expect
    .poll(async () => (await apiConSesion<{ estado: string }>(page, "GET", `/api/v1/relaciones/${relacion}`)).estado, {
      timeout: 90_000,
      intervals: [500, 1_000, 2_000],
    })
    .toBe("ABIERTA");
  const envios = [];
  for (const codigo of codigos) {
    await escribir(page, "POST", `/api/v1/relaciones/${relacion}/lecturas`, { codigo, hora_dispositivo: new Date().toISOString() });
    const resuelto = await apiConSesion<{ candidatos: { envio_id: string }[] }>(page, "GET", `/api/v1/envios/resolver?ref=${codigo}`);
    const envioId = resuelto.candidatos[0]!.envio_id;
    const envio = await apiConSesion<{ bultos: { id: string }[] }>(page, "GET", `/api/v1/envios/${envioId}`);
    const bultoId = envio.bultos[0]!.id;
    if (clasificar) {
      const zona = await apiConSesion<{ zona_propuesta: { id: string } }>(page, "GET", `/api/v1/bodega/envios/${envioId}/zona`);
      await escribir(page, "POST", "/api/v1/bodega/clasificaciones", {
        bulto_id: bultoId,
        zona_id: zona.zona_propuesta.id,
        hora_dispositivo: new Date().toISOString(),
      });
    }
    envios.push({ envioId, bultoId, codigo });
  }
  return envios;
}

type Dia = { hojaEnCurso: string; hojaPorSalir: string };

/**
 * Deja en el día una hoja en curso (una entrega con cobro, una novedad ya devuelta a bodega, un bulto sin resolver y una
 * entrega que llegó tarde y quedó como conflicto) y otra hoja todavía sin salida. Si ya existen, se reutilizan.
 */
async function prepararRutas(page: Page, tienda: string): Promise<Dia> {
  const fichas = await apiConSesion<Ficha[]>(page, "GET", "/api/v1/repartidores");
  const ficha = NOMBRES.map((n) => fichas.find((f) => f.nombre === n)!.id);
  const vehiculos = await apiConSesion<{ id: string; placa: string }[]>(page, "GET", "/api/v1/vehiculos");
  const vehiculo = vehiculos.find((v) => v.placa === PLACA)!.id;
  const hojas = await apiConSesion<Hoja[]>(page, "GET", `/api/v1/hojas-ruta?fecha=${hoyBogota()}`);
  const libres = ficha.map((id, i) => ({ id, i })).filter((f) => !hojas.some((h) => h.repartidor_id === f.id));
  const cierreDe = (id: string) => apiConSesion<Cierre>(page, "GET", `/api/v1/hojas-ruta/${id}/cierre`);

  let hojaEnCurso: string | undefined;
  let hojaPorSalir: string | undefined;
  for (const h of hojas.filter((x) => ficha.includes(x.repartidor_id))) {
    if (h.estado === "ABIERTA") hojaPorSalir = h.id;
    if (h.estado === "EN_CURSO") {
      const c = await cierreDe(h.id);
      if (c.sin_resolver.length > 0 && c.recaudo.length > 0) hojaEnCurso = h.id;
    }
  }

  if (!hojaEnCurso) {
    const r = libres.shift();
    expect(r, "los cuatro repartidores de práctica ya tienen hoja hoy: repite mañana o reinicia la base local").toBeTruthy();
    const envios = await enviosEnBodega(page, tienda, 4);
    hojaEnCurso = await crearHojaPorApi(page, { repartidorId: r!.id, fecha: fechaBogota(0), vehiculoId: vehiculo });
    for (const e of envios) await asignarPorApi(page, hojaEnCurso, e.bultoId);
    const telefono = await telefonoDelRepartidor(page.request, credenciales(r!.i));
    await subirComoRepartidor(telefono, envios.map((e) => custodia(e.bultoId)));
    await registrarSalida(page, hojaEnCurso);
    const [entregado, conNovedad, sinResolver, tardio] = envios as [(typeof envios)[0], (typeof envios)[0], (typeof envios)[0], (typeof envios)[0]];
    // Bodega lo da por faltante antes de que suba la entrega del teléfono: esa entrega queda como conflicto.
    await escribir(page, "POST", `/api/v1/hojas-ruta/${hojaEnCurso}/faltantes`, {
      bulto_id: tardio.bultoId,
      observacion: "Práctica: no apareció al revisar el vehículo.",
    });
    const subida = await subirComoRepartidor(telefono, [
      ...[entregado, conNovedad, sinResolver].map((e) => rutaIniciada(e.bultoId)),
      entrega(entregado.envioId, entregado.bultoId, RECAUDO),
      novedadAusente(conNovedad.envioId, conNovedad.bultoId),
      entrega(tardio.envioId, tardio.bultoId),
    ]);
    expect(subida.map((x) => x.resultado)).toEqual(["aceptado", "aceptado", "aceptado", "aceptado", "aceptado", "rechazado"]);
    await escribir(page, "POST", `/api/v1/hojas-ruta/${hojaEnCurso}/retornos`, {
      codigo: conNovedad.codigo,
      hora_dispositivo: new Date().toISOString(),
    });
  }

  if (!hojaPorSalir) {
    const r = libres.shift();
    expect(r, "no queda un repartidor de práctica sin hoja hoy").toBeTruthy();
    const envios = await enviosEnBodega(page, tienda, 2);
    hojaPorSalir = await crearHojaPorApi(page, { repartidorId: r!.id, fecha: fechaBogota(0), vehiculoId: vehiculo });
    for (const e of envios) await asignarPorApi(page, hojaPorSalir, e.bultoId);
  }
  return { hojaEnCurso, hojaPorSalir };
}

type DiaCruce = { dia: string; diferencias: number | null };

/** Una cuenta IMILE aparte cuyo día de ayer tiene dos filas con la hora ilegible: dos diferencias sin causa. */
async function prepararCruce(page: Page, ayer: string): Promise<string> {
  const id = await asegurarCuenta(page, CUENTA_CRUCE, "ALIADO");
  const dias = async () => (await apiConSesion<{ items: DiaCruce[] }>(page, "GET", `/api/v1/cruce/dias?cuenta_id=${id}`)).items;
  if (!(await dias()).some((d) => d.dia === ayer && d.diferencias)) {
    const cuenta = { id, nombre: CUENTA_CRUCE, marca: `practica-${ayer}` };
    const guia = (n: number) => `PRACC${ayer.replaceAll("-", "").slice(2)}${String(n).padStart(3, "0")}`;
    const llegadas: Fila[] = [1, 2, 3, 4, 5, 6].map((n) => [guia(n), n > 4 ? null : `${ayer} 05:0${n}:00`]);
    await importar(page, cuenta, "llegada", llegadas);
    await importar(page, cuenta, "entregas", [1, 2, 3].map((n) => [guia(n), `${ayer} 09:0${n}:00`]));
    await expect
      .poll(
        async () => {
          const d = (await dias()).find((x) => x.dia === ayer);
          if (!d?.diferencias) return "sin medir";
          const { midiendo } = await apiConSesion<{ midiendo: boolean }>(page, "GET", `/api/v1/cruce/dias/${ayer}?cuenta_id=${id}`);
          return midiendo ? "midiendo" : "medido";
        },
        { timeout: 180_000, intervals: [1_000, 2_000, 3_000] },
      )
      .toBe("medido");
  }
  return id;
}

/** El conteo abierto de la cuenta de práctica, con unas lecturas de sus rótulos. */
async function prepararConteo(page: Page, practica: string, rotulos: string[]): Promise<string> {
  const abiertos = await apiConSesion<{ items: { id: string; filtro_cuenta_id: string | null }[] }>(
    page,
    "GET",
    "/api/v1/inventario/conteos?estado=ABIERTO&limite=500",
  );
  const existente = abiertos.items.find((c) => c.filtro_cuenta_id === practica);
  if (existente) await ir(page, `bodega/conteos/${existente.id}?cuenta=${practica}`, /Conteo/);
  else {
    await ir(page, `bodega/conteos?cuenta=${practica}`, "Inventario");
    await boton(page, "Abrir conteo").click();
    const dialogo = page.getByRole("dialog", { name: "Abrir conteo" });
    await dialogo.getByLabel("Una cuenta").check();
    await elegir(page, dialogo, "Cuenta", CUENTA_PRACTICA);
    await boton(dialogo, "Abrir conteo").click();
    await expect(page).toHaveURL(/bodega\/conteos\/[0-9a-f-]{36}/);
  }
  for (const codigo of rotulos) {
    await leerConLector(page, codigo);
    await expect(page.getByRole("list", { name: "Últimas lecturas" }).getByText(codigo).first()).toBeVisible();
  }
  return new URL(page.url()).pathname.split("/").pop()!;
}

/** Carpeta con lo que deja la siembra (archivos de IMILE y rótulos), fuera del repo. */
const tmp = () => path.join(os.tmpdir(), "lucg-guias");

/** La cuenta directa de práctica: un solo intento, cobro contra entrega y sin fotos ni firma obligatorias. */
const asegurarTienda = (page: Page) =>
  asegurarCuenta(page, CUENTA_TIENDA, "DIRECTO", {
    intentos_max: 1,
    recaudo_permitido: true,
    evidencias_requeridas: [],
    receptores_permitidos: ["DESTINATARIO"],
  });

const soloLocal = () => {
  test.skip(![WEB, API, DRIVER].every((u) => LOCAL.test(u)), "las capturas solo se toman contra la base local (nunca dev)");
  test.skip(!haySesion(), "sin sesión de e2e (el setup se omitió por falta de variables)");
};

test.describe("coordinacion", () => {
  test.describe.configure({ mode: "serial" });

  const ROL = "coordinacion";
  const ayer = fechaBogota(-1);
  let practica: string;
  let tienda: string;
  let cruce: string;
  let rutas: Dia;
  let conteo: string;

  test.beforeEach(async ({ page }) => {
    soloLocal();
    // Alta: los recortes y los diálogos caben sin desplazar.
    await page.setViewportSize({ width: 1024, height: 1600 });
  });

  test("datos de práctica", async ({ page }) => {
    test.setTimeout(900_000);
    fs.rmSync(tmp(), { recursive: true, force: true });
    sembrar(tmp());
    await page.goto("/consola");
    practica = await cuentaPorNombre(page, CUENTA_PRACTICA);
    tienda = await asegurarTienda(page);
    rutas = await prepararRutas(page, tienda);
    cruce = await prepararCruce(page, ayer);
    const rotulos = fs.readFileSync(path.join(tmp(), "rotulos.txt"), "utf8").split("\n").slice(0, 3);
    conteo = await prepararConteo(page, practica, rotulos.map((l) => l.split(";")[0]!));
  });

  test("carga e importaciones", async ({ page }) => {
    const hoy = hoyBogota();
    const archivo = path.join(tmp(), `llegada-${hoy}.xlsx`);
    execFileSync(
      "uv",
      ["run", "--frozen", "python", "../../scripts/practica/libros_imile.py", "--tipo", "llegada", "--dia", hoy, "--guias", "3", "--prefijo", "PRACX", "--salida", archivo],
      { cwd: path.join(RAIZ, "apps/api"), stdio: "pipe" },
    );
    await ir(page, `imile/carga?cuenta=${practica}`, "Carga de archivos IMILE");
    await page.locator('input[type="file"]').setInputFiles(archivo);
    const nombre = page.getByTestId("archivo-nombre");
    await expect(nombre).toBeVisible();
    await capturar(page, ROL, "carga", [titulo(page, "Carga de archivos IMILE"), boton(page, "Cargar"), page.getByText(/^Arrastra aquí/).locator("..")], [
      { el: boton(page, "Seleccionar archivo"), lado: "izquierda" },
      { el: boton(page, "Cargar"), lado: "izquierda" },
    ]);

    await ir(page, `imile/importaciones?cuenta=${practica}`, "Importaciones IMILE");
    const tabla = principal(page).getByRole("table");
    await soloFilas(tabla, "llegada", 1);
    await capturar(page, ROL, "importaciones", [tabla], [
      { el: tabla.getByText("Completada", { exact: true }).filter({ visible: true }), lado: "abajo" },
    ], 0);
  });

  test("operación y pendientes", async ({ page }) => {
    await ir(page, `operacion?cuenta=${practica}&cuenta_id=${tienda}`, "Operación");
    const agotados = principal(page).getByText("Intentos agotados", { exact: true });
    const tarjeta = principal(page).getByRole("link").filter({ hasText: "Intentos agotados" });
    await capturar(page, ROL, "operacion", [tarjeta], [{ el: agotados, lado: "derecha" }], 8);

    await ir(page, `operacion/pendientes?cuenta=${practica}&cuenta_id=${practica}&plazo=todos`, "Pendientes");
    const tabla = principal(page).getByRole("table");
    await soloFilas(tabla, "PRAC", 1);
    const plazo = principal(page).getByRole("combobox", { name: "Plazo" });
    await capturar(page, ROL, "pendientes", [
      principal(page).getByRole("combobox", { name: "Cuenta" }).locator(".."),
      boton(page, "Limpiar filtros"),
    ], [{ el: plazo, lado: "derecha" }]);
  });

  test("rutas: hoja nueva y salida", async ({ page }) => {
    await ir(page, `rutas/hojas?cuenta=${practica}`, "Hojas de ruta");
    await boton(page, "Nueva hoja").click();
    const dialogo = page.getByRole("dialog", { name: "Nueva hoja de ruta" });
    await elegir(page, dialogo, "Repartidor", "Repartidor Cuatro");
    await elegir(page, dialogo, "Vehículo", new RegExp(`^${PLACA}`));
    await capturar(page, ROL, "nueva-hoja", [dialogo], [{ el: boton(dialogo, "Crear hoja"), lado: "izquierda" }], 0);

    await ir(page, `rutas/hojas/${rutas.hojaPorSalir}?cuenta=${practica}`, /Hoja/);
    const salida = boton(page, "Registrar salida");
    await capturar(page, ROL, "salida", [salida, boton(page, "Cambiar vehículo")], [{ el: salida, lado: "abajo" }], 14);
  });

  test("novedades y conflictos", async ({ page }) => {
    await ir(page, `rutas/novedades?cuenta=${practica}`, "Novedades");
    let tabla = principal(page).getByRole("table", { name: "Novedades" });
    await soloFilas(tabla, CUENTA_TIENDA);
    const extra = tabla.getByRole("button", { name: /^Autorizar intento extra/ });
    await alFinal(tabla);
    const devolver = tabla.getByRole("button", { name: /^Devolver/ });
    await capturar(page, ROL, "novedades", [tabla.getByText("Devuelto a bodega"), extra, devolver], [
      { el: extra, lado: "arriba" },
    ], 24);

    await ir(page, `rutas/conflictos?cuenta=${practica}`, "Conflictos");
    tabla = principal(page).getByRole("table", { name: "Conflictos" });
    await soloFilas(tabla, "Repartidor ");
    const descartar = tabla.getByRole("button", { name: /^Descartar/ });
    await alFinal(tabla);
    await capturar(page, ROL, "conflictos", [tabla], [{ el: descartar, lado: "abajo" }]);
  });

  test("cierre de ruta: faltante y recaudo", async ({ page }) => {
    await ir(page, `rutas/hojas/${rutas.hojaEnCurso}?cuenta=${practica}`, /Hoja/);
    const cierre = page.getByRole("region", { name: "Cierre de ruta", exact: true });
    const sinResolver = cierre.getByRole("table", { name: "Bultos sin resolver" });
    await soloFilas(sinResolver, "TIENDA-");
    const marcar = sinResolver.getByRole("button", { name: /^Marcar faltante/ });
    await marcar.click();
    const dialogo = page.getByRole("dialog", { name: "Marcar faltante" });
    await dialogo.getByLabel("Observación").fill("Se buscó en el vehículo y en bodega.");
    await capturar(page, ROL, "faltante", [dialogo], [{ el: boton(dialogo, "Confirmar faltante"), lado: "izquierda" }], 0);
    await page.keyboard.press("Escape");
    await expect(dialogo).toHaveCount(0);

    const recaudo = cierre.getByRole("heading", { name: "Recaudo a legalizar" }).locator("..");
    const legalizar = boton(cierre, "Legalizar");
    await capturar(page, ROL, "legalizar", [recaudo], [{ el: legalizar, lado: "derecha" }]);
  });

  test("inventario: cerrar el conteo", async ({ page }) => {
    await ir(page, `bodega/conteos/${conteo}?cuenta=${practica}`, /Conteo/);
    const cerrar = boton(page, "Cerrar conteo");
    await capturar(page, ROL, "conteo", [cerrar, boton(page, "Anular")], [{ el: cerrar, lado: "abajo" }], 14);
  });

  test("cruce diario: día y causa", async ({ page }) => {
    await ir(page, `imile/cruce?cuenta=${cruce}`, "Cruce diario");
    const tabla = principal(page).getByRole("table", { name: "Días del cruce" });
    await soloFilas(tabla, " ");
    const inicio = boton(page, "Registrar inicio");
    const avance = principal(page).getByRole("heading", { name: "Diez días seguidos" });
    await capturar(page, ROL, "inicio", [avance, inicio], [{ el: inicio, lado: "derecha" }], 8);
    const resultado = tabla.locator("tbody tr:visible td").nth(1);
    await capturar(page, ROL, "cruce", [tabla], [{ el: resultado, lado: "abajo" }], 8);

    await ir(page, `imile/cruce/${ayer}?cuenta=${cruce}`, /^Cruce del /);
    const diferencias = principal(page).getByRole("table", { name: "Diferencias del cruce" });
    const varias = boton(page, /^Anotar causa a las \d+$/);
    const una = diferencias.getByRole("button", { name: /^Anotar causa a la guía/ }).first();
    await alFinal(diferencias);
    await capturar(page, ROL, "diferencias", [varias, diferencias.locator("..")], [
      { el: varias, lado: "derecha" },
      { el: una, lado: "izquierda" },
    ], 8);

    await una.click();
    const dialogo = page.getByRole("dialog", { name: "Anotar causa" });
    await dialogo.getByRole("combobox", { name: "Causa", exact: true }).click();
    await page.getByRole("option", { name: "Error en el archivo de IMILE", exact: true }).click();
    await dialogo.getByLabel("Qué pasó").fill("El archivo de llegada trae la hora mal escrita.");
    // Desde «Causa» hacia abajo: el título y la guía ya los dice el paso.
    const guardar = boton(dialogo, "Guardar causa");
    const desde = [dialogo.getByText("Causa", { exact: true }), boton(dialogo, "Volver"), guardar];
    await capturar(page, ROL, "causa", [...desde, dialogo.getByLabel("Qué pasó")], [{ el: guardar, lado: "izquierda" }], 12);
  });
});

/** Una página con la sesión de un usuario de práctica; la sesión va por API, nunca por el formulario. */
async function paginaDe(browser: Browser, cred: Credenciales, destino: DestinoDriver): Promise<Page> {
  const contexto = await contextoConSesion(browser, await sesionDe((r) => sesionPorApi(r, cred)), destino);
  return contexto.newPage();
}

// Todo lo que se fotografía de la guía de bodega lo ve un usuario con el rol bodega; el administrador solo prepara.
test.describe("bodega", () => {
  test.describe.configure({ mode: "serial" });

  const ROL = "bodega";
  let practica: string;
  let tienda: string;
  let rutas: Dia;
  let bodega: Page;

  test.beforeEach(() => soloLocal());

  test.afterAll(async () => {
    await bodega?.context().close();
  });

  test("datos de práctica", async ({ page, browser }) => {
    test.setTimeout(900_000);
    fs.rmSync(tmp(), { recursive: true, force: true });
    sembrar(tmp());
    await page.goto("/consola");
    practica = await cuentaPorNombre(page, CUENTA_PRACTICA);
    tienda = await asegurarTienda(page);
    rutas = await prepararRutas(page, tienda);
    bodega = await paginaDe(
      browser,
      { email: "practica.bodega@example.test", password: CLAVE },
      {
        baseURL: WEB,
        dispositivo: { viewport: { width: 1024, height: 1600 }, deviceScaleFactor: 2, locale: "es-CO", timezoneId: "America/Bogota" },
      },
    );
  });

  test("clasificar y retener", async ({ page }) => {
    await page.goto("/consola");
    const [envio] = await enviosEnBodega(page, tienda, 1, false);
    await ir(bodega, `bodega/clasificar?cuenta=${practica}`, "Clasificar");
    await leerConLector(bodega, envio!.codigo);
    const confirmar = boton(bodega, "Confirmar zona");
    await expect(confirmar).toBeEnabled();
    const campo = bodega.getByLabel("Código del bulto o guía");
    const tarjeta = confirmar.locator("..").locator("..");
    await capturar(bodega, ROL, "clasificar", [rotuloCodigo(bodega), tarjeta], [
      { el: campo, lado: "arriba" },
      { el: confirmar, lado: "abajo" },
    ]);

    await boton(tarjeta, "Retener").click();
    const dialogo = bodega.getByRole("dialog", { name: "Retener envío" });
    await elegir(bodega, dialogo, "Motivo", "Bulto dañado en revisión");
    await dialogo.getByLabel("Observación").fill("La caja llegó abierta por un lado.");
    const retener = boton(dialogo, "Retener");
    await capturar(bodega, ROL, "retener", [dialogo.getByText("Motivo", { exact: true }), boton(dialogo, "Cancelar"), retener], [{ el: retener, lado: "izquierda" }], 12);
    await retener.click();
    await boton(bodega.getByRole("dialog", { name: "Retenido" }), "Listo").click();

    await ir(bodega, `bodega/retenidos?cuenta=${practica}`, "Retenidos");
    const tabla = principal(bodega).getByRole("table");
    await soloFilas(tabla, CUENTA_TIENDA);
    // El nombre del usuario de práctica de esta base no dice nada a quien lee.
    const columna = (await tabla.getByRole("columnheader").allInnerTexts()).indexOf("Quién");
    await tabla.evaluate((t, i) => {
      for (const fila of t.querySelectorAll("tbody tr")) fila.querySelectorAll("td")[i]!.textContent = "Bodega";
    }, columna);
    await capturar(bodega, ROL, "retenidos", [tabla], [], 8);
  });

  test("hoja de ruta", async ({ page }) => {
    await page.goto("/consola");
    const [envio] = await enviosEnBodega(page, tienda, 1);
    await ir(bodega, `rutas/hojas/${rutas.hojaPorSalir}?cuenta=${practica}`, /Hoja/);
    await leerConLector(bodega, envio!.codigo);
    const asignado = principal(bodega).getByText("Bulto asignado a esta hoja.");
    await expect(asignado).toBeVisible();
    const campo = bodega.getByLabel("Código del bulto o guía");
    await capturar(bodega, ROL, "asignar", [rotuloCodigo(bodega), boton(bodega, "Usar cámara"), asignado], [{ el: campo, lado: "arriba" }], 14);
    const salida = boton(bodega, "Registrar salida");
    await capturar(bodega, ROL, "salida", [salida], [{ el: salida, lado: "izquierda" }], 8);
  });

  // Solo se mira: escanear el retorno dejaría la hoja sin bultos por resolver y la siguiente corrida necesitaría otra.
  test("lo que vuelve", async () => {
    await ir(bodega, `rutas/hojas/${rutas.hojaEnCurso}?cuenta=${practica}`, /Hoja/);
    const cierre = bodega.getByRole("region", { name: "Cierre de ruta", exact: true });
    const campo = cierre.getByLabel("Bulto que vuelve");
    await capturar(bodega, ROL, "retorno", [cierre.getByRole("heading", { name: "Cierre de ruta" }), cierre.getByText(/^Escanea cada bulto que vuelve/)], [
      { el: campo, lado: "arriba" },
    ]);
    const regreso = boton(cierre, "Registrar regreso");
    await capturar(bodega, ROL, "regreso", [cierre.getByRole("heading", { name: "Regreso del vehículo" }), regreso], [
      { el: regreso, lado: "derecha" },
    ], 8);
  });

  test("conteo de inventario", async ({ page }) => {
    // Conteo nuevo en cada corrida, para que se vean una lectura y una repetida. Anular no es de bodega: lo hace el administrador.
    await page.goto("/consola");
    const abiertos = await apiConSesion<{ items: { id: string; filtro_cuenta_id: string | null }[] }>(
      page,
      "GET",
      "/api/v1/inventario/conteos?estado=ABIERTO&limite=500",
    );
    for (const c of abiertos.items.filter((x) => x.filtro_cuenta_id === practica)) {
      await escribir(page, "POST", `/api/v1/inventario/conteos/${c.id}/anulacion`, { motivo: "Se repiten las capturas de las guías." });
    }
    await ir(bodega, `bodega/conteos?cuenta=${practica}`, "Inventario");
    await boton(bodega, "Abrir conteo").click();
    const dialogo = bodega.getByRole("dialog", { name: "Abrir conteo" });
    await dialogo.getByLabel("Una cuenta").check();
    await elegir(bodega, dialogo, "Cuenta", CUENTA_PRACTICA);
    const abrir = boton(dialogo, "Abrir conteo");
    await capturar(bodega, ROL, "abrir-conteo", [dialogo.getByText("Qué se cuenta", { exact: true }), boton(dialogo, "Cancelar"), abrir], [
      { el: abrir, lado: "izquierda" },
    ], 12);
    await boton(dialogo, "Cancelar").click();

    const rotulos = fs.readFileSync(path.join(tmp(), "rotulos.txt"), "utf8").split("\n").slice(0, 2);
    const codigos = rotulos.map((l) => l.split(";")[0]!);
    await prepararConteo(bodega, practica, [...codigos, codigos[0]!]);
    const campo = bodega.getByLabel("Código del bulto o guía");
    const lecturas = bodega.getByRole("list", { name: "Últimas lecturas" });
    // Con dos basta para reconocer la lista.
    await lecturas.evaluate((l) => [...l.querySelectorAll<HTMLElement>("li")].slice(2).forEach((f) => (f.style.display = "none")));
    await capturar(bodega, ROL, "contar", [rotuloCodigo(bodega), lecturas], [{ el: campo, lado: "arriba" }]);
  });
});

/** Teléfono Pixel 7 alto: toda la pantalla se recorta sin desplazar. La barra de abajo queda al final. */
const TELEFONO: DestinoDriver = {
  baseURL: DRIVER,
  dispositivo: { ...devices["Pixel 7"], viewport: { width: 412, height: 1800 }, deviceScaleFactor: 2, locale: "es-CO", timezoneId: "America/Bogota" },
};
/** El punto de la prueba: Apartadó. */
const GPS = { latitude: 7.8839, longitude: -76.6273 };

type Envio = Awaited<ReturnType<typeof enviosEnBodega>>[number];

/** La tarjeta de la parada que lleva ese código, en «Mi hoja». */
const tarjetaDe = (page: Page, codigo: string) =>
  page.getByRole("listitem").filter({ has: page.getByRole("link") }).filter({ hasText: codigo });

/**
 * El teléfono del repartidor con su ruta recortada a los envíos de esta corrida: lo de otras no sale en las capturas. Es
 * como `entrar` de driver-sesion, con el filtro puesto antes de la primera descarga de la ruta.
 */
async function entrarSoloCon(browser: Browser, cred: Credenciales, envioIds: string[]) {
  const contexto = await contextoConSesion(browser, await sesionDe((r) => sesionPorApi(r, cred)), TELEFONO);
  await contexto.route("**/api/v1/hojas-ruta/mia/descarga", async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const r = await route.fetch();
    if (!r.ok()) return route.fulfill({ response: r });
    const ruta = (await r.json()) as { paradas: { envio_id: string }[] };
    await route.fulfill({ response: r, json: { ...ruta, paradas: ruta.paradas.filter((p) => envioIds.includes(p.envio_id)) } });
  });
  const page = await contexto.newPage();
  await page.goto("/ingreso");
  await page.goto("/");
  const hoja = page.getByRole("heading", { name: "Mi hoja de hoy" });
  const registrar = boton(page, "Registrar este teléfono");
  const despues = boton(page, "Ahora no");
  await expect(despues).toBeVisible({ timeout: 20_000 });
  await despues.click();
  await expect(hoja.or(registrar)).toBeVisible({ timeout: 20_000 });
  if (await registrar.isVisible()) await registrar.click();
  await expect(hoja).toBeVisible({ timeout: 20_000 });
  return { contexto, page };
}

// La guía del repartidor: un repartidor de práctica recibe tres bultos, entrega uno, reporta una novedad en otro y, sin
// señal, entrega el tercero cuando bodega ya lo dio por faltante, para que se vea «No se pudo subir».
test.describe("repartidor", () => {
  test.describe.configure({ mode: "serial" });

  const ROL = "repartidor";
  let hojaId: string;
  let envios: Envio[];
  let telefono: Awaited<ReturnType<typeof entrarSoloCon>> | undefined;
  let repartidor: number;

  test.beforeEach(() => soloLocal());

  test.afterAll(async () => {
    // Una descarga de la ruta puede estar en camino al cerrar.
    await telefono?.contexto.unrouteAll({ behavior: "ignoreErrors" });
    await telefono?.contexto.close();
  });

  test("datos de práctica", async ({ page }) => {
    test.setTimeout(900_000);
    fs.rmSync(tmp(), { recursive: true, force: true });
    sembrar(tmp());
    await page.goto("/consola");
    const tienda = await asegurarTienda(page);
    const fichas = await apiConSesion<Ficha[]>(page, "GET", "/api/v1/repartidores");
    const vehiculos = await apiConSesion<{ id: string; placa: string }[]>(page, "GET", "/api/v1/vehiculos");
    const hojas = await apiConSesion<Hoja[]>(page, "GET", `/api/v1/hojas-ruta?fecha=${hoyBogota()}`);
    const ids = NOMBRES.map((n) => fichas.find((f) => f.nombre === n)!.id);
    // El primero sin hoja hoy; con las cuatro usadas se reutiliza el último.
    const libre = ids.findIndex((id) => !hojas.some((h) => h.repartidor_id === id));
    repartidor = libre < 0 ? ids.length - 1 : libre;
    envios = await enviosEnBodega(page, tienda, 3);
    hojaId = await crearHojaPorApi(page, {
      repartidorId: ids[repartidor]!,
      fecha: fechaBogota(0),
      vehiculoId: vehiculos.find((v) => v.placa === PLACA)!.id,
    });
    for (const e of envios) await asignarPorApi(page, hojaId, e.bultoId);
  });

  test("entrar y recibir", async ({ browser }) => {
    test.setTimeout(120_000);
    const sinSesion = await browser.newContext({ ...TELEFONO.dispositivo, baseURL: DRIVER });
    const ingreso = await sinSesion.newPage();
    await ingreso.goto("/ingreso");
    await boton(ingreso, "Ahora no").click();
    const entrarBoton = boton(ingreso, "Entrar");
    await capturar(ingreso, ROL, "ingreso", [ingreso.getByText("Correo", { exact: true }), entrarBoton], [
      { el: entrarBoton, lado: "abajo" },
    ], 16);
    await sinSesion.close();

    telefono = await entrarSoloCon(browser, credenciales(repartidor), envios.map((e) => e.envioId));
    const { page, contexto } = telefono;
    await contexto.grantPermissions(["geolocation"]);
    await contexto.setGeolocation(GPS);
    const escanear = boton(page, "Escanear bulto");
    const escribirBoton = boton(page, "Escribir código");
    await esperarEstado(page, envios[0]!.codigo, "Por recibir");
    await capturar(page, ROL, "mi-hoja", [page.getByText(/^Recibidos \d+ de \d+$/), escanear, escribirBoton], [
      { el: escanear, lado: "arriba" },
      { el: escribirBoton, lado: "arriba" },
    ], 8);

    for (const e of envios) {
      await escribirCodigo(page, e.codigo);
      await esperarEstado(page, e.codigo, "Recibido");
    }
  });

  test("iniciar la ruta y la parada", async ({ page: admin }) => {
    await admin.goto("/consola");
    await registrarSalida(admin, hojaId);
    const { page } = telefono!;
    await boton(page, "Actualizar").click();
    const iniciar = boton(page, "Iniciar ruta");
    // Cuando el teléfono ya tiene la salida de bodega, se quita el aviso de que falta.
    await expect(page.getByText(/^Tu teléfono aún no tiene la salida/)).toHaveCount(0, { timeout: 20_000 });
    await iniciar.click();
    for (const e of envios) await esperarEstado(page, e.codigo, "En ruta");

    const parada = tarjetaDe(page, envios[0]!.codigo);
    const nombre = parada.getByRole("link").first();
    await capturar(page, ROL, "parada", [nombre, parada.getByText(/^Cobrar /)], [{ el: nombre, lado: "arriba" }], 14);
    await nombre.click();
    const entregar = page.getByRole("link", { name: "Entregar", exact: true });
    const novedad = page.getByRole("link", { name: "Reportar novedad", exact: true });
    await capturar(page, ROL, "acciones", [entregar, novedad], [
      { el: entregar, lado: "abajo" },
      { el: novedad, lado: "arriba" },
    ], 24);
    await entregar.click();
  });

  test("entregar", async () => {
    const { page } = telefono!;
    const nombre = page.getByLabel("Nombre de quien recibe", { exact: true });
    const receptor = page.getByRole("radiogroup", { name: "¿Quién recibe?" });
    await receptor.getByRole("radio").first().click();
    await nombre.fill("Receptor de prueba");
    await capturar(page, ROL, "receptor", [page.getByText("¿Quién recibe?", { exact: true }), nombre], [], 12);

    await page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }).click();
    const documento = page.getByLabel("Número de documento", { exact: true });
    await documento.fill("10203040");
    await capturar(page, ROL, "documento", [
      page.getByText("Número de documento", { exact: true }),
      page.getByText("Se digita. Nunca le tomes foto al documento."),
    ], [], 12);

    await boton(page, "Tomar foto").click();
    const confirmar = boton(page, "Entendido, tomar foto");
    await capturar(page, ROL, "antes-de-la-foto", [page.getByRole("group", { name: "Antes de la foto" })], [
      { el: confirmar, lado: "abajo" },
    ], 16);
    const camara = page.waitForEvent("filechooser");
    await confirmar.click();
    await (await camara).setFiles(fotoSintetica());
    await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });

    const cobro = page.getByRole("checkbox", { name: /en efectivo$/ });
    await cobro.click();
    const recaudo = page.getByRole("heading", { name: "Recaudo", exact: true }).locator("..");
    await capturar(page, ROL, "cobro", [recaudo], [], 12);
    await boton(page, "Guardar entrega").click();
    await expect(page.getByText("Entregada · por subir", { exact: true })).toBeVisible({ timeout: 15_000 });
    await page.getByRole("link", { name: "Volver a «Mi hoja»" }).click();
  });

  test("reportar una novedad", async () => {
    const { page } = telefono!;
    await tarjetaDe(page, envios[1]!.codigo).getByRole("link").first().click();
    await page.getByRole("link", { name: "Reportar novedad", exact: true }).click();
    const causas = page.getByRole("radiogroup", { name: "¿Por qué no se entregó?" });
    await causas.getByRole("radio", { name: /ausente/i }).click();
    // La lista es larga: con las primeras causas se reconoce.
    await capturar(page, ROL, "causas", [page.getByText("¿Por qué no se entregó?", { exact: true }), causas.getByRole("radio").nth(2)], [], 20);
    await boton(page, "Tomar foto").click();
    const camara = page.waitForEvent("filechooser");
    await boton(page, "Entendido, tomar foto").click();
    await (await camara).setFiles(fotoSintetica());
    await expect(page.getByText("1 foto", { exact: true })).toBeVisible({ timeout: 15_000 });
    await boton(page, "Guardar novedad").click();
    await expect(page.getByText("Novedad guardada.")).toBeVisible();
    await page.getByRole("link", { name: "Volver a la parada" }).last().click();
    await page.getByRole("link", { name: "Volver a «Mi hoja»" }).click();
    await expect(page.getByText("Todo subido")).toBeVisible({ timeout: 60_000 });
  });

  test("sin señal y al terminar", async ({ page: admin }) => {
    test.setTimeout(150_000);
    const { page, contexto } = telefono!;
    await tarjetaDe(page, envios[2]!.codigo).getByRole("link").first().click();
    await page.getByRole("link", { name: "Entregar", exact: true }).click();
    await expect(boton(page, "Guardar entrega")).toBeVisible();
    await contexto.setOffline(true);
    // Bodega lo da por faltante antes de que suba esta entrega: al volver la señal el sistema no la acepta.
    await admin.goto("/consola");
    await escribir(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/faltantes`, {
      bulto_id: envios[2]!.bultoId,
      observacion: "Práctica: no apareció al revisar el vehículo.",
    });
    await page.getByRole("radiogroup", { name: "¿Quién recibe?" }).getByRole("radio").first().click();
    await page.getByLabel("Nombre de quien recibe", { exact: true }).fill("Receptor de prueba");
    await page.getByRole("radiogroup", { name: "Tipo de documento" }).getByRole("radio", { name: /Cédula de ciudadanía/ }).click();
    await page.getByLabel("Número de documento", { exact: true }).fill("10203040");
    await boton(page, "Guardar entrega").click();
    await page.getByRole("link", { name: "Volver a «Mi hoja»" }).click();
    const porSubir = page.getByRole("status").filter({ hasText: "por subir" }).first();
    const aviso = page.getByText("Sin señal. Lo que recibas queda guardado y se sube cuando vuelva la señal.");
    await capturar(page, ROL, "sin-senal", [porSubir, boton(page, "Actualizar"), aviso], [], 8);

    await contexto.setOffline(false);
    const noSubido = page.getByRole("button").filter({ hasText: "no se pudo subir" });
    await expect(noSubido).toBeVisible({ timeout: 90_000 });
    await noSubido.click();
    const lista = page.getByRole("region", { name: "No se pudo subir" });
    const entendido = lista.getByRole("button", { name: /^Entendido/ }).first();
    const titulo = lista.getByRole("heading", { name: "No se pudo subir" });
    await capturar(page, ROL, "no-se-pudo", [titulo, lista.getByText("El coordinador lo revisa. No tienes que hacer nada más.")], [
      { el: entendido, lado: "abajo" },
    ], 10);
    await entendido.click();
    const todo = page.getByRole("status").filter({ hasText: "Todo subido" });
    await expect(todo).toBeVisible({ timeout: 90_000 });
  });
});
