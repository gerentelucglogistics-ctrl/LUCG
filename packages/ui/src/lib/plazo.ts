// Plazos de la consola y la app: un solo nivel y un solo formato del tiempo. Funciones puras: el instante
// siempre llega como parámetro y las horas del contrato nunca llegan aquí.
import type { NivelSemaforo } from "../componentes/consola/semaforo-plazo";

const MINUTO = 60_000;
const HORA = 60 * MINUTO;
const DIA = 24 * HORA;

/**
 * Nivel a partir de dos instantes que da la API; sin fecha límite, null. Repite `vencimientos.nivel` de la API
 * con la misma tabla de casos (`plazo.casos.json`): en el límite exacto todavía no está vencido.
 */
export function nivelPlazo(limite: string | null, amarilloDesde: string | null, ahora: Date): NivelSemaforo | null {
  if (limite === null) return null;
  if (Date.parse(limite) < ahora.getTime()) return "error";
  return amarilloDesde !== null && Date.parse(amarilloDesde) <= ahora.getTime() ? "alerta" : "ok";
}

/** «2 días y 3 h», «5 h», «20 min» o «menos de 1 min», redondeando hacia abajo. */
export function textoDuracion(ms: number): string {
  if (ms >= DIA) {
    const dias = Math.floor(ms / DIA);
    const horas = Math.floor((ms % DIA) / HORA);
    const texto = dias === 1 ? "1 día" : `${dias} días`;
    return horas ? `${texto} y ${horas} h` : texto;
  }
  if (ms >= HORA) return `${Math.floor(ms / HORA)} h`;
  if (ms >= MINUTO) return `${Math.floor(ms / MINUTO)} min`;
  return "menos de 1 min";
}

/** Lo que falta para la fecha límite, o lo que pasó desde ella, visto en `instante`. */
export function textoTiempo(limite: string, instante: string | Date): string {
  const falta = Date.parse(limite) - new Date(instante).getTime();
  if (falta < 0) return -falta < MINUTO ? "acaba de vencer" : `venció hace ${textoDuracion(-falta)}`;
  const texto = textoDuracion(falta);
  const singular = texto.startsWith("1 ") || falta < MINUTO;
  return `${singular ? "queda" : "quedan"} ${texto}`;
}
