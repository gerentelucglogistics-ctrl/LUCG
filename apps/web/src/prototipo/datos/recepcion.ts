// Todo viene ya calculado (regla 5).
export type ResultadoEscaneo = "coincide" | "no-en-relacion" | "no-reconocida";

// Relación de llegada del día y el resultado de cada guía escaneada, precalculados como los daría la API.
export const RELACION_LLEGADA: string[] = [
  "IM-PRUEBA-2001",
  "IM-PRUEBA-2002",
  "IM-PRUEBA-2003",
  "IM-PRUEBA-2004",
  "IM-PRUEBA-2005",
  "IM-PRUEBA-2006",
  "IM-PRUEBA-2007",
  "IM-PRUEBA-2008",
];

export const RESULTADOS_ESCANEO: Record<string, ResultadoEscaneo> = {
  "IM-PRUEBA-2001": "coincide",
  "IM-PRUEBA-2002": "coincide",
  "IM-PRUEBA-2003": "coincide",
  "IM-PRUEBA-2004": "coincide",
  "IM-PRUEBA-2005": "coincide",
  "IM-PRUEBA-2006": "coincide",
  "IM-PRUEBA-2007": "coincide",
  "IM-PRUEBA-2008": "coincide",
  "IM-PRUEBA-9001": "no-en-relacion",
  "XX-PRUEBA-0000": "no-reconocida",
};
