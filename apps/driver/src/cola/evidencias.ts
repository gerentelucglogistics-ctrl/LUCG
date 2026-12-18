// Subida de evidencias de entrega (D-20, ADR-031 §8, regla 6). El ítem ENTREGA declara sus fotos y firma (id, clase,
// sha256, bytes) y sube primero por /sync/eventos; solo cuando salió de la cola (aceptado o duplicado) cada evidencia
// viaja en su propio POST multipart con `Idempotency-Key` = id de la evidencia. La API comprueba JPEG ≤ 512 KB y
// sha256 y la guarda en Storage privado (se lee solo con URL firmada). Sin URL firmada de subida (ADR-031, alternativas
// descartadas): serían tres peticiones por foto y la API no vería los bytes para validarlos. El teléfono solo borra la
// foto con el 200 del servidor: 404 (evidencia aún no declarada), 5xx, 401 o sin red → se reintenta en el siguiente
// ciclo; 403, 413 o 422 → queda `rechazada` con su motivo (WR-04): no se vuelve a subir, no cuenta como «por subir» y
// aparece en «No se pudo subir» hasta que el repartidor la ve. Nunca se pierde una evidencia sin que él lo sepa.
// 3.5 (D-09, ADR-034 §5): un ítem rechazado con `conflicto` quedó en la bandeja del coordinador con sus evidencias
// declaradas contra el conflicto, así que sus fotos suben aunque el ítem siga en la cola; las de un rechazo técnico (sin
// `conflicto`) se retienen como en 3.3. Borrar el ítem de la cola no borra sus fotos (Pitfall 12): siguen hasta el 200.
import { db } from "../db";
import type { api as ApiReal } from "../lib";
import { conReintento } from "./almacen";

const TIMEOUT_MS = 30_000;
const RUTA_EVIDENCIA = "/api/v1/evidencias/{evidencia_id}" as const;
// El servidor rechazó la evidencia por su contenido o su dueño: reintentar no lo arregla, pero tampoco se borra.
const ESTADOS_ERROR = new Set([403, 413, 422]);

export interface ResultadoEvidencias {
  subidas: number;
  /** Fotos y firmas del usuario de la sesión que siguen en el teléfono tras el intento. */
  pendientes: number;
  /** Las que el servidor rechazó en este intento (403, 413, 422): quedan `rechazada` y dejan de estar pendientes. */
  errores: number;
}
export interface DepsEvidencias {
  api: typeof ApiReal;
}

const vacio = (): ResultadoEvidencias => ({ subidas: 0, pendientes: 0, errores: 0 });

/** Código estable del problem+json (`title`, p. ej. EVIDENCIA_DISTINTA) o `HTTP <status>`. */
function codigoDeError(error: unknown, status: number): string {
  const titulo = (error as { title?: unknown } | undefined)?.title;
  return typeof titulo === "string" && titulo ? titulo : `HTTP ${status}`;
}

export function crearSubidorEvidencias(deps: DepsEvidencias) {
  let enCurso: Promise<ResultadoEvidencias> | null = null;

  async function postEvidencia(id: string, datos: ArrayBuffer) {
    return deps.api.POST(RUTA_EVIDENCIA, {
      params: { path: { evidencia_id: id }, header: { "Idempotency-Key": id } },
      // El tipo generado dice `archivo: string`; el serializador manda el JPEG real y deja el boundary al navegador.
      body: { archivo: "" },
      bodySerializer: () => {
        const formulario = new FormData();
        formulario.append("archivo", new Blob([datos], { type: "image/jpeg" }), `${id}.jpg`);
        return formulario;
      },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  }

  async function ejecutar(): Promise<ResultadoEvidencias> {
    const res = vacio();
    const usuario = (await conReintento(() => db.meta.get("usuario_id")))?.valor;
    if (typeof usuario !== "string") return res;
    // Solo metadatos: los bytes de cada foto se leen justo antes de su POST.
    const fotos = await conReintento(async () => {
      const filas: { id: string; entrega_id: string }[] = [];
      await db.fotos_pendientes
        .where("usuario_id")
        .equals(usuario)
        .filter((f) => f.estado === "pendiente")
        .each((f) => void filas.push({ id: f.id, entrega_id: f.entrega_id }));
      return filas;
    });
    res.pendientes = fotos.length;
    if (!fotos.length) return res;
    // Una ENTREGA o NOVEDAD pendiente, enviando o rechazada sin conflicto sigue en la cola y retiene sus fotos
    // (T-3.3-55); la rechazada con conflicto ya las tiene declaradas en el servidor y las libera (D-09).
    const enCola = new Set(
      await conReintento(() => db.eventos_pendientes.filter((e) => !(e.estado === "rechazado" && e.conflicto === true)).primaryKeys()),
    );
    for (const f of fotos.filter((x) => !enCola.has(x.entrega_id))) {
      const fila = await conReintento(() => db.fotos_pendientes.get(f.id));
      if (!fila) { res.pendientes -= 1; continue; }
      let respuesta;
      try {
        respuesta = await postEvidencia(f.id, fila.datos);
      } catch {
        break; // sin red o timeout: el resto espera al siguiente ciclo
      }
      if (respuesta.data) {
        await conReintento(() => db.fotos_pendientes.delete(f.id)); // única forma de borrar una evidencia
        res.subidas += 1;
        res.pendientes -= 1;
      } else if (ESTADOS_ERROR.has(respuesta.response.status)) {
        const motivo = codigoDeError(respuesta.error, respuesta.response.status);
        await conReintento(() => db.fotos_pendientes.update(f.id, { estado: "rechazada", motivo }));
        res.errores += 1;
        res.pendientes -= 1;
      }
    }
    return res;
  }

  /** Single-flight: dos llamadas simultáneas no suben la misma foto dos veces. Nunca lanza hacia el ciclo por HTTP. */
  function subirEvidencias(): Promise<ResultadoEvidencias> {
    if (!enCurso) enCurso = ejecutar().finally(() => { enCurso = null; });
    return enCurso;
  }

  return { subirEvidencias };
}

// Instancia ligada a la API real; se enlaza de forma diferida para no cargar Supabase al importar el módulo.
let ligado: ReturnType<typeof crearSubidorEvidencias> | null = null;
export async function subirEvidencias(): Promise<ResultadoEvidencias> {
  if (!ligado) {
    const { api } = await import("../lib");
    ligado = crearSubidorEvidencias({ api });
  }
  return ligado.subirEvidencias();
}
