// Formatos de pantalla del driver. Las fechas se guardan en UTC y se muestran en America/Bogota (regla 7).
const HORA = new Intl.DateTimeFormat("es-CO", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "America/Bogota" });
const PESOS = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 });

export function horaBogota(iso: string): string {
  return HORA.format(new Date(iso));
}

export function pesos(monto: number): string {
  return PESOS.format(monto);
}
