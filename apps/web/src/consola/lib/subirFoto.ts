import { FALLO_FOTO } from "./errores";
import { comprimirFoto } from "./foto";

/** Cualquier mutación que sube un JPEG y devuelve su `foto_id` (recepción, bloqueos). */
type SubirFoto = { mutateAsync: (jpeg: Blob) => Promise<{ foto_id: string }> };

/**
 * Sube la foto (si hay) comprimida y sin EXIF y devuelve su id; un fallo de compresión lanza `FALLO_FOTO` para
 * distinguirlo del de red (`textoError`).
 */
export async function subirFotoComprimida(subir: SubirFoto, foto: File | null): Promise<string | null> {
  if (!foto) return null;
  let jpeg: Blob;
  try {
    jpeg = await comprimirFoto(foto);
  } catch {
    throw new Error(FALLO_FOTO);
  }
  return (await subir.mutateAsync(jpeg)).foto_id;
}
