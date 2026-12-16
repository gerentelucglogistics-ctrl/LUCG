// Textos legales empaquetados por versión (D-05, A7, T-3.2-57). La app muestra exactamente el texto de la versión que
// pide la API; si no lo tiene, pide actualizar la app. Copia de `docs/legal/textos/autorizacion-repartidor.md` y
// `docs/legal/textos/aviso-privacidad.md` (borrador 0.4) sin las notas internas ni los marcadores de plantilla.
// Al publicar una versión: agregar aquí su texto (igual al de la migración) y su hash en HASHES_PUBLICADOS.

export type CodigoTexto = "AUTORIZACION_REPARTIDOR" | "AVISO_PRIVACIDAD";

/** Versión del borrador que trae esta app; la API responde BORRADOR mientras no haya versión publicada. */
export const VERSION_EMPAQUETADA = "borrador-0.4";

const AUTORIZACION_BORRADOR = [
  "Autorizo a LUCG LOGISTICS, como Responsable, a tratar mis datos personales para las finalidades siguientes.",
  "Identificación y contacto: contratar, comunicar y asignar rutas.",
  "Documento de identidad: verificar mi identidad y cumplir obligaciones laborales y de seguridad social.",
  "Datos del vehículo y documentos con vencimiento (licencia, SOAT, revisión técnico-mecánica): verificar que puedo operar y avisar vencimientos.",
  "Ubicación GPS: seguimiento de la ruta. Se recoge solo durante la ruta: se activa al iniciar la ruta y se apaga al cerrarla. No se usa para sancionar automáticamente.",
  "Fotos de entrega: evidencia de la entrega.",
  "Firma propia: evidencia de la entrega. No se procesa como dato biométrico.",
  "Responder preguntas sobre datos sensibles es facultativo. Ninguna asignación de rutas se condiciona a entregarlos. Las fotos y la firma no se usan para reconocimiento facial ni biométrico.",
  "Puedo conocer, actualizar, rectificar y suprimir mis datos, y revocar esta autorización, escribiendo al correo de atención de LUCG LOGISTICS.",
  "La autorización no se obtiene por silencio: sin marcar la casilla no hay autorización.",
].join("\n\n");

const AVISO_BORRADOR = [
  "LUCG LOGISTICS es el Responsable del tratamiento de sus datos. Cuando entregamos envíos de un operador aliado, actuamos como Encargado del aliado, que es el Responsable de esos datos.",
  "Usamos sus datos para recibir, transportar y entregar envíos, probar la entrega, liquidar el servicio, atender solicitudes y cumplir obligaciones legales. Responder preguntas sobre datos sensibles es facultativo y nada se condiciona a entregarlos.",
  "Puede conocer, actualizar, rectificar y suprimir sus datos, solicitar prueba de la autorización, revocarla y presentar quejas ante la Superintendencia de Industria y Comercio.",
  "En esta app, la ubicación se recoge solo durante la ruta; las fotos y la firma se guardan como evidencia de entrega.",
].join("\n\n");

export const TEXTOS_LEGALES: Record<CodigoTexto, Record<string, string>> = {
  AUTORIZACION_REPARTIDOR: { [VERSION_EMPAQUETADA]: AUTORIZACION_BORRADOR },
  AVISO_PRIVACIDAD: { [VERSION_EMPAQUETADA]: AVISO_BORRADOR },
};

/** SHA-256 (hex) de cada versión publicada, clave `CODIGO@version`. Vacío mientras no haya versión publicada. */
export const HASHES_PUBLICADOS: Record<string, string> = {};

export const clavePublicada = (codigo: string, version: string) => `${codigo}@${version}`;

/** Texto empaquetado de esa versión, o null si esta app no lo tiene. */
export function textoPara(codigo: string, version: string): string | null {
  return TEXTOS_LEGALES[codigo as CodigoTexto]?.[version] ?? null;
}
