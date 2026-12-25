import type { components } from "@lucg/api-client";
import type { AvisoAsignacion, AvisoHoja, ResultadoAsignacion } from "./consultas";
import { ErrorApi, textoError } from "./errores";

type RetornoOut = components["schemas"]["RetornoOut"];
export type ResultadoRetorno = RetornoOut["resultado"];
export type MotivoSinDecision = NonNullable<RetornoOut["motivo_sin_decision"]>;

// Textos de vehículos y hojas de ruta (3.1): solo presentación de los códigos estables de la API (reglas 5 y 8). La
// API decide aptitud, avisos y resultados; un código nuevo cae al `detail` de la API o a un texto genérico.

/**
 * Motivos de aptitud del vehículo y del conductor (ADR-029). SOAT, RTM y licencia son requisitos legales, no sanciones:
 * vencidos o sin fecha no dejan poner el vehículo en la hoja; «por vencer» solo avisa.
 */
export const TEXTO_MOTIVO_APTITUD: Record<string, string> = {
  SOAT_VENCIDO: "SOAT vencido · Requisito legal",
  SOAT_SIN_FECHA: "SOAT sin fecha de vencimiento · Requisito legal",
  RTM_VENCIDO: "Revisión técnico-mecánica vencida · Requisito legal",
  RTM_SIN_FECHA: "Revisión técnico-mecánica sin fecha de vencimiento · Requisito legal",
  SOAT_POR_VENCER: "SOAT por vencer",
  RTM_POR_VENCER: "Revisión técnico-mecánica por vencer",
  LICENCIA_POR_VENCER: "Licencia de conducción por vencer",
  VEHICULO_INACTIVO: "Vehículo inactivo",
  CONDUCTOR_NO_AUTORIZADO: "El repartidor no está autorizado para conducir este vehículo",
  LICENCIA_AUSENTE: "El repartidor no tiene licencia de conducción registrada · Requisito legal",
  LICENCIA_VENCIDA: "Licencia de conducción vencida · Requisito legal",
  LICENCIA_CATEGORIA: "La categoría de la licencia no corresponde al vehículo · Requisito legal",
};

/** Avisos al asignar un bulto: no bloquean (D-10, D-11). */
export const TEXTO_AVISO_ASIGNACION: Record<AvisoAsignacion, string> = {
  ZONA_FUERA: "Zona fuera de las del repartidor",
  SIN_ZONA: "El envío no tiene zona",
  VENCIDO: "Envío vencido",
  VENCE_HOY: "El envío vence hoy",
  CAPACIDAD_SUPERADA: "Capacidad del vehículo superada",
  OTRA_HOJA: "Hay bultos de este envío en la hoja de otro repartidor",
};

/** Avisos de la cabecera de la hoja. */
export const TEXTO_AVISO_HOJA: Record<AvisoHoja, string> = {
  SOAT_POR_VENCER: "SOAT por vencer",
  RTM_POR_VENCER: "Revisión técnico-mecánica por vencer",
  LICENCIA_POR_VENCER: "Licencia de conducción por vencer",
  SIN_MUNICIPIOS: "El repartidor no tiene municipios asignados",
  ASIGNADOS_SIN_RECIBIR: "Bultos asignados que el repartidor aún no ha recibido",
};

/** Resultado de leer un código en la pantalla de asignar (no escribe nada). */
export const TEXTO_RESULTADO_ASIGNACION: Record<ResultadoAsignacion, string> = {
  ASIGNABLE: "Bulto listo para asignar",
  EN_ESTA_HOJA: "El bulto ya está en esta hoja.",
  EN_OTRA_HOJA: "El bulto está asignado en la hoja de otro repartidor.",
  RETENIDO: "El bulto está retenido en bodega: libéralo antes de asignarlo.",
  NO_ASIGNABLE: "El bulto no se puede asignar en su estado actual.",
  AMBIGUO: "El código corresponde a varios bultos.",
  LEER_CODIGO_BULTO: "El envío tiene varios bultos: lee el código del bulto.",
  NO_ENCONTRADO: "No encontramos ningún bulto con ese código.",
  AGOTADO: "Todos los bultos de este envío ya están en esta hoja.",
  INTENTOS_AGOTADOS: "Intentos agotados: el coordinador debe decidir en «Novedades» antes de asignarlo.",
  EN_PODER_REPARTIDOR: "El bulto sigue en poder del repartidor: primero escanea su retorno a bodega.",
  POR_DEVOLVER:
    "El envío está por devolver: no se asigna a una hoja de ruta. Si hay que entregarlo, el coordinador cancela la devolución.",
};

