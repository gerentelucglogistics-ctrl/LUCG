import { useRef, useState } from "react";
import { prepararActa } from "./subirActaFirmada";

/** El archivo elegido y su versión lista para subir; se prepara una vez, al elegirlo. */
export function useAdjunto(textoInvalido: string, nombreFoto?: string) {
  const [elegida, setElegida] = useState<{ archivo: File; lista: Promise<File> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const vigente = useRef<File | null>(null);
  const subida = useRef<{ de: object; datos: unknown } | null>(null);

  // La zona de carga y «Cambiar archivo» son el primer botón de la sección.
  const zona = useRef<HTMLDivElement>(null);
  const enfocar = () => zona.current?.querySelector("button")?.focus();

  function elegir(archivo: File) {
    vigente.current = archivo;
    const lista = prepararActa(archivo, nombreFoto);
    setElegida({ archivo, lista });
    setError(null);
    lista.catch(() => {
      if (vigente.current !== archivo) return;
      setElegida(null);
      setError(textoInvalido);
    });
  }

  function quitar() {
    vigente.current = null;
    setElegida(null);
    setError(null);
  }

  /**
   * Lo que la API devolvió al subir el archivo elegido; un reintento no lo sube otra vez. `null` si no hay archivo o si
   * la foto no se pudo leer (ya quedó señalada al elegirla).
   */
  async function subir<T>(mandar: (archivo: File) => Promise<T>): Promise<T | null> {
    if (!elegida) return null;
    if (subida.current?.de === elegida) return subida.current.datos as T;
    const archivo = await elegida.lista.catch(() => null);
    if (!archivo) return null;
    const datos = await mandar(archivo);
    subida.current = { de: elegida, datos };
    return datos;
  }

  /** Si la API no encuentra lo subido, el siguiente intento lo sube otra vez. */
  const olvidarSubida = () => {
    subida.current = null;
  };

  return { elegida, error, elegir, quitar, subir, olvidarSubida, rechazar: setError, zona, enfocar };
}

export type Adjunto = ReturnType<typeof useAdjunto>;
