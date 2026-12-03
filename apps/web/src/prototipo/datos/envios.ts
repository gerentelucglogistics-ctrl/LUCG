import type { EnvioFalso, EstadoOperativo, EventoFalso, GrupoPanel, IndicadoresImile, NivelPlazo } from "./tipos";

// Nombre y grupo de cada estado, tal como los entrega la API (docs/dominio/estados.md). datos.test.ts los
// compara contra ese documento. El prototipo "ahora" es el 3 dic 2026, 15:00 (America/Bogota).
export const ESTADOS: Record<EstadoOperativo, { nombre: string; grupo: GrupoPanel }> = {
  GUIA_CREADA: { nombre: "Guía creada", grupo: "por-recibir" },
  PENDIENTE_RECOGIDA: { nombre: "Pendiente de recogida", grupo: "por-recibir" },
  EN_TRANSITO_A_LUCG: { nombre: "En viaje troncal hacia LUCG", grupo: "por-recibir" },
  RECIBIDO_BODEGA: { nombre: "Recibido en bodega", grupo: "en-inventario" },
  CON_DIFERENCIA_RECEPCION: { nombre: "Recibido con diferencia", grupo: "en-inventario" },
  DISPONIBLE_ASIGNACION: { nombre: "Disponible para asignación", grupo: "en-inventario" },
  BLOQUEADO_BODEGA: { nombre: "Retenido en bodega", grupo: "en-inventario" },
  ASIGNADO: { nombre: "Asignado al repartidor", grupo: "asignados" },
  EN_PODER_REPARTIDOR: { nombre: "Recibido por repartidor", grupo: "asignados" },
  EN_RUTA: { nombre: "En ruta de entrega", grupo: "en-ruta" },
  ENTREGADO: { nombre: "Entregado", grupo: "entregados" },
  ENTREGADO_PARCIAL: { nombre: "Entregado parcialmente", grupo: "en-ruta" },
  CON_NOVEDAD: { nombre: "Novedad reportada", grupo: "con-novedades" },
  REPROGRAMADO: { nombre: "Pendiente de reintento / Reprogramado", grupo: "con-novedades" },
  DEVUELTO_BODEGA: { nombre: "Devuelto a bodega", grupo: "devueltos-bodega" },
  FALTANTE: { nombre: "Faltante", grupo: "con-novedades" },
  EN_DEVOLUCION: { nombre: "En proceso de devolución al remitente", grupo: "en-devolucion" },
  DEVUELTO_REMITENTE: { nombre: "Devuelto al remitente", grupo: "cerrados" },
  ENTREGADO_TRANSPORTADOR_TERCERO: { nombre: "Entregado a otra transportadora", grupo: "entregados" },
  SINIESTRADO: { nombre: "Siniestrado (perdido o dañado sin reparación)", grupo: "cerrados" },
  ANULADO: { nombre: "Anulado", grupo: "cerrados" },
};

const CUSTODIA: Partial<Record<EstadoOperativo, string>> = {
  RECIBIDO_BODEGA: "Bodega",
  DISPONIBLE_ASIGNACION: "Bodega",
  ASIGNADO: "Bodega",
  EN_PODER_REPARTIDOR: "Repartidor",
  EN_RUTA: "Repartidor",
  CON_NOVEDAD: "Repartidor",
  DEVUELTO_BODEGA: "Bodega",
  EN_DEVOLUCION: "Bodega",
  ENTREGADO: "Destinatario",
};

const SISTEMA = "Archivo de IMILE";
const BODEGA = "Operador de bodega de prueba";
const COORDINADOR = "Coordinador de prueba";

type Paso = [codigo: EstadoOperativo, fecha: string, actor: string];

type Semilla = {
  n: number;
  municipio: string;
  bultos: number;
  recibido: string;
  antiguedad: string;
  plazo: [NivelPlazo, limite: string, restante: string];
  repartidor: string | null;
  marcas: string[];
  pasos: Paso[];
};

