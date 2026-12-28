import type { components } from "@lucg/api-client";
import { fechaCorta, fechaHoraCorta } from "./formato";
import { textoEstadoOperativo } from "./textosBodega";
import { textoRechazo, textoTotal, type TotalReporte } from "./textosReportes";

// Textos del cruce diario (4.4; UI-SPEC, superficies 1 a 3 y «Copywriting Contract»). Solo presentación de los códigos
// estables de la API (reglas 5 y 8): resultados, efectos, cifras y acciones los decide la API. Los mapas van tipados con los
// códigos de la API: un código nuevo rompe el tipo; uno que llegue sin estar (API más nueva) se muestra tal cual.

type Esquemas = components["schemas"];
export type ResultadoCruce = Esquemas["Resultado"];
export type EfectoCruce = Esquemas["Efecto"];
export type SituacionCruce = Esquemas["SituacionCruce"];
export type ConceptoCruce = Esquemas["Concepto"];
export type DetalleDiaCruce = Esquemas["DetalleDiaOut"];
export type DiferenciaCruce = Esquemas["DiferenciaOut"];
export type AvisoAvanceCruce = Esquemas["AvisoAvanceOut"];
export type EntradaHistorialCruce = Esquemas["EntradaHistorialOut"];
type ValorCruce = Esquemas["ValorCruceOut"];
type TonoAviso = "ok" | "alerta" | "error" | "info";

const diferencias = (n: number) => (n === 1 ? "1 diferencia" : `${n} diferencias`);

export const TEXTOS_CRUCE = {
  titulo: "Cruce diario",
  descripcion:
    "Compara cada día los archivos de IMILE con lo que registraron la plataforma, bodega y los repartidores.",
  diasTitulo: "Días",
  etiquetaTabla: "Días del cruce",
  queCargar: "los días",
  columnas: {
    dia: "Día",
    resultado: "Resultado",
    efecto: "Días seguidos",
    diferencias: "Diferencias",
    sinCausa: "Sin causa",
    sinHoja: "Entregas sin hoja de ruta",
    medido: "Medido el",
  },
  filtroResultado: "Resultado",
  todos: "Todos",
  limpiar: "Limpiar filtro",
  cambioDespues: "Cambió después",
  vacioTitulo: "Aún no hay días para cruzar",
  vacioInstruccion: "Carga los archivos de llegada y de entregas de IMILE.",
  cargar: "Cargar archivo",
  vacioFiltroTitulo: "Ningún día coincide",
  vacioFiltroInstruccion: "Cambia o limpia el filtro.",
};

/** Nombre y color del punto; el texto va en `ink`. */
type Estado = { texto: string; punto: string };
const RESULTADO_DESCONOCIDO: Estado = { texto: "Resultado desconocido", punto: "bg-muted" };

const RESULTADO: Record<ResultadoCruce, (diferencias: number | null) => Estado> = {
  SIN_DIFERENCIAS: () => ({ texto: "Sin diferencias", punto: "bg-estado-ok" }),
  EXPLICADO: (n) => ({
    texto: n === 1 ? "Diferencia explicada (1)" : `Diferencias explicadas (${n})`,
    punto: "bg-estado-ok",
  }),
  POR_EXPLICAR: (n) => ({ texto: `Por explicar (${n})`, punto: "bg-estado-alerta" }),
  ERROR_PLATAFORMA: () => ({ texto: "Error de la plataforma", punto: "bg-estado-error" }),
  EN_ESPERA: () => ({ texto: "Faltan archivos de IMILE", punto: "bg-estado-info" }),
  SIN_MOVIMIENTO: () => ({ texto: "Sin movimiento", punto: "bg-muted" }),
};

const FALTA_RECONTEO = "Falta el reconteo";

/** `faltaReconteo`: el día espera con los archivos ya cargados (la UI-SPEC no traía este caso). */
export function resultadoCruce(codigo: ResultadoCruce, cantidad: number | null, faltaReconteo = false): Estado {
  if (codigo === "EN_ESPERA" && faltaReconteo) return { texto: FALTA_RECONTEO, punto: "bg-estado-info" };
  return RESULTADO[codigo]?.(cantidad) ?? RESULTADO_DESCONOCIDO;
}

