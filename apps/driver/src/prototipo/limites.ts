// Longitudes máximas de los campos de texto libre. Con estos topes el payload de un evento queda muy por
// debajo del límite del servidor (MAX_PAYLOAD_BYTES = 8192 bytes UTF-8) y la guía cabe en bulto_ref (60).
export const MAX_OBSERVACION = 500;
export const MAX_NOMBRE = 100;
export const MAX_GUIA = 60;
export const MAX_VALOR = 12;
export const MAX_MODELO = 60;