function construir(s: Semilla): EnvioFalso {
  const numero = String(s.n).padStart(4, "0");
  const ultimo = s.pasos[s.pasos.length - 1][0];
  const eventos: EventoFalso[] = s.pasos.map(([codigo, fecha, actor], i) => ({
    id: `ev-${numero}-${i + 1}`,
    nombre: ESTADOS[codigo].nombre,
    fecha_texto: fecha,
    actor,
    custodia: CUSTODIA[codigo] ?? "Bodega",
    codigo,
    grupo: ESTADOS[codigo].grupo,
  }));
  return {
    guia_lucg: `LUCG-PRUEBA-${numero}`,
    guia_imile: `IM-PRUEBA-${numero}`,
    cuenta: "IMILE",
    destinatario: `Destinatario de prueba ${s.n}`,
    municipio: s.municipio,
    bultos: s.bultos,
    estado_codigo: ultimo,
    estado_nombre: ESTADOS[ultimo].nombre,
    grupo: ESTADOS[ultimo].grupo,
    recibido_texto: s.recibido,
    antiguedad_texto: s.antiguedad,
    semaforo: { nivel: s.plazo[0], fecha_limite_texto: s.plazo[1], tiempo_restante_texto: s.plazo[2] },
    repartidor: s.repartidor,
    marcas: s.marcas,
    custodia_texto: CUSTODIA[ultimo] ?? "Bodega",
    // La API entrega el más reciente primero.
    eventos: eventos.reverse(),
  };
}

const R1 = "Repartidor de prueba 1";
const R2 = "Repartidor de prueba 2";
const R3 = "Repartidor de prueba 3";

