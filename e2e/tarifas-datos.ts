import { execFileSync } from "node:child_process";
import path from "node:path";
import type { Page } from "@playwright/test";
import { apiConSesion } from "./consola";
import type { Cuenta, Fila } from "./cruce-datos";
import { escribir, hoyBogota } from "./recepcion-datos";

// Datos sintéticos del e2e de las tarifas (fase 5.1, plan 05.1-23). Todo entra por la API de la plataforma, igual en local
// y en dev: aquí no se abre ninguna conexión a la base. Cada corrida crea sus propias cuentas, ficticias y con su marca, y
// los montos son inventados. La tarifa general es única, no se borra y afecta a todas las cuentas que no son aliados: solo
// se toca en local (T-5.1-56).

/** Valores de un destino como los pide la API: 0 en un adicional y `null` en la devolución son «no se cobra». */
export type Valores = {
  base: number;
  kilos_incluidos: number | null;
  kilo_adicional: number;
  bulto_adicional: number;
  devolucion: number | null;
};

export const soloBase = (base: number): Valores => ({
  base,
  kilos_incluidos: null,
  kilo_adicional: 0,
  bulto_adicional: 0,
  devolucion: null,
});

const ES_DE_ESTA_MAQUINA = ["localhost", "127.0.0.1"];

/**
 * Antes de cualquier escritura de la tarifa general. Además del nombre del proyecto mira las direcciones: `local` con
 * `BASE_URL_API` o `BASE_URL_WEB` de otro ambiente también escribiría allá.
 */
export function exigirGeneralLocal(proyecto: string): void {
  const destinos = [process.env.BASE_URL_API, process.env.BASE_URL_WEB ?? "http://localhost:5173"];
  const local = destinos.every((url) => url && ES_DE_ESTA_MAQUINA.includes(new URL(url).hostname));
  if (proyecto !== "local" || !local) {
    throw new Error("la tarifa general solo se prueba contra la base local (D-05, T-5.1-56)");
  }
}

const modalidad = {
  modalidad_legal: "SUBCONTRATISTA",
  operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
};

async function crearCuenta(page: Page, tipo: "DIRECTO" | "ALIADO", nombre: string, marca: string): Promise<Cuenta> {
  const { id } = await escribir<{ id: string }>(page, "POST", "/api/v1/cuentas", {
    tipo,
    nombre,
    contrato_inicial: { ...modalidad, vigente_desde: hoyBogota() },
  });
  return { id, nombre, marca };
}

export const crearCuentaDirecta = (page: Page, marca: string) =>
  crearCuenta(page, "DIRECTO", `E2E Tarifas ${marca}`, marca);

/** El nombre que empieza por «IMILE» le da el conector: así `importar` puede cargarle archivos. */
export const crearCuentaAliada = (page: Page, marca: string) =>
  crearCuenta(page, "ALIADO", `IMILE E2E Tarifas ${marca}`, marca);

/** Primera tarifa de una cuenta, desde hoy. */
export async function crearTarifa(page: Page, cuentaId: string, valores: Valores): Promise<string> {
  const { id } = await escribir<{ id: string }>(page, "POST", `/api/v1/cuentas/${cuentaId}/tarifas`, {
    vigente_desde: hoyBogota(),
    valores,
    excepciones: [],
  });
  return id;
}

/** Envío de mostrador de un bulto, sin peso si no se dice. El municipio se resuelve por su nombre. */
export async function capturar(
  page: Page,
  cuentaId: string,
  { municipio = "Apartadó", peso }: { municipio?: string; peso?: string } = {},
): Promise<{ id: string; guia_lucg: string }> {
  return escribir(page, "POST", "/api/v1/capturas", {
    cuenta_id: cuentaId,
    caja_aqui: true,
    hora_dispositivo: new Date().toISOString(),
    bultos: 1,
    ...(peso ? { peso } : {}),
    destinatario: "Destinatario de prueba",
    telefono: "3000000000",
    direccion: "Calle 1 # 1-1",
    municipio,
  });
}

export async function envioPorReferencia(page: Page, referencia: string): Promise<string> {
  const r = await apiConSesion<{ candidatos: { envio_id: string }[] }>(
    page,
    "GET",
    `/api/v1/envios/resolver?ref=${encodeURIComponent(referencia)}`,
  );
  return r.candidatos[0]!.envio_id;
}

/** `n` guías de la corrida. El número final decide el municipio en el Excel sintético (módulo 4). */
export const guias = (marca: string, n: number): string[] =>
  Array.from({ length: n }, (_, i) => `TAR${marca}-${i + 1}`);

export const aLas = (referencias: string[], dia: string, hora: string): Fila[] =>
  referencias.map((g) => [g, `${dia} ${hora}`]);

/** El mes anterior en Bogotá: su periodo (`AAAA-MM`), el día 15 para las llegadas y el 16 para las entregas. */
export function mesAnterior(): { periodo: string; llegada: string; entrega: string } {
  const [anio, mes] = hoyBogota().split("-").map(Number);
  const dia = (d: number) => new Date(Date.UTC(anio!, mes! - 2, d)).toISOString().slice(0, 10);
  return { periodo: dia(1).slice(0, 7), llegada: dia(15), entrega: dia(16) };
}

// Suma la columna «Valor» de la hoja «Facturables», como lo haría quien abre el libro.
const SUMAR = `
import io, sys
from openpyxl import load_workbook
filas = list(load_workbook(io.BytesIO(sys.stdin.buffer.read()), data_only=True)["Facturables"].values)
columna = filas[0].index("Valor")
print(len(filas) - 1, sum(f[columna] or 0 for f in filas[1:]))
`;

export function sumarExcel(libro: Buffer): { filas: number; total: number } {
  const salida = execFileSync("uv", ["run", "--frozen", "python", "-c", SUMAR], {
    cwd: path.resolve(__dirname, "../apps/api"),
    input: libro,
    encoding: "utf8",
    timeout: 120_000,
  });
  const [filas, total] = salida.trim().split(" ").map(Number);
  return { filas: filas!, total: total! };
}