/** El resultado sin contador: opciones del filtro y entradas del historial. */
export const FILTRO_RESULTADO: Record<ResultadoCruce, string> = {
  SIN_DIFERENCIAS: "Sin diferencias",
  EXPLICADO: "Diferencias explicadas",
  POR_EXPLICAR: "Por explicar",
  ERROR_PLATAFORMA: "Error de la plataforma",
  EN_ESPERA: "Faltan archivos de IMILE",
  SIN_MOVIMIENTO: "Sin movimiento",
};

const EFECTO: Record<EfectoCruce, string> = {
  ANTES_DEL_INICIO: "Antes del inicio",
  NO_SUMA: "No suma",
  REINICIA: "Vuelve a empezar",
  DETIENE: "Detiene el avance",
  POR_DEFINIR: "Por definir",
  SUMA: "Día",
};

/** Columna «Días seguidos»; el número solo llega con SUMA. */
export function efectoDia(codigo: EfectoCruce, numero: number | null): string {
  const texto = EFECTO[codigo] ?? codigo;
  return codigo === "SUMA" ? `${texto} ${numero}` : texto;
}

// --- Avance de los diez días (superficie 1) ---

export const TEXTOS_AVANCE = {
  titulo: "Diez días seguidos",
  queCargar: "el avance",
  sinInicio: "Los diez días aún no empiezan. Empiezan cuando todos los repartidores usan la app.",
  cifra: (numero: number, meta: number) => `${numero} de ${meta}`,
  etiqueta: (numero: number, meta: number) => `Avance: ${numero} de ${meta} días`,
  casilla: (numero: number, dia: string) => `Día ${numero}, ${fechaCorta(dia)}, completo`,
  pendiente: (numero: number) => `Día ${numero}, pendiente`,
  inicio: (dia: string) => `Inicio: ${fechaCorta(dia)}`,
  reinicio: (r: Esquemas["ReinicioOut"]) =>
    `Volvió a empezar el ${fechaCorta(r.vuelve_a_empezar)}. El error de la plataforma del ${fechaCorta(r.error)} se corrigió el ${fechaCorta(r.corregido_el)}.`,
  completos: (dia: string) => `Diez días seguidos completos el ${fechaCorta(dia)}.`,
  hoy: (numero: number) => `Días seguidos hoy: ${numero}`,
  verDia: "Ver el día",
  nombreVerDia: (dia: string) => `Ver el día ${fechaCorta(dia)}`,
};

/** El único aviso del avance: el día con problema más antiguo. */
export function avisoAvance({ tipo, dia, cantidad, falta_reconteo }: AvisoAvanceCruce): { tipo: TonoAviso; texto: string } {
  const fecha = fechaCorta(dia);
  if (tipo === "POR_EXPLICAR") {
    const n = cantidad ?? 0;
    const explicar = n === 1 ? "explicarla" : "explicarlas";
    return {
      tipo: "alerta",
      texto: `El ${fecha} tiene ${diferencias(n)} sin causa. Los días no avanzan hasta ${explicar}.`,
    };
  }
  if (tipo === "ERROR_PLATAFORMA") {
    return {
      tipo: "error",
      texto: `Hay un error de la plataforma sin corregir, del ${fecha}. Los días vuelven a empezar cuando se corrija.`,
    };
  }
  if (tipo === "EN_ESPERA") {
    if (falta_reconteo) {
      return { tipo: "info", texto: `Falta el reconteo del ${fecha}. El avance puede cambiar cuando se haga.` };
    }
    return { tipo: "info", texto: `Faltan archivos de IMILE del ${fecha}. El avance puede cambiar cuando se carguen.` };
  }
  return { tipo: "info", texto: `${fecha}: ${tipo}` };
}

// --- Cruce de un día (superficie 2) ---