const SEMILLAS: Semilla[] = [
  {
    n: 1, municipio: "Apartadó", bultos: 1, recibido: "1 dic 2026, 08:10", antiguedad: "2 d 7 h",
    plazo: ["alerta", "3 dic 2026, 23:59", "quedan 8 h"], repartidor: R1, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "1 dic 2026, 08:10", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "1 dic 2026, 09:05", BODEGA],
      ["ASIGNADO", "3 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "3 dic 2026, 08:00", R1],
      ["EN_RUTA", "3 dic 2026, 08:40", R1],
    ],
  },
  {
    n: 2, municipio: "Carepa", bultos: 2, recibido: "2 dic 2026, 09:30", antiguedad: "1 d 5 h",
    plazo: ["ok", "4 dic 2026, 23:59", "quedan 1 d 8 h"], repartidor: R2, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "2 dic 2026, 09:30", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "2 dic 2026, 10:15", BODEGA],
      ["ASIGNADO", "3 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "3 dic 2026, 08:05", R2],
      ["EN_RUTA", "3 dic 2026, 08:50", R2],
    ],
  },
  {
    n: 3, municipio: "Turbo", bultos: 1, recibido: "30 nov 2026, 10:05", antiguedad: "3 d 5 h",
    plazo: ["error", "2 dic 2026, 23:59", "vencido hace 15 h"], repartidor: R1, marcas: ["FUERA_HORARIO"],
    pasos: [
      ["RECIBIDO_BODEGA", "30 nov 2026, 10:05", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "30 nov 2026, 11:00", BODEGA],
      ["ASIGNADO", "1 dic 2026, 07:20", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "1 dic 2026, 08:00", R1],
      ["EN_RUTA", "1 dic 2026, 08:30", R1],
      ["CON_NOVEDAD", "1 dic 2026, 15:45", R1],
    ],
  },
  {
    n: 4, municipio: "Chigorodó", bultos: 1, recibido: "3 dic 2026, 07:45", antiguedad: "7 h",
    plazo: ["ok", "5 dic 2026, 23:59", "quedan 2 d 8 h"], repartidor: null, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "3 dic 2026, 07:45", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "3 dic 2026, 09:10", BODEGA],
    ],
  },
  {
    n: 5, municipio: "Mutatá", bultos: 3, recibido: "3 dic 2026, 11:20", antiguedad: "3 h",
    plazo: ["ok", "5 dic 2026, 23:59", "quedan 2 d 8 h"], repartidor: null, marcas: [],
    pasos: [["RECIBIDO_BODEGA", "3 dic 2026, 11:20", SISTEMA]],
  },
  {
    n: 6, municipio: "Necoclí", bultos: 1, recibido: "2 dic 2026, 14:00", antiguedad: "1 d 1 h",
    plazo: ["ok", "4 dic 2026, 23:59", "quedan 1 d 8 h"], repartidor: R3, marcas: ["Entrega urgente"],
    pasos: [
      ["RECIBIDO_BODEGA", "2 dic 2026, 14:00", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "2 dic 2026, 15:10", BODEGA],
      ["ASIGNADO", "3 dic 2026, 09:20", COORDINADOR],
    ],
  },
  {
    n: 7, municipio: "Apartadó", bultos: 1, recibido: "1 dic 2026, 16:40", antiguedad: "1 d 22 h",
    plazo: ["alerta", "3 dic 2026, 23:59", "quedan 8 h"], repartidor: R2, marcas: ["PQR"],
    pasos: [
      ["RECIBIDO_BODEGA", "1 dic 2026, 16:40", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "1 dic 2026, 17:30", BODEGA],
      ["ASIGNADO", "3 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "3 dic 2026, 12:10", R2],
    ],
  },
  {
    n: 8, municipio: "Arboletes", bultos: 1, recibido: "29 nov 2026, 09:00", antiguedad: "4 d 6 h",
    plazo: ["error", "1 dic 2026, 23:59", "vencido hace 1 d 15 h"], repartidor: R3, marcas: ["SIN_COORDENADAS"],
    pasos: [
      ["RECIBIDO_BODEGA", "29 nov 2026, 09:00", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "29 nov 2026, 10:20", BODEGA],
      ["ASIGNADO", "30 nov 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "30 nov 2026, 08:10", R3],
      ["EN_RUTA", "30 nov 2026, 08:45", R3],
      ["CON_NOVEDAD", "30 nov 2026, 14:20", R3],
      ["DEVUELTO_BODEGA", "2 dic 2026, 17:00", BODEGA],
    ],
  },
  {
    n: 9, municipio: "San Pedro de Urabá", bultos: 1, recibido: "1 dic 2026, 10:00", antiguedad: "2 d 5 h",
    plazo: ["alerta", "3 dic 2026, 23:59", "quedan 8 h"], repartidor: R3, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "1 dic 2026, 10:00", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "1 dic 2026, 11:00", BODEGA],
      ["ASIGNADO", "2 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "2 dic 2026, 08:00", R3],
      ["EN_RUTA", "2 dic 2026, 08:35", R3],
      ["CON_NOVEDAD", "2 dic 2026, 13:50", R3],
    ],
  },
  {
    n: 10, municipio: "Carepa", bultos: 2, recibido: "2 dic 2026, 08:00", antiguedad: "1 d 7 h",
    plazo: ["ok", "4 dic 2026, 23:59", "quedan 1 d 8 h"], repartidor: R1, marcas: ["RAFAGA"],
    pasos: [
      ["RECIBIDO_BODEGA", "2 dic 2026, 08:00", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "2 dic 2026, 08:50", BODEGA],
      ["ASIGNADO", "3 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "3 dic 2026, 08:00", R1],
      ["EN_RUTA", "3 dic 2026, 08:40", R1],
    ],
  },
  {
    n: 11, municipio: "Turbo", bultos: 1, recibido: "30 nov 2026, 15:30", antiguedad: "2 d 23 h",
    plazo: ["error", "2 dic 2026, 23:59", "vencido hace 15 h"], repartidor: null, marcas: ["Entrega urgente", "PQR"],
    pasos: [
      ["RECIBIDO_BODEGA", "30 nov 2026, 15:30", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "30 nov 2026, 16:15", BODEGA],
    ],
  },
  {
    n: 12, municipio: "San Juan de Urabá", bultos: 1, recibido: "3 dic 2026, 08:15", antiguedad: "7 h",
    plazo: ["ok", "5 dic 2026, 23:59", "quedan 2 d 8 h"], repartidor: R2, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "3 dic 2026, 08:15", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "3 dic 2026, 09:00", BODEGA],
      ["ASIGNADO", "3 dic 2026, 09:40", COORDINADOR],
    ],
  },
  {
    n: 13, municipio: "Apartadó", bultos: 1, recibido: "28 nov 2026, 12:00", antiguedad: "5 d 3 h",
    plazo: ["error", "30 nov 2026, 23:59", "vencido hace 2 d 15 h"], repartidor: null, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "28 nov 2026, 12:00", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "28 nov 2026, 13:10", BODEGA],
      ["ASIGNADO", "29 nov 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "29 nov 2026, 08:00", R1],
      ["EN_RUTA", "29 nov 2026, 08:40", R1],
      ["CON_NOVEDAD", "29 nov 2026, 14:30", R1],
      ["DEVUELTO_BODEGA", "30 nov 2026, 16:00", BODEGA],
      ["EN_DEVOLUCION", "2 dic 2026, 10:00", COORDINADOR],
    ],
  },
  {
    n: 14, municipio: "Chigorodó", bultos: 1, recibido: "1 dic 2026, 13:25", antiguedad: "2 d 2 h",
    plazo: ["alerta", "3 dic 2026, 23:59", "quedan 8 h"], repartidor: R3, marcas: ["MISMO_PUNTO"],
    pasos: [
      ["RECIBIDO_BODEGA", "1 dic 2026, 13:25", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "1 dic 2026, 14:10", BODEGA],
      ["ASIGNADO", "3 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "3 dic 2026, 08:10", R3],
      ["EN_RUTA", "3 dic 2026, 08:55", R3],
    ],
  },
  {
    n: 15, municipio: "Apartadó", bultos: 1, recibido: "1 dic 2026, 09:00", antiguedad: "2 d 6 h",
    plazo: ["ok", "3 dic 2026, 23:59", "entregado con 1 d 3 h de margen"], repartidor: R1,
    marcas: ["OFFLINE_TARDIO", "WEB_SIN_APP"],
    pasos: [
      ["RECIBIDO_BODEGA", "1 dic 2026, 09:00", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "1 dic 2026, 09:50", BODEGA],
      ["ASIGNADO", "2 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "2 dic 2026, 08:00", R1],
      ["EN_RUTA", "2 dic 2026, 08:30", R1],
      ["ENTREGADO", "2 dic 2026, 20:30", SISTEMA],
    ],
  },
  {
    n: 16, municipio: "Carepa", bultos: 1, recibido: "2 dic 2026, 07:30", antiguedad: "1 d 8 h",
    plazo: ["ok", "4 dic 2026, 23:59", "entregado con 1 d 13 h de margen"], repartidor: R2, marcas: [],
    pasos: [
      ["RECIBIDO_BODEGA", "2 dic 2026, 07:30", SISTEMA],
      ["DISPONIBLE_ASIGNACION", "2 dic 2026, 08:20", BODEGA],
      ["ASIGNADO", "3 dic 2026, 07:30", COORDINADOR],
      ["EN_PODER_REPARTIDOR", "3 dic 2026, 08:00", R2],
      ["EN_RUTA", "3 dic 2026, 08:45", R2],
      ["ENTREGADO", "3 dic 2026, 10:10", SISTEMA],
    ],
  },
];

export const ENVIOS_IMILE: EnvioFalso[] = SEMILLAS.map(construir);

const ORDEN_PLAZO: Record<NivelPlazo, number> = { error: 0, alerta: 1, ok: 2 };

// Pendientes en el orden que entregaría la API: plazo más próximo primero (D-04; el navegador no ordena por plazo).
// Estable: dentro de un mismo nivel se conserva el orden de los datos.
export const PENDIENTES_IMILE: EnvioFalso[] = ENVIOS_IMILE.filter(
  (e) => e.grupo !== "entregados" && e.grupo !== "cerrados",
).sort((a, b) => ORDEN_PLAZO[a.semaforo.nivel] - ORDEN_PLAZO[b.semaforo.nivel]);

// Cifras ya calculadas como las entregaría la API; datos.test.ts comprueba que cuadran con ENVIOS_IMILE.
export const INDICADORES_IMILE: IndicadoresImile = {
  pendientes: 14,
  proximos_a_vencer: 4,
  vencidos: 4,
  multa_estimada_texto: "Sin tarifa de multa cargada",
};
