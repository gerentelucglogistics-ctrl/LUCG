// Textos de «Mi hoja» en el español del repartidor: «recibir», «Lo tiene <nombre>». Ninguno decide nada: solo dicen lo
// que respondió la API.
import type { EstadoLocal } from "../db";
import { FalloApi, type RecepcionOut, type ResultadoRepartidor } from "./consultas";
import { fechaCorta, pesos } from "./formato";

export type TipoResultado = "ok" | "info" | "alerta" | "error";

export const TEXTOS = {
  titulo: "Mi hoja de hoy",
  escanear: "Escanear bulto",
  cerrarCamara: "Cerrar cámara",
  escribir: "Escribir código",
  campoCodigo: "Código de la etiqueta",
  enviar: "Enviar",
  recibir: "Recibir",
  reintentar: "Reintentar",
  sinHoja: "No tienes hoja de ruta para hoy. Pregunta al coordinador.",
  sinSenal: "Sin señal. Lo que recibas queda guardado y se sube cuando vuelva la señal.",
  falloLectura: "No pudimos enviar la lectura. Revisa la señal y toca «Reintentar».",
  falloRecibir: "No pudimos recibir el bulto. Revisa la señal y toca «Recibir» de nuevo.",
  camaraError: "No pudimos abrir la cámara. Toca «Reintentar» o usa «Escribir código».",
  camaraSinPermiso: "Permite el uso de la cámara para escanear, o usa «Escribir código».",
  ayudaCamara: "Apunta la cámara al código de barras de la caja",
  fueraDeRuta: "Este bulto no está en tu hoja. Con señal, actualiza la ruta o pregunta a bodega.",
  falloGuardar: "No pudimos guardar la lectura en el teléfono. Lee la caja de nuevo.",
  actualizar: "Actualizar",
  cerrar: "Cerrar",
  conectateRuta: "Conéctate para bajar tu ruta",
  rutaSinBajar: "Aún no tienes tu ruta en este teléfono. Toca «Actualizar».",
  falloRutaLocal: "No pudimos leer la ruta guardada en el teléfono. Toca «Reintentar».",
  todoSubido: "Todo subido",
  alertaDosHoras: "Tienes recepciones sin subir desde hace más de 2 horas. Busca señal.",
  iniciarRuta: "Iniciar ruta",
  rutaIniciada: "Ruta iniciada",
  faltaSalida: "Falta que bodega registre la salida",
  salidaSinConfirmar: "Tu teléfono aún no tiene la salida de bodega. Con señal, toca «Actualizar» antes de iniciar. Si ya saliste sin señal, inicia igual.",
  recibeParaIniciar: "Recibe tus bultos para iniciar la ruta",
  falloIniciar: "No pudimos iniciar la ruta en el teléfono. Toca «Iniciar ruta» de nuevo.",
} as const;

export const textoRuta = (fecha: string, hora: string) => `Ruta del ${fecha} · actualizada ${hora}`;
export const textoRutaVieja = (fecha: string) => `Esta ruta es del ${fecha}. Conéctate para bajar la de hoy`;
export const textoPorSubir = (n: number) => `${n} por subir`;
export const textoFotosPorSubir = (n: number) => (n === 1 ? "1 foto por subir" : `${n} fotos por subir`);
/** «Iniciar ruta (2 nuevos)»: bultos recibidos después de haber iniciado la ruta (recarga, D-01). */
export const textoIniciarNuevos = (n: number) => `Iniciar ruta (${n} ${n === 1 ? "nuevo" : "nuevos"})`;
export const textoNoSubidos = (n: number) => (n === 1 ? "1 no se pudo subir" : `${n} no se pudieron subir`);
export const textoQuitados = (n: number) => (n === 1 ? "1 bulto ya no está en tu hoja" : `${n} bultos ya no están en tu hoja`);
export const textoNuevos = (n: number) => (n === 1 ? "1 bulto nuevo en tu hoja" : `${n} bultos nuevos en tu hoja`);

export const textoRecibidos =(recibidos: number, total: number) => `Recibidos ${recibidos} de ${total}`;

export const textoRecibido = (guia: string | null | undefined, posicion: string | null | undefined) =>
  `Recibido: ${guia ?? ""}${posicion ? ` · bulto ${posicion}` : ""}`;

export const textoLoTiene = (nombre: string | null | undefined) => `Lo tiene ${nombre ?? "otro repartidor"}`;

/** Recibido en el teléfono y en la cola: el servidor aún no lo confirma (D-12, T-3.2-69). */
export const textoRecibidoPorSubir = (codigo: string, posicion: string) => `Recibido (por subir): ${codigo} · bulto ${posicion}`;

