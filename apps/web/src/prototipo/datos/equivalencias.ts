import type { EquivalenciaFalsa } from "./tipos";

// Nombres del campo DA de IMILE (texto libre con variaciones) y el repartidor que la API sugiere. Sintéticos.
export const EQUIVALENCIAS_PENDIENTES: EquivalenciaFalsa[] = [
  { nombre_imile: "DA PRUEBA UNO  ", repartidor_sugerido: "Repartidor de prueba 1", entregas_afectadas: 3 },
  { nombre_imile: "da prueba dos", repartidor_sugerido: "Repartidor de prueba 2", entregas_afectadas: 2 },
];

export const EQUIVALENCIAS_CONFIRMADAS: EquivalenciaFalsa[] = [
  { nombre_imile: "DA PRUEBA TRES", repartidor_sugerido: "Repartidor de prueba 3", entregas_afectadas: 18 },
  { nombre_imile: "DA PRUEBA CUATRO", repartidor_sugerido: "Repartidor de prueba 4", entregas_afectadas: 11 },
  { nombre_imile: "DA PRUEBA CINCO", repartidor_sugerido: "Repartidor de prueba 5", entregas_afectadas: 7 },
];