export const TEXTOS_DIA_CRUCE = {
  volver: "Volver al cruce diario",
  titulo: (dia: string) => `Cruce del ${fechaCorta(dia)}`,
  queCargar: "el cruce",
  noEncontrado: "No encontramos el cruce de ese día.",
  medido: (hora: string) => `Medido el ${fechaHoraCorta(hora)}`,
  midiendo: "Estamos midiendo este día. La página se actualiza sola.",
  cargar: "Cargar archivo",
  archivos: {
    titulo: "Archivos de IMILE",
    LLEGADA: "Archivo de llegada",
    ENTREGAS: "Archivo de entregas",
    cargado: (hora: string) => `Cargado el ${fechaHoraCorta(hora)}`,
    verImportacion: "Ver importación",
    sinCargar: "Sin cargar",
  },
  comparacion: {
    titulo: "Comparación del día",
    columnas: {
      concepto: "Qué se compara",
      archivo: "Archivos de IMILE",
      plataforma: "Plataforma",
      propios: "Bodega y repartidores",
      diferencias: "Diferencias",
    },
    subtitulos: { archivo: "leídos aparte", propios: "lecturas y entregas en la app" },
    nota: "Los archivos se leen de nuevo desde el original, sin pasar por la importación. Un número menor en «Bodega y repartidores» no siempre es una diferencia: puede ser de quienes aún no usan la app.",
  },
  diferencias: {
    titulo: (n: number) => `Diferencias (${n})`,
    etiquetaTabla: "Diferencias del cruce",
    queCargar: "las diferencias",
    filtroSituacion: "Situación",
    filtroCausa: "Causa",
    todas: "Todas",
    causas: { SIN_CAUSA: "Sin causa", CON_CAUSA: "Con causa" } satisfies Record<Esquemas["FiltroCausa"], string>,
    limpiar: "Limpiar filtros",
    columnas: {
      guia: "Guía",
      situacion: "Situación",
      archivo: "Archivo de IMILE",
      plataforma: "Plataforma",
      causa: "Causa",
      acciones: "Acciones",
    },
    sinCausa: "Sin causa",
    anotar: "Anotar causa",
    nombreAnotar: (guia: string) => `Anotar causa a la guía ${guia}`,
    anotarVarias: (n: number) => `Anotar causa a las ${n}`,
    corregir: "Corregir causa",
    nombreCorregir: (guia: string) => `Corregir causa de la guía ${guia}`,
    marcarCorregido: "Marcar error corregido",
    vacioTitulo: "Ninguna diferencia coincide",
    vacioInstruccion: "Cambia o limpia los filtros.",
  },
  sinHoja: { titulo: "Entregas sin hoja de ruta", verPorRepartidor: "Ver por repartidor" },
  historial: "Historial del día",
};

export function lineaEntregasSinHoja(n: number): string {
  return n === 1
    ? "1 entrega llegó en el archivo de IMILE sin recepción en la app. No es una diferencia."
    : `${n} entregas llegaron en el archivo de IMILE sin recepción en la app. No son diferencias.`;
}

export function lineaReconteo({ estado, diferencias: n }: Esquemas["ReconteoDiaOut"]): string {
  const texto: Record<Esquemas["EstadoReconteo"], string> = {
    COINCIDE: "coincide",
    CON_DIFERENCIAS: diferencias(n),
    PENDIENTE: "pendiente",
  };
  return `Reconteo desde los eventos: ${texto[estado] ?? estado}.`;
}

const FALTA: Record<Esquemas["TipoArchivoCruce"], string> = { LLEGADA: "llegada", ENTREGAS: "entregas" };

