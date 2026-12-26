// Formatos de pantalla del driver. Las fechas se guardan en UTC y se muestran en America/Bogota (regla 7).
const HORA = new Intl.DateTimeFormat("es-CO", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "America/Bogota" });
// «7:42»: la hora sin cero a la izquierda, como la dice el repartidor.
const HORA_CORTA = new Intl.DateTimeFormat("es-CO", { hour: "numeric", minute: "2-digit", hourCycle: "h23", timeZone: "America/Bogota" });
// AAAA-MM-DD en Bogotá: en-CA da justo ese formato.
const DIA_BOGOTA = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" });
const PESOS = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 });
// Intl da «16 de dic» según la versión de ICU; el repartidor lee «16 dic».
const MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

export function horaBogota(iso: string): string {
  return HORA.format(new Date(iso));
}

export function horaCorta(iso: string): string {
  return HORA_CORTA.format(new Date(iso));
}

/** «24 dic, 23:59»: fecha límite sin año, con la fecha siempre escrita porque la ruta puede ser de ayer. */
export function limiteCorto(iso: string): string {
  const d = new Date(iso);
  // `horaCorta` no pone el cero a la izquierda y «hour12: false» puede dar «24:00» a medianoche.
  return `${fechaCorta(DIA_BOGOTA.format(d))}, ${horaCorta(iso).padStart(5, "0")}`;
}

/** Fecha de hoy en Bogotá según el reloj del teléfono (AAAA-MM-DD). Solo para avisos: la fecha de la ruta la da la API. */
export function hoyBogota(ahora: Date = new Date()): string {
  return DIA_BOGOTA.format(ahora);
}

/** «16 dic» de una fecha de Bogotá AAAA-MM-DD, sin moverla de día. */
export function fechaCorta(fecha: string): string {
  const [, mes, dia] = fecha.split("-").map(Number);
  return `${dia} ${MESES[mes - 1] ?? ""}`.trim();
}

export function pesos(monto: number): string {
  return PESOS.format(monto);
}

/** AAAA-MM-DD `dias` después de una fecha AAAA-MM-DD, sin depender de la zona del teléfono. */
export function sumarDias(fecha: string, dias: number): string {
  const d = new Date(`${fecha}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + dias);
  return d.toISOString().slice(0, 10);
}
