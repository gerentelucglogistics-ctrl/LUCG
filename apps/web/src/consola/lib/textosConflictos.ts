import type { components } from "@lucg/api-client";
import type { AccionConflicto, EstadoConflicto } from "./consultas";
import { ErrorApi, textoError } from "./errores";

// Textos de la bandeja de conflictos (3.5, ADR-034, D-04, D-05). Solo presentación de los códigos estables de la API
// (reglas 5 y 8): qué acciones proceden, los avisos por bulto y el aviso de recaudo los decide la API.

type CodigoAviso = components["schemas"]["AvisoBultoOut"]["codigo"];

export const TEXTOS_CONFLICTOS = {
  titulo: "Conflictos",
  descripcion: "Lo que el repartidor hizo en la calle y el sistema no aceptó al subir. Decide si se aplica o se descarta.",
  etiquetaTabla: "Conflictos",
  queCargar: "los conflictos",
  vacioTitulo: "No hay conflictos abiertos.",
  vacioInstruccion: "Cuando el sistema no acepte algo que subió un repartidor, aparece aquí.",
  vacioFiltrosTitulo: "Ningún conflicto coincide",
  vacioFiltrosInstruccion: "Cambia o limpia los filtros.",
  filtroEstado: "Estado",
  limpiar: "Limpiar filtros",
  vacio: "—",
  motivoDesconocido: "El sistema no aceptó lo que subió el teléfono.",
  columnas: {
    guia: "Guía",
    tipo: "Qué hizo",
    motivo: "Por qué no se aceptó",
    repartidor: "Repartidor",
    hora: "Hora en el teléfono",
    recibido: "Recibido",
    veces: "Veces",
    estado: "Estado",
    acciones: "Acciones",
  },
  estados: {
    ABIERTO: "Abierto",
    APLICADO: "Aplicado",
    DESCARTADO: "Descartado",
  } satisfies Record<EstadoConflicto, string>,
  acciones: {
    APLICAR: "Aplicar",
    DESCARTAR: "Descartar",
  } satisfies Record<AccionConflicto, string>,
  exito: {
    APLICAR: (guia: string) => `Se aplicó la entrega del envío ${guia}.`,
    DESCARTAR: (guia: string) => `Se descartó el conflicto del envío ${guia}.`,
  } satisfies Record<AccionConflicto, (guia: string) => string>,
  dialogos: {
    aplicarDescripcion: (guia: string) =>
      `La entrega del envío ${guia} queda registrada como corrección, con la hora del teléfono.`,
    descartarDescripcion: (guia: string) => `Lo que subió el teléfono para el envío ${guia} no cambia el envío.`,
    motivo: "Motivo",
    motivoAyuda: "Queda en la historia del envío. Máximo 500 caracteres.",
    motivoFalta: "Escribe el motivo.",
  },
  /** Contador de la hoja y del envío (plan 12): singular y plural escritos completos. */
  conflictosAbiertos: (n: number) => (n === 1 ? "1 conflicto" : `${n} conflictos`),
  /** Fotos que el teléfono aún no sube (detalle, plan 11). */
  fotosFaltantes: (n: number) => (n === 1 ? "Falta 1 foto por subir" : `Faltan ${n} fotos por subir`),
  /** Detalle de un conflicto (plan 11): lo que reportó el teléfono, tal como lo da la API. */
  detalle: {
    titulo: (guia: string) => `Conflicto del envío ${guia}`,
    volver: "Volver a conflictos",
    verDetalle: "Ver detalle",
    queCargar: "el conflicto",
    reportado: "Lo que reportó el teléfono",
    bultos: "Bultos",
    avisos: "Para tener en cuenta",
    resolucion: "Resolución",
    receptor: "Recibió",
    documento: "Documento",
    causa: "Causa",
    nota: "Nota",
    fechaAcordada: "Fecha acordada",
    recaudo: "Cobro reportado",
    observaciones: "Observaciones",
    dispositivo: "Teléfono",
    resueltoPor: "Resolvió",
    resueltoEn: "Resuelto",
    motivoResolucion: "Motivo",
    verMapa: "Ver punto en el mapa",
    sinCoordenadas: "Sin coordenadas",
    precisionBaja: (m: number | null | undefined) => (m != null ? `Precisión baja (± ${m} m)` : "Precisión baja"),
    verFoto: (n: number) => `Ver foto ${n}`,
    verFirma: (n: number, total: number) => (total === 1 ? "Ver firma" : `Ver firma ${n}`),
  },
  sinRed: "Resolver conflictos necesita conexión.",
  falloGenerico: "No pudimos registrar la decisión. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** Tipo del ítem que subió el teléfono (`ConflictoOut.tipo`); un tipo nuevo se muestra tal cual. */
const TIPOS: Record<string, string> = {
  ENTREGA: "Entrega",
  NOVEDAD: "Novedad",
  REPROGRAMADO: "Reprogramación",
  RUTA_INICIADA: "Inicio de ruta",
  CUSTODIA_REPARTIDOR: "Recogida en bodega",
};

export function textoTipoConflicto(tipo: string): string {
  return TIPOS[tipo] ?? tipo;
}

/** Motivos NEGOCIO de ADR-034 §1 en palabras simples; los demás usan `motivoDesconocido`. */
const MOTIVOS: Record<string, string> = {
  SIN_HOJA: "El paquete no estaba en ninguna hoja de ruta.",
  NO_EN_TU_HOJA: "El paquete ya no estaba en la hoja de este repartidor.",
  LO_TIENE_OTRO: "El paquete lo tenía otro repartidor.",
  TELEFONO_DESACTIVADO: "El teléfono estaba desactivado.",
  HOJA_INVALIDA: "La hoja de ruta no existe o no se puede usar.",
  HOJA_DE_OTRO_REPARTIDOR: "La hoja de ruta es de otro repartidor.",
  HOJA_CERRADA: "La hoja de ruta ya estaba cerrada.",
  HOJA_SIN_SALIDA: "Bodega no registró la salida de la hoja de ruta.",
  NO_LO_TIENES: "El sistema no tenía el paquete en poder de este repartidor.",
  CUSTODIO_INVALIDO: "El repartidor estaba inactivo.",
  TRANSICION_INVALIDA: "El paquete cambió de estado antes de subir esto.",
  YA_ENTREGADO: "El paquete ya estaba entregado.",
  YA_EN_BODEGA: "El paquete ya estaba de vuelta en bodega.",
  RECEPTOR_NO_PERMITIDO: "El contrato no permite entregar a esa persona.",
  FIRMA_DELEGADA_NO_PERMITIDA: "El contrato no permite que otra persona firme.",
  EVIDENCIA_REQUERIDA: "Faltaron fotos o firma que pide el contrato.",
  RECAUDO_REQUERIDO: "Faltó registrar el cobro contra entrega.",
  RECAUDO_DISTINTO: "El valor cobrado no coincide con el del envío.",
  RECAUDO_YA_COBRADO: "El cobro de este envío ya estaba registrado.",
  RECAUDO_NO_PERMITIDO: "Este envío no lleva cobro contra entrega.",
  CAUSA_INVALIDA: "La causa de la novedad no existe o ya no se usa.",
  NOTA_REQUERIDA: "Esa causa de novedad pide una nota.",
  FECHA_ACORDADA_INVALIDA: "La fecha acordada no es válida.",
  FECHA_FUERA_DE_VENTANA: "La fecha acordada queda fuera de la ventana de intentos.",
  REGLAS_CONTRATO_INVALIDAS: "Las reglas del contrato están mal configuradas.",
};

export function textoMotivoConflicto(codigo: string): string {
  return MOTIVOS[codigo] ?? TEXTOS_CONFLICTOS.motivoDesconocido;
}

/**
 * Aviso de un bulto (`AvisoBultoOut.codigo`); lo calcula la API. Los cinco primeros dicen cómo cambió el bulto desde el
 * rechazo; SIN_RELACION y TELEFONO_REVOCADO (WR-05) son informativos y no bloquean Aplicar ni Descartar.
 */
const AVISOS: Record<CodigoAviso, (bulto: string) => string> = {
  YA_ENTREGADO: (bulto) => `El bulto ${bulto} ya está entregado: no se vuelve a entregar.`,
  TERMINAL: (bulto) => `El bulto ${bulto} ya terminó su recorrido.`,
  EN_BODEGA: (bulto) => `El bulto ${bulto} ya volvió a bodega.`,
  OTRA_HOJA: (bulto) => `El bulto ${bulto} está ahora en otra hoja de ruta.`,
  EN_DEVOLUCION: (bulto) => `El bulto ${bulto} está en un lote de devolución.`,
  SIN_RELACION: (bulto) => `Este repartidor no tenía el bulto ${bulto} asignado.`,
  TELEFONO_REVOCADO: () => "El teléfono estaba desactivado cuando se reportó.",
};

export function textoAvisoBulto(codigo: string, bulto: string): string {
  return AVISOS[codigo as CodigoAviso]?.(bulto) ?? `El bulto ${bulto} cambió de estado.`;
}

/**
 * Avisos por bulto (del detalle o de la respuesta de la resolución) con el código mostrado de cada bulto, si el conflicto
 * lo trae; si no, el identificador.
 */
export function textosAvisosBultos(
  avisos: readonly { bulto_id: string; codigo: string }[],
  bultos: readonly { bulto_id: string; codigo_mostrado: string }[] = [],
): string[] {
  const codigo = new Map(bultos.map((b) => [b.bulto_id, b.codigo_mostrado]));
  return avisos.map((a) => textoAvisoBulto(a.codigo, codigo.get(a.bulto_id) ?? a.bulto_id));
}

/** Rechazos de `POST /conflictos/{id}/resolucion` y del detalle por su código estable (`title`). */
const TEXTO_ERROR: Record<string, string> = {
  CONFLICTO_RESUELTO: "Este conflicto ya fue resuelto. Revisa la bandeja.",
  NO_APLICABLE: "Solo una entrega se puede aplicar. Este conflicto solo se puede descartar.",
  NADA_QUE_APLICAR: "Todos los bultos ya están entregados: no hay nada que aplicar. Descarta el conflicto.",
  CONFLICTO_NO_ENCONTRADO: "No encontramos ese conflicto.",
  IDEMPOTENCY_KEY_REUTILIZADA:
    "Un intento anterior con otros datos pudo quedar guardado. Cierra el diálogo y revisa la bandeja antes de repetirlo.",
};

/** Texto de un rechazo; sin código conocido, el `detail` de la API o `porDefecto`. */
export function textoErrorConflictos(e: unknown, porDefecto: string = TEXTOS_CONFLICTOS.falloGenerico): string {
  if (e instanceof ErrorApi && TEXTO_ERROR[e.message]) return TEXTO_ERROR[e.message]!;
  return textoError(e, porDefecto);
}