/** El aviso bajo el título del día. `cargar`: ofrece el enlace «Cargar archivo». */
export function avisoDelDia(d: DetalleDiaCruce): { tipo: TonoAviso; texto: string; cargar: boolean } {
  const aviso = (tipo: TonoAviso, texto: string, cargar = false) => ({ tipo, texto, cargar });
  const { error_plataforma: error } = d;
  // Sin corregir manda aunque la diferencia ya no salga (ADR-038 §6): el día sigue sin sumar.
  if (error && !error.corregido_en && d.resultado !== "EN_ESPERA") {
    return aviso("error", "Hay un error de la plataforma sin corregir. Los días vuelven a empezar cuando se corrija.");
  }
  switch (d.resultado) {
    case "SIN_DIFERENCIAS":
      return aviso("ok", "Todo coincide.");
    case "EXPLICADO": {
      const causa = d.diferencias === 1 ? "La diferencia tiene causa." : "Todas las diferencias tienen causa.";
      return aviso("ok", d.efecto === "SUMA" ? `${causa} El día suma.` : causa);
    }
    case "POR_EXPLICAR":
      return aviso(
        "alerta",
        d.sin_causa === 1 ? "Falta 1 diferencia por explicar." : `Faltan ${d.sin_causa} diferencias por explicar.`,
      );
    case "ERROR_PLATAFORMA": {
      const corregido = d.error_plataforma?.corregido_en;
      return corregido
        ? aviso(
            "info",
            `El error de la plataforma se corrigió el ${fechaHoraCorta(corregido)}. Los días volvieron a empezar.`,
          )
        : aviso("error", "Hay un error de la plataforma sin corregir. Los días vuelven a empezar cuando se corrija.");
    }
    case "EN_ESPERA": {
      // Sin archivos por cargar, lo que detiene el día es el reconteo (la UI-SPEC no traía este caso).
      if (d.faltan.length === 0) return aviso("info", "Los archivos de IMILE ya están. Falta el reconteo del día.");
      const cuales = d.faltan.map((f) => FALTA[f] ?? f).join(" y ");
      return aviso("info", `Falta el archivo de ${cuales} de IMILE. El día se mide cuando se cargue.`, true);
    }
    case "SIN_MOVIMIENTO":
      return aviso("info", "Ese día no hubo operación. No suma ni interrumpe los días seguidos.");
    default:
      return aviso("info", d.resultado);
  }
}

const SITUACION: Record<SituacionCruce, string> = {
  ARCHIVO_SIN_PLATAFORMA: "Está en el archivo y no en la plataforma",
  PLATAFORMA_SIN_ARCHIVO: "Está en la plataforma y no en el archivo",
  IMILE_ENTREGADA_PLATAFORMA_NO: "IMILE la da por entregada y la plataforma no",
  APP_SIN_ARCHIVO: "Entregada en la app y sin entrega en el archivo",
  VISTO_SIN_ARCHIVO: "Vista en bodega y sin llegada en el archivo",
  FECHA_DISTINTA: "La fecha no coincide",
  PENDIENTE_DISTINTO: "El pendiente no coincide",
  RECONTEO_NO_COINCIDE: "El reconteo no coincide",
  FILA_ILEGIBLE: "Una fila del archivo no se pudo leer",
  HISTORIA_ILEGIBLE: "No se pudo leer su historia",
};

export function textoSituacionCruce(codigo: SituacionCruce): string {
  return SITUACION[codigo] ?? codigo;
}

const CONCEPTO: Record<ConceptoCruce, string> = {
  LLEGADAS: "Llegadas",
  ENTREGAS: "Entregas",
  PENDIENTES: "Pendientes al cierre",
  RECONTEO: "Reconteo",
  ARCHIVO: "Archivo",
};

export function textoConcepto(codigo: ConceptoCruce): string {
  return CONCEPTO[codigo] ?? codigo;
}

const MOTIVO_FILA: Record<string, string> = { GUIA_ILEGIBLE: "guía ilegible", HORA_ILEGIBLE: "hora ilegible" };
const LADO: Record<string, string> = { SOLO_REPORTE: "solo en el reporte", SOLO_RECONTEO: "solo en el reconteo" };
const VERBO_ARCHIVO: Partial<Record<ConceptoCruce, string>> = { LLEGADAS: "Llegó", ENTREGAS: "Entregado" };
const pendiente = (si: boolean) => (si ? "Pendiente" : "No pendiente");
const unir = (...partes: (string | null | undefined)[]) => partes.filter(Boolean).join(" · ");

function lineaArchivo(v: ValorCruce, concepto: ConceptoCruce): string {
  if (v.fila != null) return `Fila ${v.fila}: ${MOTIVO_FILA[v.motivo ?? ""] ?? v.motivo}`;
  if (v.pendiente != null) return pendiente(v.pendiente);
  return unir(VERBO_ARCHIVO[concepto], v.hora && fechaHoraCorta(v.hora));
}

