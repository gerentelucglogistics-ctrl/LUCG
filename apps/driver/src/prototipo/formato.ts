// Formatos de pantalla de la PWA. Las fechas se guardan en UTC y se muestran en America/Bogota (regla 7).
const HORA = new Intl.DateTimeFormat("es-CO", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "America/Bogota" });
const PESOS = new Intl.NumberFormat("es-CO", { style: "currency", currency: "COP", maximumFractionDigits: 0 });

export function horaBogota(iso: string): string {
  return HORA.format(new Date(iso));
}

export function pesos(monto: number): string {
  return PESOS.format(monto);
}

/** Solo dígitos; un celular colombiano de 10 dígitos recibe el prefijo 57 para wa.me. */
export function digitos(telefono: string): string {
  return telefono.replace(/\D/g, "");
}

export function enlaceWhatsApp(telefono: string): string {
  const d = digitos(telefono);
  return `https://wa.me/${d.length === 10 ? `57${d}` : d}`;
}

export function enlaceMapa(direccion: string, municipio: string): string {
  return `https://www.google.com/maps/dir/?api=1&destination=${encodeURIComponent(`${direccion}, ${municipio}`)}`;
}
