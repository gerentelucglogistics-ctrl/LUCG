// Solo presentación (regla 5): fechas en America/Bogota y pesos con separador de miles. Ningún cálculo de negocio.
import { POR_CONFIRMAR } from "./textos";

const ZONA = "America/Bogota";

const FECHA_HORA = new Intl.DateTimeFormat("es-CO", {
  timeZone: ZONA,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});
const PESOS = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 0 });

function partes(f: Intl.DateTimeFormat, iso: string): Record<string, string> {
  return Object.fromEntries(f.formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
}

/** `2026-11-30 00:00` en hora de Bogotá, sin depender de la zona de la máquina. */
export function fechaHora(iso: string): string {
  const p = partes(FECHA_HORA, iso);
  return `${p.year}-${p.month}-${p.day} ${p.hour}:${p.minute}`;
}

/** `$ 1.234.567`: separador de miles es-CO, sin decimales. */
export function pesos(valor: number | string): string {
  return `$ ${PESOS.format(Number(valor))}`;
}

const MESES = [
  "enero",
  "febrero",
  "marzo",
  "abril",
  "mayo",
  "junio",
  "julio",
  "agosto",
  "septiembre",
  "octubre",
  "noviembre",
  "diciembre",
];

/** `2026-11` → `noviembre de 2026`; un texto que no sea un periodo se devuelve igual. */
export function mesTexto(periodo: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(periodo);
  const nombre = m ? MESES[Number(m[2]) - 1] : undefined;
  return m && nombre ? `${nombre} de ${m[1]}` : periodo;
}

/** Multa de un conjunto o de una fila: el monto solo si la API la dio por calculada; si no, «por confirmar: gerencia». */
export function textoMulta(estado: "CALCULADA" | "POR_CONFIRMAR", monto: string | null, leyenda?: string | null): string {
  return estado === "CALCULADA" && monto !== null ? pesos(monto) : (leyenda ?? POR_CONFIRMAR);
}
