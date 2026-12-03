import type { RegistroImportacion, ReporteImportacion } from "./tipos";

// Reportes de importación ya calculados (D-04). Datos sintéticos.
export const REPORTE_LLEGADA: ReporteImportacion = {
  tipo_texto: "Archivo de llegada",
  filas_leidas: 118,
  nuevas: 112,
  repetidas: 4,
  con_error: 2,
  fuera_cobertura: 2,
  errores: [
    { fila: 17, guia: "IM-PRUEBA-3017", motivo: "La fecha de escaneo no tiene un formato válido." },
    { fila: 63, guia: "—", motivo: "Falta la guía de IMILE." },
  ],
};

export const REPORTE_ENTREGAS: ReporteImportacion = {
  tipo_texto: "Archivo de entregas",
  filas_leidas: 86,
  nuevas: 79,
  repetidas: 5,
  con_error: 2,
  fuera_cobertura: 0,
  errores: [
    { fila: 9, guia: "IM-PRUEBA-4009", motivo: "La fecha de entrega no tiene un formato válido." },
    { fila: 41, guia: "IM-PRUEBA-4041", motivo: "Falta el nombre del repartidor en IMILE." },
  ],
};

export const HISTORIAL_IMPORTACIONES: RegistroImportacion[] = [
  { fecha_texto: "3 dic 2026, 08:05", archivo: "llegada-2026-12-03.xlsx", tipo_texto: "Archivo de llegada", nuevas: 112, repetidas: 4, con_error: 2 },
  { fecha_texto: "2 dic 2026, 18:40", archivo: "entregas-2026-12-02.xlsx", tipo_texto: "Archivo de entregas", nuevas: 79, repetidas: 5, con_error: 2 },
  { fecha_texto: "2 dic 2026, 08:12", archivo: "llegada-2026-12-02.xlsx", tipo_texto: "Archivo de llegada", nuevas: 98, repetidas: 0, con_error: 0 },
  { fecha_texto: "1 dic 2026, 18:22", archivo: "entregas-2026-12-01.xlsx", tipo_texto: "Archivo de entregas", nuevas: 91, repetidas: 12, con_error: 1 },
  { fecha_texto: "1 dic 2026, 08:03", archivo: "llegada-2026-12-01.xlsx", tipo_texto: "Archivo de llegada", nuevas: 105, repetidas: 0, con_error: 3 },
];
