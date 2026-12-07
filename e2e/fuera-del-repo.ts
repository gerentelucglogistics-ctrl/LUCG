import fs from "node:fs";
import path from "node:path";

const RAIZ_REPO = path.resolve(__dirname, "..");

/** Resuelve enlaces simbólicos del tramo existente (en macOS /var es /private/var) sin exigir que la ruta exista. */
function rutaReal(ruta: string): string {
  let actual = path.resolve(ruta);
  const resto: string[] = [];
  while (!fs.existsSync(actual) && path.dirname(actual) !== actual) {
    resto.unshift(path.basename(actual));
    actual = path.dirname(actual);
  }
  return path.join(fs.realpathSync(actual), ...resto);
}

/** True si la ruta (existente o no) queda fuera del repositorio. */
export function fueraDelRepo(ruta: string): boolean {
  const relativa = path.relative(rutaReal(RAIZ_REPO), rutaReal(ruta));
  return relativa === ".." || relativa.startsWith(".." + path.sep) || path.isAbsolute(relativa);
}
