import { ErrorApi } from "./errores";

/**
 * ¿La cuenta elegida usa el conector IMILE? Lo dice la API en `usa_conector`; la web no lo deduce (regla 5).
 * Sin cuenta, no. D-17 de 3.5.1: si el campo no llega, cuenta como «sí», porque la web sale antes que la API (la vista
 * previa de un PR va contra la API de dev, y prod espera la aprobación). Es temporal: se retira en la fase 3.5.2, con la
 * API de 3.5.1 ya en prod. Con el dato presente, manda el dato.
 */
export function usaConectorImile(cuenta: { usa_conector?: boolean } | undefined): boolean {
  return cuenta !== undefined && cuenta.usa_conector !== false;
}

/** El 409 de la API para una cuenta que existe pero no usa el conector (D-06 de 3.5.1). */
export function esCuentaSinConector(error: unknown): boolean {
  return error instanceof ErrorApi && error.message === "CUENTA_SIN_CONECTOR";
}
