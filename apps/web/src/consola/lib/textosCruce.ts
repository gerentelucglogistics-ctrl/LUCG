import type { components } from "@lucg/api-client";

// Textos del cruce diario (4.4; UI-SPEC, superficie 1). Solo presentación de los códigos estables de la API (reglas 5 y 8):
// el resultado de cada día lo decide la API.

export type ResultadoCruce = components["schemas"]["Resultado"];

export const TEXTOS_CRUCE = {
  titulo: "Cruce diario",
  descripcion:
    "Compara cada día los archivos de IMILE con lo que registraron la plataforma, bodega y los repartidores.",
  etiquetaTabla: "Días del cruce",
  queCargar: "los días",
  columnas: { dia: "Día", resultado: "Resultado", diferencias: "Diferencias", medido: "Medido el" },
  vacioTitulo: "Aún no hay días para cruzar",
  vacioInstruccion: "Carga los archivos de llegada y de entregas de IMILE.",
  cargar: "Cargar archivo",
};

/** Nombre y color del punto; el texto va en `ink`. */
type Estado = { texto: string; punto: string };
const RESULTADO_DESCONOCIDO: Estado = { texto: "Resultado desconocido", punto: "bg-muted" };

const RESULTADO: Record<ResultadoCruce, (diferencias: number) => Estado> = {
  SIN_DIFERENCIAS: () => ({ texto: "Sin diferencias", punto: "bg-estado-ok" }),
  EXPLICADO: (n) => ({ texto: `Diferencias explicadas (${n})`, punto: "bg-estado-ok" }),
  POR_EXPLICAR: (n) => ({ texto: `Por explicar (${n})`, punto: "bg-estado-alerta" }),
  ERROR_PLATAFORMA: () => ({ texto: "Error de la plataforma", punto: "bg-estado-error" }),
  EN_ESPERA: () => ({ texto: "Faltan archivos de IMILE", punto: "bg-estado-info" }),
  SIN_MOVIMIENTO: () => ({ texto: "Sin movimiento", punto: "bg-muted" }),
};

export function resultadoCruce(codigo: ResultadoCruce, diferencias: number): Estado {
  return RESULTADO[codigo]?.(diferencias) ?? RESULTADO_DESCONOCIDO;
}
