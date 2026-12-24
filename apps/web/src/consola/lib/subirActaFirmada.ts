import { comprimirFoto } from "./foto";

/**
 * El acta firmada lista para subir: una foto va comprimida y sin EXIF; un PDF, tal cual. El tipo y el tamaño los valida
 * la API (T-4.1-51). Rechaza si la foto no se puede leer.
 */
export async function prepararActa(archivo: File): Promise<File> {
  if (!archivo.type.startsWith("image/")) return archivo;
  return new File([await comprimirFoto(archivo)], "acta-firmada.jpg", { type: "image/jpeg" });
}
