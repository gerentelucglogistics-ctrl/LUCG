import type { CierreMes, LiquidacionMes } from "./tipos";

// Liquidación «por envío entregado», con montos de ejemplo ya calculados (regla 5, D-22). Sin tarifas reales.
export const LIQUIDACION_MES: LiquidacionMes = {
  mes_texto: "diciembre de 2026",
  filas: [
    {
      repartidor: "Repartidor de prueba 1",
      envios_entregados: 4,
      tarifa_texto: "$ 3.500",
      total_texto: "$ 14.000",
      detalle: [
        { guia: "IM-PRUEBA-0015", entregado_texto: "2 dic 2026, 20:30", municipio: "Apartadó", valor_texto: "$ 3.500" },
        { guia: "IM-PRUEBA-5001", entregado_texto: "2 dic 2026, 11:15", municipio: "Apartadó", valor_texto: "$ 3.500" },
        { guia: "IM-PRUEBA-5002", entregado_texto: "1 dic 2026, 15:40", municipio: "Carepa", valor_texto: "$ 3.500" },
        { guia: "IM-PRUEBA-5003", entregado_texto: "1 dic 2026, 10:05", municipio: "Chigorodó", valor_texto: "$ 3.500" },
      ],
    },
    {
      repartidor: "Repartidor de prueba 2",
      envios_entregados: 3,
      tarifa_texto: "$ 3.500",
      total_texto: "$ 10.500",
      detalle: [
        { guia: "IM-PRUEBA-0016", entregado_texto: "3 dic 2026, 10:10", municipio: "Carepa", valor_texto: "$ 3.500" },
        { guia: "IM-PRUEBA-5004", entregado_texto: "2 dic 2026, 16:20", municipio: "Turbo", valor_texto: "$ 3.500" },
        { guia: "IM-PRUEBA-5005", entregado_texto: "1 dic 2026, 12:30", municipio: "Necoclí", valor_texto: "$ 3.500" },
      ],
    },
    {
      repartidor: "Repartidor de prueba 3",
      envios_entregados: 2,
      tarifa_texto: "$ 3.500",
      total_texto: "$ 7.000",
      detalle: [
        { guia: "IM-PRUEBA-5006", entregado_texto: "2 dic 2026, 09:45", municipio: "Mutatá", valor_texto: "$ 3.500" },
        { guia: "IM-PRUEBA-5007", entregado_texto: "1 dic 2026, 17:10", municipio: "Arboletes", valor_texto: "$ 3.500" },
      ],
    },
  ],
  total_mes_texto: "$ 31.500",
  entregas_sin_equivalencia: 5,
};

export const CIERRE_MES: CierreMes = {
  resumen: {
    entregados: 9,
    vencidos: 4,
    multa_estimada_texto: "Sin tarifa de multa cargada",
    liquidacion_total_texto: "$ 31.500",
    entregas_sin_equivalencia: 5,
  },
  verificaciones: [
    { texto: "Los archivos de llegada y de entregas del mes están importados.", ok: true },
    { texto: "Cada repartidor tiene una tarifa vigente.", ok: true },
    { texto: "Todas las entregas tienen un repartidor con equivalencia confirmada.", ok: false },
  ],
  bloqueado_motivo: "No puedes cerrar el mes: hay 5 entregas sin equivalencia confirmada.",
};