const POR_RESULTADO: Record<Exclude<ResultadoRepartidor, "RECIBIDO" | "TRANSFERIBLE">, { tipo: TipoResultado; texto: string }> = {
  YA_RECIBIDO: { tipo: "alerta", texto: "Ya lo tienes" },
  NO_EN_TU_HOJA: { tipo: "error", texto: "Este bulto no está en tu hoja; pídelo al coordinador" },
  AMBIGUO: { tipo: "alerta", texto: "Ese código es de varios bultos. Lee la etiqueta de la caja" },
  LEER_CODIGO_BULTO: { tipo: "alerta", texto: "Lee la etiqueta de la caja" },
  NO_ENCONTRADO: { tipo: "error", texto: "Código no encontrado" },
  SIN_HOJA: { tipo: "error", texto: TEXTOS.sinHoja },
};

/** Resultado que esta versión de la app no conoce (una API más nueva que el paquete guardado en el teléfono). */
const RESULTADO_DESCONOCIDO = { tipo: "info", texto: "Lectura enviada. Revisa la lista de bultos." } as const;

/** Tipo y texto del resultado de una lectura. TRANSFERIBLE se muestra como tarjeta aparte, con «Recibir». */
export function textoResultado(r: RecepcionOut): { tipo: TipoResultado; texto: string } {
  if (r.resultado === "RECIBIDO") return { tipo: "ok", texto: textoRecibido(r.guia_lucg, r.posicion) };
  if (r.resultado === "TRANSFERIBLE") return { tipo: "info", texto: textoLoTiene(r.entrega_repartidor_nombre) };
  return POR_RESULTADO[r.resultado as keyof typeof POR_RESULTADO] ?? RESULTADO_DESCONOCIDO;
}

/** Texto de una lectura que la ruta guardada ya resolvió sin preguntar a la API (D-12): los mismos de 3.1. */
export const textoLectura = (r: "YA_RECIBIDO" | "LEER_CODIGO_BULTO" | "AMBIGUO") => POR_RESULTADO[r];

/**
 * Motivo de rechazo de `/sync/eventos` (ADR-030 §3) en palabras del repartidor (D-14). El código lo decide la API; el
 * teléfono solo lo traduce.
 */
export const MOTIVOS_RECHAZO: Record<string, string> = {
  TIPO_NO_ADMITIDO: "Esta versión de la app envió algo que el sistema no acepta. Actualiza la app",
  PAYLOAD_INVALIDO: "La recepción llegó incompleta. Escanea el bulto de nuevo con señal",
  SIN_HOJA: "No tenías hoja de ruta ese día. Pregunta al coordinador",
  BULTO_NO_ENCONTRADO: "El sistema no encontró ese bulto. Entrégalo en bodega",
  NO_EN_TU_HOJA: "Este bulto ya no está en tu hoja",
  LO_TIENE_OTRO: "Lo tiene otro repartidor",
  HOJA_INVALIDA: "La hoja de ese día ya no sirve: entrégalo en bodega",
  HOJA_CERRADA: "Tu hoja ya estaba cerrada. Pregunta al coordinador",
  HOJA_DE_OTRO_REPARTIDOR: "Ese bulto está en la hoja de otro repartidor",
  TELEFONO_DESACTIVADO: "Este teléfono fue desactivado antes de subirlo",
  ITEM_REUTILIZADO: "Esta recepción ya se había usado. Escanea el bulto de nuevo",
  // Iniciar ruta y entrega (3.3, ADR-031).
  HOJA_SIN_SALIDA: "Bodega aún no había registrado la salida de tu hoja. Pregunta al coordinador",
  NO_LO_TIENES: "Ese bulto no estaba recibido por ti. Pregunta en bodega",
  TRANSICION_INVALIDA: "Este bulto no estaba en ruta",
  RECEPTOR_NO_PERMITIDO: "Quien recibió no puede recibir este envío. Pregunta al coordinador",
  FIRMA_DELEGADA_NO_PERMITIDA: "Este envío no permite que firme otra persona. Pregunta al coordinador",
  EVIDENCIA_REQUERIDA: "Faltó la foto o la firma de la entrega. Regístrala otra vez",
  RECAUDO_REQUERIDO: "Faltó marcar el dinero recibido. Regístrala otra vez",
  RECAUDO_DISTINTO: "El valor cobrado no es el de la ruta. Pregunta al coordinador",
  RECAUDO_YA_COBRADO: "Este envío ya estaba cobrado. Pregunta al coordinador",
  RECAUDO_NO_PERMITIDO: "Este envío no lleva cobro. Pregunta al coordinador",
  YA_ENTREGADO: "Este bulto ya estaba entregado",
  // Novedad y reprogramación (3.4, ADR-033).
  YA_EN_BODEGA: "Este bulto ya había vuelto a bodega antes de subir la novedad",
  CAUSA_INVALIDA: "Esa causa ya no está en la lista. Actualiza la ruta y regístrala otra vez",
  NOTA_REQUERIDA: "Esa causa pide una observación. Regístrala otra vez",
  FECHA_ACORDADA_INVALIDA: "La fecha acordada debe ser entre hoy y dentro de 7 días. Pregunta al coordinador",
  INTENTOS_AGOTADOS: "Este envío ya usó todos sus intentos. Pregunta al coordinador",
  // WR-03 de la revisión de 3.4: la API rechaza el REPROGRAMADO con una fecha que la ventana de intentos no alcanza.
  FECHA_FUERA_DE_VENTANA: "La fecha acordada pasa del plazo de intentos del envío. Pregunta al coordinador",
};

