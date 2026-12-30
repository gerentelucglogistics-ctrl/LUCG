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
const KILOS = new Intl.NumberFormat("es-CO", { maximumFractionDigits: 3 });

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

/** Día en Bogotá de un instante de la API: `12 dic 2026` (solo presentación). */
export const diaBogota = (iso: string) => fechaCorta(fechaHora(iso).slice(0, 10));

/** `30000` → `30.000`: como queda un campo de pesos al salir de él. */
export function conMiles(valor: number): string {
  return PESOS.format(valor);
}

/** «30000» o «30.000» → 30000. Con decimales, letras, signos o vacío, null: «3.00» no se lee como 300 (D-17). */
export function leerPesos(texto: string): number | null {
  const limpio = texto.trim();
  return /^(\d+|\d{1,3}(\.\d{3})+)$/.test(limpio) ? Number(limpio.replaceAll(".", "")) : null;
}

/** `4.5` → `4,5 kg`: coma decimal, hasta 3 decimales y sin ceros al final. */
export function kilos(valor: number | string): string {
  return `${KILOS.format(Number(valor))} kg`;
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

const MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

/** `2048` → `2 KB`; desde 1 MB, con un decimal. */
export function tamanoTexto(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** `2027-01-05` → `5 ene 2027`. Es una fecha de calendario (sin hora): no se convierte de zona. Otro texto se devuelve igual. */
export function fechaCorta(fecha: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(fecha);
  const mes = m ? MESES_CORTOS[Number(m[2]) - 1] : undefined;
  return m && mes ? `${Number(m[3])} ${mes} ${m[1]}` : fecha;
}

/** `2026-12-25T04:59:00Z` → `24 dic 2026, 23:59`: instante en hora de Bogotá con la fecha corta. */
export function fechaHoraCorta(iso: string): string {
  const [dia = "", hora = ""] = fechaHora(iso).split(" ");
  return `${fechaCorta(dia)}, ${hora}`;
}

/** Hoy en Bogotá como `AAAA-MM-DD`, la forma de un `<input type="date">`, sin depender de la zona de la máquina. */
export const hoyEnBogota = () => fechaHora(new Date().toISOString()).slice(0, 10);

// Los valores declarados llegan como texto («120000.00», `numeric(14,2)`): se trabaja sobre el texto para no redondear.

/** Valor para precargar un campo de pesos: sin los centavos en cero; con centavos, tal cual. */
export function valorParaCampo(valor: string | null): string {
  return valor === null ? "" : valor.replace(/\.0+$/, "");
}

/** Acepta de 1 a 10 dígitos, el valor precargado sin tocar o el campo vacío (es opcional). */
export function valorPesosValido(texto: string, inicial: string): boolean {
  return texto === "" || texto === inicial || /^\d{1,10}$/.test(texto);
}

/** `120000.50` → `$ 120.000,50`; los centavos en cero no salen. A diferencia de `pesos`, no redondea. */
export function pesosExactos(valor: string): string {
  const [entero = "", decimales = ""] = valor.split(".");
  const miles = entero.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `$ ${miles}${/[1-9]/.test(decimales) ? `,${decimales.padEnd(2, "0")}` : ""}`;
}

/** El día anterior de una fecha de calendario `AAAA-MM-DD` (solo para el texto de confirmación; el cierre real lo hace la API). */
export function diaAnterior(fecha: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(fecha);
  if (!m) return fecha;
  return new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3]) - 1)).toISOString().slice(0, 10);
}

/**
 * Hora local de Bogotá de un `<input type="datetime-local">` (`2026-12-09T14:30`) a ISO con zona. Colombia no tiene
 * horario de verano: el desfase es siempre -05:00. Un texto con otra forma da `null` y no se envía.
 */
export function horaBogotaAIso(local: string): string | null {
  const m = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(:\d{2})?$/.exec(local);
  return m ? `${m[1]}${m[2] ?? ":00"}-05:00` : null;
}
