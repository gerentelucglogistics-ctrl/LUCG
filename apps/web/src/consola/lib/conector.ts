import { ErrorApi } from "./errores";

/**
 * ¿La cuenta elegida usa el conector IMILE? Lo dice la API en `usa_conector`; la web no lo deduce (regla 5).
 * Sin cuenta, no.
 */
export function usaConectorImile(cuenta: { usa_conector: boolean } | undefined): boolean {
  return cuenta?.usa_conector === true;
}

/** El 409 de la API para una cuenta que existe pero no usa el conector (D-06 de 3.5.1). */
export function esCuentaSinConector(error: unknown): boolean {
  return error instanceof ErrorApi && error.message === "CUENTA_SIN_CONECTOR";
}