/**
 * Motivos cuyo texto depende del tipo del ítem: PAYLOAD_INVALIDO de una entrega no es una recepción incompleta (el
 * servidor revisa nombre, documento y observaciones aunque la pantalla ya los limite).
 */
export const MOTIVOS_POR_TIPO: Record<string, Record<string, string>> = {
  ENTREGA: {
    PAYLOAD_INVALIDO: "Un dato de la entrega quedó mal escrito (nombre, documento u observaciones). Regístrala otra vez",
  },
  NOVEDAD: {
    PAYLOAD_INVALIDO: "Un dato de la novedad quedó mal escrito. Regístrala otra vez",
    EVIDENCIA_REQUERIDA: "Esa causa pide una foto. Regístrala otra vez",
  },
};

/** Motivo que esta versión de la app no conoce (una API más nueva). */
export const MOTIVO_DESCONOCIDO = "El sistema no lo aceptó. Pregunta al coordinador";

/** Texto del motivo: primero el propio del tipo del ítem, luego el general y, si no, el de un motivo desconocido. */
export function textoMotivo(codigo: string | null | undefined, tipo?: string | null): string {
  if (!codigo) return MOTIVO_DESCONOCIDO;
  const porTipo = tipo && Object.hasOwn(MOTIVOS_POR_TIPO, tipo) ? MOTIVOS_POR_TIPO[tipo] : undefined;
  if (porTipo && Object.hasOwn(porTipo, codigo)) return porTipo[codigo];
  return Object.hasOwn(MOTIVOS_RECHAZO, codigo) ? MOTIVOS_RECHAZO[codigo] : MOTIVO_DESCONOCIDO;
}

/** Estado local de un bulto de la ruta guardada (D-12). */
export const ESTADO_LOCAL: Record<EstadoLocal, string> = {
  por_recibir: "Por recibir",
  recibido_pendiente: "Recibido (por subir)",
  recibido: "Recibido",
  en_ruta_pendiente: "En ruta · por subir",
  en_ruta: "En ruta",
  novedad_pendiente: "Novedad · por subir",
  con_novedad: "Con novedad",
  reprogramado: "Reprogramado",
  entregado_pendiente: "Entregado · por subir",
  entregado: "Entregado",
};

export const TEXTOS_PARADAS = {
  comoLlegar: "Cómo llegar",
  llamar: "Llamar",
  whatsapp: "WhatsApp",
  sinZona: "Sin zona",
  sinMunicipio: "Sin municipio",
  sinParadas: "No hay paradas en tu ruta",
  sinParadasAyuda: "Cuando el coordinador te asigne bultos, aparecerán aquí.",
  sinPlazo: "Sin plazo",
} as const;

export const textoLimite = (limite: string) => `Límite: ${limite}`;

export const textoCobrar = (monto: string) => `Cobrar ${pesos(Number(monto))}`;

/** Pantalla de la parada (D-01; 3.4 D-03). */
export const TEXTOS_PARADA = {
  titulo: "Parada",
  volver: "Volver a «Mi hoja»",
  entregar: "Entregar",
  reportarNovedad: "Reportar novedad",
  entregada: "Entregada",
  entregadaPorSubir: "Entregada · por subir",
  iniciaRuta: "Inicia la ruta para entregar",
  iniciaRutaAyuda: "Toca «Iniciar ruta» en «Mi hoja» cuando bodega registre la salida.",
  hojaCerrada: "Tu hoja ya está cerrada. Lo que no entregaste se devuelve en bodega.",
  intentosAgotados: "Intentos agotados",
  sinDatos: "Esta guía no trae nombre ni dirección del destinatario. Entrega con la guía y el municipio.",
  noEsta: "Esta parada no está en tu ruta",
  noEstaAyuda: "Actualiza la ruta en «Mi hoja».",
  irAMiHoja: "Ir a «Mi hoja»",
  falloRuta: "No pudimos leer la ruta guardada en el teléfono. Toca «Reintentar».",
  reintentar: "Reintentar",
} as const;

