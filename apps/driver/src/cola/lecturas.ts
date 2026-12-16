// Lecturas sin red (D-12, D-16). El teléfono normaliza igual que el servidor (`normalizar_lectura` de
// apps/api/app/modules/etiquetas/codigo.py) y busca exacto en el mapa `lecturas` que la API ya resolvió: no decide nada
// más (regla 5). Los casos compartidos están en packages/domain/src/casos-lectura.json.
import { db, type BultoRuta } from "../db";
import { conReintento } from "./almacen";

const MAX_LEIDO = 200; // lecturas más largas no se miran como etiqueta (T-2.4-12)
const MAX_POSICION = 99;
// Etiqueta LUCG `<guía>-<posición>`; el lector HID en distribución EE. UU. envía «'» en lugar de «-».
const ETIQUETA = /^(LUCG\d{9})[-'](\d{2})$/;
// Mismos blancos que `str.strip()` de Python (incluye los separadores \x1c-\x1f que envían algunos lectores y \x85;
// no incluye U+FEFF, que `String.prototype.trim` sí quita).
const BLANCOS = "\\t\\n\\v\\f\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000";
const BORDES = new RegExp(`^[${BLANCOS}]+|[${BLANCOS}]+$`, "g");

const recortar = (texto: string) => texto.replace(BORDES, "");

/** Lectura limpia antes de buscarla: la etiqueta LUCG canónica si lo es; si no, solo recortada. */
export function normalizarLectura(texto: string): string {
  const limpio = recortar(texto);
  // Python mide en puntos de código: se cuenta igual.
  if ([...texto].length <= MAX_LEIDO) {
    const m = ETIQUETA.exec(limpio.toUpperCase());
    const posicion = m ? Number(m[2]) : 0;
    if (m && posicion >= 1 && posicion <= MAX_POSICION) return `${m[1]}-${m[2]}`;
  }
  return limpio;
}

export type ResultadoLectura =
  | { resultado: "BULTO"; codigo: string; bulto: BultoRuta }
  | { resultado: "LEER_CODIGO_BULTO" | "AMBIGUO" | "NO_ESTA"; codigo: string };

/** Busca la lectura en la ruta guardada de `fecha`: el bulto, leer la etiqueta del bulto, ambiguo o no está. */
export async function buscarLectura(fecha: string, texto: string): Promise<ResultadoLectura> {
  const codigo = normalizarLectura(texto);
  if (!codigo) return { resultado: "NO_ESTA", codigo };
  const lectura = await conReintento(() => db.lecturas.get([fecha, codigo]));
  if (!lectura) return { resultado: "NO_ESTA", codigo };
  if (lectura.resultado !== "BULTO") return { resultado: lectura.resultado, codigo };
  const bulto = lectura.bulto_id ? await conReintento(() => db.bultos_ruta.get(lectura.bulto_id as string)) : undefined;
  return bulto ? { resultado: "BULTO", codigo, bulto } : { resultado: "NO_ESTA", codigo };
}
