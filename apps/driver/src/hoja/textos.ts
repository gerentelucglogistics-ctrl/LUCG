// Textos de «Mi hoja» en el español del repartidor: «recibir», «Lo tiene <nombre>». Ninguno decide nada: solo dicen lo
// que respondió la API.
import { FalloApi, type RecepcionOut, type ResultadoRepartidor } from "./consultas";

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
  porRecibir: "Por recibir",
  recibidos: "Recibidos",
  sinHoja: "No tienes hoja de ruta para hoy. Pregunta al coordinador.",
  sinSenal: "Necesitas señal para recibir bultos",
  falloHoja: "No pudimos cargar tu hoja. Revisa la señal y toca «Reintentar».",
  sinAcceso: "Tu usuario no tiene acceso a la app de reparto. Pregunta al coordinador o entra con otro usuario.",
  salir: "Salir",
  falloLectura: "No pudimos enviar la lectura. Revisa la señal y toca «Reintentar».",
  falloRecibir: "No pudimos recibir el bulto. Revisa la señal y toca «Recibir» de nuevo.",
  camaraError: "No pudimos abrir la cámara. Toca «Reintentar» o usa «Escribir código».",
  camaraSinPermiso: "Permite el uso de la cámara para escanear, o usa «Escribir código».",
  ayudaCamara: "Apunta la cámara al código de barras de la caja",
  listaVacia: "Ninguno por ahora",
} as const;

export const textoRecibidos = (recibidos: number, total: number) => `Recibidos ${recibidos} de ${total}`;

export const textoRecibido = (guia: string | null | undefined, posicion: string | null | undefined) =>
  `Recibido: ${guia ?? ""}${posicion ? ` · bulto ${posicion}` : ""}`;

export const textoLoTiene = (nombre: string | null | undefined) => `Lo tiene ${nombre ?? "otro repartidor"}`;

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

/** El texto de la API para un 4xx (p. ej. «Pide al coordinador que cree tu hoja de ruta de hoy») o `porDefecto`. */
export function textoFallo(e: unknown, porDefecto: string): string {
  return e instanceof FalloApi && e.estado < 500 && e.detalle ? e.detalle : porDefecto;
}