/** «Intento 1 de 3»: los cuenta la API (un intento por día de Bogotá, D-05). */
export const textoIntento = (usados: number, maximo: number) => `Intento ${usados} de ${maximo}`;
/** Fecha acordada AAAA-MM-DD (día de Bogotá) como «Pendiente de reintento · 20 dic 2026» (D-08). */
export const textoPendienteReintento = (fecha: string) => `Pendiente de reintento · ${fechaCorta(fecha)} ${fecha.slice(0, 4)}`;

export const TEXTOS_NO_SUBIDOS = {
  titulo: "No se pudo subir",
  vacio: "No hay nada sin subir",
  vacioAyuda: "Si el sistema no acepta una recepción, aparecerá aquí con el motivo.",
  error: "No pudimos leer lo guardado en el teléfono. Toca «Reintentar».",
  entendido: "Entendido",
  falloEntendido: "No pudimos guardar. Toca «Entendido» de nuevo.",
  // WR-04: el servidor no aceptó la foto o la firma de una entrega ya registrada; reintentar no lo arregla.
  fotoRechazada: "No pudimos subir esta foto de la entrega. Avisa al coordinador",
  firmaRechazada: "No pudimos subir la firma de esta entrega. Avisa al coordinador",
  // D-10 (3.5): el servidor guardó el rechazo en la bandeja de conflictos del coordinador.
  loRevisaElCoordinador: "El coordinador lo revisa. No tienes que hacer nada más.",
} as const;

/** El texto de la API para un 4xx (p. ej. «Pide al coordinador que cree tu hoja de ruta de hoy») o `porDefecto`. */
export function textoFallo(e: unknown, porDefecto: string): string {
  return e instanceof FalloApi && e.estado < 500 && e.detalle ? e.detalle : porDefecto;
}

/** Pantalla «Reportar novedad» (R44; UI-SPEC 0.3: «¿Por qué no se entregó?», «Guardar novedad», «Novedad guardada.»). */
export const TEXTOS_NOVEDAD = {
  titulo: "Reportar novedad",
  volver: "Volver a la parada",
  causa: "¿Por qué no se entregó?",
  observacion: "Observación",
  observacionOpcional: "Observación (opcional)",
  acordeFecha: "Acordé otra fecha",
  fechaAcordada: "Fecha acordada",
  fechaAyuda: "Déjala vacía si no acordaron el día: queda «Reprogramado».",
  // D-15 (3.5): la ruta no trae fecha máxima (ventana vencida o ruta de antes de 3.5); queda «Reprogramado» sin fecha.
  fechaLaDecideElCoordinador: "La nueva fecha la decide el coordinador.",
  guardar: "Guardar novedad",
  guardada: "Novedad guardada.",
  guardadaAyuda: "Quedó guardada en el teléfono. Se sube sola cuando haya señal.",
  sinSenal: "Funciona sin señal: la novedad se guarda en el teléfono y se sube sola.",
  eligeCausa: "Elige una causa.",
  faltaFoto: "Toma al menos una foto.",
  faltaNota: "Escribe la observación.",
  falloGuardar: "No pudimos guardar la novedad en el teléfono. Toca «Reintentar».",
  falloRuta: "No pudimos leer la ruta guardada. Toca «Reintentar».",
  reintentar: "Reintentar",
  sinBultos: "No hay bultos para reportar",
  sinBultosAyuda: "Inicia la ruta en «Mi hoja» o revisa si ya los entregaste.",
  hojaCerrada: "Tu hoja ya está cerrada. Si falta algo, avisa al coordinador.",
  noEsta: "Esta parada no está en tu ruta",
  noEstaAyuda: "Actualiza la ruta en «Mi hoja».",
  sinCausas: "Descarga la ruta otra vez para reportar la novedad. Toca «Actualizar» en «Mi hoja».",
  irAMiHoja: "Ir a «Mi hoja»",
  buscandoUbicacion: "Buscando ubicación…",
  sinUbicacion: "Sin ubicación: la novedad se guarda igual.",
} as const;

/** La fecha acordada va de hoy a `hasta` (ADR-033 §4); la API la revalida (`FECHA_ACORDADA_INVALIDA`). */
export const textoFechaFuera = (hasta: string) => `Elige una fecha entre hoy y el ${fechaCorta(hasta)}.`;
