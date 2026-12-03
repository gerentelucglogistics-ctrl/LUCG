import type { GrupoPanel } from "@lucg/ui";
import type { EstadoOperativo } from "@lucg/domain";

// D-04: tipos de los datos falsos del prototipo, definidos sobre @lucg/domain. Se reemplazan por los de
// packages/api-client en 1.5, cuando la API exponga los esquemas de envíos. Todo viene ya calculado (regla 5).

export type { EstadoOperativo, GrupoPanel };

export type NivelPlazo = "ok" | "alerta" | "error";

export type EventoFalso = {
  id: string;
  nombre: string;
  fecha_texto: string;
  actor: string;
  custodia: string;
  codigo: EstadoOperativo;
  grupo: GrupoPanel;
};

export type EnvioFalso = {
  guia_lucg: string;
  guia_imile: string;
  cuenta: string;
  destinatario: string;
  municipio: string;
  bultos: number;
  estado_codigo: EstadoOperativo;
  estado_nombre: string;
  grupo: GrupoPanel;
  recibido_texto: string;
  antiguedad_texto: string;
  semaforo: { nivel: NivelPlazo; fecha_limite_texto: string; tiempo_restante_texto: string };
  repartidor: string | null;
  marcas: string[];
  custodia_texto: string;
  eventos: EventoFalso[];
};

export type IndicadoresImile = {
  pendientes: number;
  proximos_a_vencer: number;
  vencidos: number;
  multa_estimada_texto: string;
};

export type FilaErrorImportacion = { fila: number; guia: string; motivo: string };

export type ReporteImportacion = {
  tipo_texto: "Archivo de llegada" | "Archivo de entregas";
  filas_leidas: number;
  nuevas: number;
  repetidas: number;
  con_error: number;
  fuera_cobertura: number;
  errores: FilaErrorImportacion[];
};

export type RegistroImportacion = {
  fecha_texto: string;
  archivo: string;
  tipo_texto: ReporteImportacion["tipo_texto"];
  nuevas: number;
  repetidas: number;
  con_error: number;
};

export type EquivalenciaFalsa = {
  nombre_imile: string;
  repartidor_sugerido: string;
  entregas_afectadas: number;
};

export type DetalleLiquidacion = { guia: string; entregado_texto: string; municipio: string; valor_texto: string };

export type FilaLiquidacion = {
  repartidor: string;
  envios_entregados: number;
  tarifa_texto: string;
  total_texto: string;
  detalle: DetalleLiquidacion[];
};

export type LiquidacionMes = {
  mes_texto: string;
  filas: FilaLiquidacion[];
  total_mes_texto: string;
  entregas_sin_equivalencia: number;
};

export type CierreMes = {
  resumen: {
    entregados: number;
    vencidos: number;
    multa_estimada_texto: string;
    liquidacion_total_texto: string;
    entregas_sin_equivalencia: number;
  };
  verificaciones: { texto: string; ok: boolean }[];
  bloqueado_motivo: string | null;
};

export type ResultadoEscaneo = "coincide" | "no-en-relacion" | "no-reconocida";