/** INTENTOS_AGOTADOS con las cifras de la API (D-06): bloquea la asignación, distinto de AGOTADO de 3.1. */
export function textoIntentosAgotados(usados: number, maximo: number): string {
  return `Intentos agotados (${usados} de ${maximo}): el coordinador debe decidir en «Novedades».`;
}

/**
 * Resultado de escanear un bulto que vuelve en el cierre (3.4, D-09). RETORNADO depende de lo que decidió la API
 * (`textoRetornado`); los demás son rechazos sin escritura.
 */
export const TEXTO_RESULTADO_RETORNO: Record<Exclude<ResultadoRetorno, "RETORNADO">, string> = {
  YA_RETORNADO: "Ya retornado: el bulto ya volvió a bodega en esta hoja.",
  DE_OTRA_HOJA: "De otra hoja: el bulto no pertenece a esta hoja de ruta.",
  ENTREGADO: "Entregado: el bulto figura entregado y no se retorna.",
  NO_RETORNABLE: "No se puede retornar: el bulto no admite retorno en su estado actual.",
  AMBIGUO: "Ambiguo: el código corresponde a varios bultos. Lea el rótulo de la caja.",
  LEER_CODIGO_BULTO: "El envío tiene varios bultos: lee el código del bulto.",
  NO_ENCONTRADO: "No encontramos ningún bulto con ese código.",
};

/** Por qué el retorno no quedó disponible para otra hoja (D-16): lo decide la API. */
const TEXTO_SIN_DECISION: Record<MotivoSinDecision, string> = {
  AGOTADO: "Retornado · intentos agotados: espera al coordinador",
  DANO: "Retornado · bulto dañado: espera al coordinador",
  SIN_ZONA: "Retornado · el envío no tiene zona: espera al coordinador",
  POR_DEVOLVER: "Retornado · el envío está por devolver: espera su lote de devolución",
  DEVUELTO_EN_PARTE: "Retornado · otra parte del envío ya se devuelve: espera al coordinador",
};

/** Texto de un RETORNADO según la decisión automática que tomó (o no) la API. */
export function textoRetornado(decisionAutomatica: boolean, motivo: MotivoSinDecision | null | undefined): string {
  if (decisionAutomatica) return "Retornado · disponible para la próxima hoja";
  return motivo ? TEXTO_SIN_DECISION[motivo] : "Retornado · espera al coordinador";
}

/** Textos del cierre de la hoja (D-11..D-14). */
export const TEXTOS_CIERRE = {
  instruccionTelefono: "Pide al repartidor que abra la app con señal antes de escanear lo que vuelve.",
  telefonoSinSubir: (n: number, hora: string) =>
    `El teléfono reportó ${n === 1 ? "1 registro" : `${n} registros`} sin subir a las ${hora}.`,
  sinSincronizar: (hora: string) => `Sin sincronizar desde ${hora}.`,
  telefonoNunca: "El teléfono del repartidor aún no ha sincronizado.",
  faltanPorResolver: (n: number) => (n === 1 ? "Falta 1 bulto por resolver." : `Faltan ${n} bultos por resolver.`),
  seDesasignan: "Se desasignan al registrar el regreso",
  regresoRegistrado: "Regreso registrado. La hoja quedó cerrada.",
} as const;

/**
 * Teléfono del repartidor en la consola (3.2, D-02). Textos neutros (PR-11): revocar un teléfono es una tarea
 * operativa (cambio o pérdida del equipo), no una sanción.
 */
export const TEXTOS_TELEFONO = {
  columna: "Teléfono",
  sinTelefono: "Sin teléfono",
  telefonoSinModelo: "Teléfono",
  desde: (fecha: string) => `desde ${fecha}`,
  ultimaSincronizacion: (hora: string) => `Última sincronización ${hora}`,
  instalada: "Instalada",
  errorCarga: "No se pudo cargar el teléfono",
  revocar: "Revocar teléfono",
  tituloDialogo: "Revocar teléfono",
  descripcionDialogo: "El teléfono no podrá registrar nada nuevo. Lo que ya tenga sin subir se recibirá.",
  etiquetaMotivo: "Motivo",
  ayudaMotivo: "Queda en la auditoría.",
  confirmar: "Revocar",
  exito: "Teléfono revocado",
  falloRevocar: "No se pudo revocar el teléfono. Inténtalo de nuevo.",
  sinTelefonoActivo: "El repartidor ya no tiene un teléfono activo. Revisa la lista.",
} as const;