function lineaPlataforma(v: ValorCruce): string {
  if (v.total != null || v.situacion != null) {
    if (v.situacion === "NO_DERIVABLE") return "El reporte no pudo leer el envío";
    // `textoTotal` da «—» con un total que la consola no conoce: aquí se muestra el código.
    const total = textoTotal(v.total as TotalReporte);
    return `${total === "—" ? v.total : total}: ${LADO[v.situacion ?? ""] ?? v.situacion}`;
  }
  if (v.error != null) return v.error;
  return unir(
    v.pendiente == null ? null : pendiente(v.pendiente),
    v.estado && textoEstadoOperativo(v.estado),
    v.hora && fechaHoraCorta(v.hora),
  );
}

/** Una línea por valor. Sin valores: «No está», o «—» si la situación no compara esa fuente. */
export function lineasArchivo({ archivo, concepto, situacion }: DiferenciaCruce): string[] {
  if (archivo.length > 0) return archivo.map((v) => lineaArchivo(v, concepto));
  return [situacion === "RECONTEO_NO_COINCIDE" || situacion === "HISTORIA_ILEGIBLE" ? "—" : "No está"];
}

export function lineasPlataforma({ plataforma, situacion }: DiferenciaCruce): string[] {
  if (plataforma.length > 0) return plataforma.map(lineaPlataforma);
  return [situacion === "FILA_ILEGIBLE" ? "—" : "No está"];
}

const MOTIVO_MEDICION: Record<Esquemas["MotivoMedicion"], string | null> = {
  PRIMERA: null,
  ARCHIVO_LLEGADA: "Se cargó el archivo de llegada.",
  ARCHIVO_ENTREGAS: "Se cargó el archivo de entregas.",
  EVENTO_TARDIO: "Se subió un registro tarde.",
  MANUAL: "Se pidió medir el día otra vez.",
};

const resultadoSinContador = (r: ResultadoCruce | null | undefined) => (r ? (FILTRO_RESULTADO[r] ?? r) : "");

/** `texto` de la entrada y, debajo, la nota o lo que motivó la medición. Autor y hora los pone la pantalla. */
export function entradaHistorial(e: EntradaHistorialCruce): { texto: string; detalle: string | null } {
  const causa = e.causa?.nombre ?? "";
  const nota = e.nota ?? null;
  switch (e.tipo) {
    case "MEDICION": {
      const resultado = e.falta_reconteo ? FALTA_RECONTEO : resultadoSinContador(e.resultado);
      const anterior = e.faltaba_reconteo ? FALTA_RECONTEO : resultadoSinContador(e.resultado_anterior);
      const texto = e.resultado_anterior
        ? `Nueva medición: ${resultado}. Antes: ${anterior}.`
        : `Primera medición: ${resultado}`;
      const motivo = e.motivo_medicion;
      if (!motivo) return { texto, detalle: null };
      return { texto, detalle: motivo in MOTIVO_MEDICION ? MOTIVO_MEDICION[motivo] : motivo };
    }
    case "CAUSA_ANOTADA":
      return { texto: `Causa anotada en ${diferencias(e.cantidad ?? 0)}: ${causa}`, detalle: nota };
    case "CAUSA_CORREGIDA":
      return {
        texto: `Causa corregida en la guía ${e.guia}: ${e.causa_anterior?.nombre ?? ""} → ${causa}`,
        detalle: nota,
      };
    case "ERROR_CORREGIDO":
      return { texto: "Error de la plataforma corregido", detalle: nota };
    default:
      return { texto: e.tipo, detalle: nota };
  }
}

// --- Diálogos (superficie 3) ---

/** La causa que hace volver a empezar los días: con ella sale el aviso antes de guardar. */
export const CAUSA_ERROR_PLATAFORMA = "ERROR_PLATAFORMA";

