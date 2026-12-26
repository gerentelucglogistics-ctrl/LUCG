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

/**
 * ¿El fallo quita lo que ya se veía? Solo si dice que no se puede o no existe (403, 404, sin conector). Cualquier otro,
 * como un 5xx durante el refresco de 60 s, deja la pantalla montada: desmontarla borra lo escrito y lo marcado.
 */
export function falloReemplaza(error: unknown): boolean {
  return (error instanceof ErrorApi && (error.status === 403 || error.status === 404)) || esCuentaSinConector(error);
}