/** Rechazos de la API de vehículos y hojas por su código estable (`title`). */
const TEXTO_ERROR: Record<string, string> = {
  SIN_TELEFONO_ACTIVO: TEXTOS_TELEFONO.sinTelefonoActivo,
  HOJA_NO_ENCONTRADA: "No encontramos esa hoja de ruta.",
  HOJA_YA_EXISTE: "El repartidor ya tiene una hoja de ruta para esa fecha.",
  FECHA_INVALIDA: "La fecha de la hoja debe estar entre hoy y los próximos 7 días.",
  REPARTIDOR_SIN_USUARIO: "El repartidor debe estar activo y tener un usuario activo.",
  SIN_VEHICULO_POR_DEFECTO: "El repartidor no tiene vehículo por defecto: elige uno.",
  VEHICULO_NO_APTO: "El vehículo o el conductor no cumplen los requisitos legales en la fecha de la hoja.",
  HOJA_NO_ABIERTA: "La hoja de ruta ya no está abierta.",
  SALIDA_YA_REGISTRADA: "La salida de esta hoja ya está registrada.",
  SALIDA_SIN_BULTOS: "El repartidor no ha recibido ningún bulto de esta hoja.",
  YA_ASIGNADO: "El bulto ya está asignado en otra hoja de ruta.",
  HOJA_INVALIDA: "La hoja de ruta no corresponde a este bulto.",
  HOJA_CERRADA: "La hoja de ruta está cerrada: no admite más bultos.",
  ZONA_REQUERIDA: "El envío no tiene zona: corrija la zona antes de desasignarlo.",
  TRANSICION_INVALIDA: "Ya lo tiene el repartidor: vuelve a bodega con el retorno.",
  PLACA_DUPLICADA: "Ya existe un vehículo con esa placa.",
  POR_DEFECTO_DUPLICADO: "El repartidor ya tiene otro vehículo por defecto.",
  BULTO_NO_ENCONTRADO: "No encontramos ese bulto.",
  CIERRE_CON_PENDIENTES: "La hoja tiene bultos sin resolver: retórnelos o confirme el faltante.",
  KM_REGRESO_INVALIDO: "El kilometraje del regreso no puede ser menor que el de la salida.",
  HOJA_NO_EN_CURSO: "La hoja de ruta no está en curso.",
  NO_ES_DE_ESTA_HOJA: "El bulto no está en esta hoja de ruta.",
  // 409 del ASIGNADO (CR-02): el mismo texto que el resultado de la lectura.
  EN_PODER_REPARTIDOR: TEXTO_RESULTADO_ASIGNACION.EN_PODER_REPARTIDOR,
  // 409 del ASIGNADO y del movimiento (D-01 de 4.1).
  POR_DEVOLVER: TEXTO_RESULTADO_ASIGNACION.POR_DEVOLVER,
  IDEMPOTENCY_KEY_REUTILIZADA:
    "Un intento anterior con otros datos pudo quedar guardado. Cierra el diálogo y revisa la lista antes de repetirlo.",
};

const TEXTO_GENERICO = "Código no reconocido";

const TODOS: Record<string, string> = {
  ...TEXTO_AVISO_HOJA,
  ...TEXTO_MOTIVO_APTITUD,
  ...TEXTO_AVISO_ASIGNACION,
  ...TEXTO_RESULTADO_ASIGNACION,
  ...TEXTO_ERROR,
};

/** Texto de cualquier código de rutas o vehículos (motivo, aviso, resultado o error); uno desconocido da el genérico. */
export function textoRuta(codigo: string): string {
  return TODOS[codigo] ?? TEXTO_GENERICO;
}

/**
 * Texto de un rechazo de vehículos u hojas por su código; sin código conocido, el `detail` de la API o `porDefecto`.
 * VEHICULO_NO_APTO agrega los motivos que manda la API en `extra.motivos`.
 */
export function textoErrorRutas(e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi) {
    const texto = TEXTO_ERROR[e.message];
    const motivos = e.extra?.motivos;
    if (texto && e.message === "VEHICULO_NO_APTO" && Array.isArray(motivos) && motivos.length > 0) {
      return `${texto} ${motivos.map((m) => textoRuta(String(m))).join("; ")}.`;
    }
    if (texto) return texto;
  }
  return textoError(e, porDefecto);
}