export const TEXTOS_DIALOGOS_CRUCE = {
  volver: "Volver",
  causa: "Causa",
  elige: "Elige la causa",
  quePaso: "Qué pasó",
  ayuda: "Escribe al menos 10 caracteres. Sin nombres ni datos personales.",
  avisoError: "Con esta causa el día no suma y los días vuelven a empezar cuando se corrija.",
  faltas: {
    causa: "Elige la causa.",
    texto: "Escribe al menos 10 caracteres.",
    dia: "Elige el primer día.",
    diaFuturo: "La fecha no puede ser posterior a hoy.",
  },
  anotar: {
    titulo: "Anotar causa",
    deUna: (guia: string, situacion: SituacionCruce) => `Guía ${guia}: ${textoSituacionCruce(situacion)}.`,
    aVarias: (n: number) =>
      n === 1
        ? "Se anota la causa en 1 diferencia sin causa."
        : `Se anota la misma causa en ${n} diferencias sin causa.`,
    guardar: "Guardar causa",
    exito: (n: number) => `Causa anotada en ${diferencias(n)}.`,
    fallo: "No pudimos guardar la causa. Revisa la conexión e inténtalo de nuevo.",
  },
  corregir: {
    titulo: "Corregir causa",
    descripcion: "La causa anterior queda en el historial.",
    motivo: "Motivo de la corrección",
    guardar: "Guardar corrección",
    exito: "Causa corregida.",
    fallo: "No pudimos guardar la corrección. Revisa la conexión e inténtalo de nuevo.",
  },
  errorCorregido: {
    titulo: "Marcar error corregido",
    descripcion: "Los días seguidos vuelven a empezar el día siguiente a la corrección.",
    queSeCorrigio: "Qué se corrigió",
    guardar: "Marcar corregido",
    exito: "Error marcado como corregido. Los días vuelven a empezar.",
    fallo: "No pudimos marcar el error como corregido. Revisa la conexión e inténtalo de nuevo.",
  },
  inicio: {
    registrar: "Registrar inicio",
    cambiar: "Cambiar inicio",
    descripcion: "Primer día en que todos los repartidores usan la app. Los días anteriores no suman.",
    dia: "Primer día",
    motivo: "Motivo",
    exito: (dia: string) => `Los diez días empiezan el ${fechaCorta(dia)}.`,
    fallo: "No pudimos registrar el inicio. Revisa la conexión e inténtalo de nuevo.",
  },
};

/** `apps/api/app/modules/cruce/errores.py` más el 404 del día. */
const TEXTO_ERROR: Record<string, string> = {
  DIA_MEDIDO_DE_NUEVO:
    "Este día se midió otra vez mientras lo revisabas y no se anotó nada. Revisa las diferencias e inténtalo de nuevo.",
  CAUSA_YA_ANOTADA: "Otra persona ya anotó la causa de esta diferencia.",
  CAUSA_YA_CORREGIDA: "Otra persona ya corrigió esta causa.",
  SIN_ERROR_POR_CORREGIR: "El día no tiene un error de la plataforma sin corregir.",
  CRUCE_DIA_NO_ENCONTRADO: TEXTOS_DIA_CRUCE.noEncontrado,
  DIFERENCIA_NO_ENCONTRADA: "No encontramos esa diferencia.",
  CAUSA_NO_ENCONTRADA: "No encontramos esa causa anotada.",
  CUENTA_NO_ENCONTRADA: "No encontramos esa cuenta.",
  CAUSA_INVALIDA: TEXTOS_DIALOGOS_CRUCE.faltas.causa,
  MOTIVO_REQUERIDO: "Escribe el motivo del cambio.",
  FECHA_FUTURA: TEXTOS_DIALOGOS_CRUCE.faltas.diaFuturo,
  FECHA_ANTERIOR: "La fecha es anterior a la permitida.",
  INICIO_SALTA_ERROR:
    "Antes de esa fecha hay un error de la plataforma. Elige un día posterior a su corrección; si falta corregirlo, lo marca un superadministrador.",
};

/** Texto de un fallo al guardar o cargar; `porDefecto` es el «No pudimos…» de cada acción. Un 403 lo da `textoRechazo`. */
export function textoErrorCruce(e: unknown, porDefecto: string): string {
  return textoRechazo(TEXTO_ERROR, e, porDefecto);
}
