// Textos de «Mi hoja» en el español del repartidor: «recibir», «Lo tiene <nombre>». Ninguno decide nada: solo dicen lo
// que respondió la API.
import type { EstadoLocal } from "../db";
import { FalloApi, type RecepcionOut, type ResultadoRepartidor } from "./consultas";
import { pesos } from "./formato";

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
} as const;

export const textoRuta = (fecha: string, hora: string) => `Ruta del ${fecha} · actualizada ${hora}`;
export const textoRutaVieja = (fecha: string) => `Esta ruta es del ${fecha}. Conéctate para bajar la de hoy`;
export const textoPorSubir = (n: number) => `${n} por subir`;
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
};

/** Motivo que esta versión de la app no conoce (una API más nueva). */
export const MOTIVO_DESCONOCIDO = "El sistema no lo aceptó. Pregunta al coordinador";

export function textoMotivo(codigo: string | null | undefined): string {
  return codigo && Object.hasOwn(MOTIVOS_RECHAZO, codigo) ? MOTIVOS_RECHAZO[codigo] : MOTIVO_DESCONOCIDO;
}

/** Estado local de un bulto de la ruta guardada (D-12). */
export const ESTADO_LOCAL: Record<EstadoLocal, string> = {
  por_recibir: "Por recibir",
  recibido_pendiente: "Recibido (por subir)",
  recibido: "Recibido",
  en_ruta_pendiente: "En ruta (por subir)",
  en_ruta: "En ruta",
  entregado_pendiente: "Entregado (por subir)",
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
} as const;

export const textoCobrar = (monto: string) => `Cobrar ${pesos(Number(monto))}`;

export const TEXTOS_NO_SUBIDOS = {
  titulo: "No se pudo subir",
  vacio: "No hay nada sin subir",
  vacioAyuda: "Si el sistema no acepta una recepción, aparecerá aquí con el motivo.",
  error: "No pudimos leer lo guardado en el teléfono. Toca «Reintentar».",
  entendido: "Entendido",
  falloEntendido: "No pudimos guardar. Toca «Entendido» de nuevo.",
} as const;

/** El texto de la API para un 4xx (p. ej. «Pide al coordinador que cree tu hoja de ruta de hoy») o `porDefecto`. */
export function textoFallo(e: unknown, porDefecto: string): string {
  return e instanceof FalloApi && e.estado < 500 && e.detalle ? e.detalle : porDefecto;
}
