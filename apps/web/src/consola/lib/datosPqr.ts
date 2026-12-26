import { useState, type FormEvent } from "react";
import { useResolver } from "./consultas";
import { ErrorApi } from "./errores";
import { TEXTO_ERROR, TEXTOS_NUEVA_PQR as T } from "./textosPqr";

// Lo que comparten el registro y la corrección de una PQR, sin pintar (los campos están en `CamposPqr.tsx`).

/** Opción «Elige…» y «No es de ninguna cuenta»: valores de pantalla que nunca viajan. */
export const ELIGE = "elige";
export const NINGUNA = "ninguna";

export const opciones = (mapa: Record<string, string>) => [
  { valor: ELIGE, texto: T.elige },
  ...Object.entries(mapa).map(([valor, texto]) => ({ valor, texto })),
];

/** Un rechazo de la API junto a su campo, por el nombre que ella da o por el código; `null` si no es de ninguno. */
export function rechazoDeCampo<C extends string>(e: unknown, mapa: Record<string, C>) {
  if (!(e instanceof ErrorApi)) return null;
  const nombre = [e.message, ...Object.keys(e.campos)].find((n) => mapa[n]);
  return nombre ? { campo: mapa[nombre]!, texto: TEXTO_ERROR[e.message] ?? e.campos[nombre] } : null;
}

/** El valor declarado solo se pide en un reclamo por pérdida o daño. */
export const llevaValor = (clase: string, quePaso: string) =>
  clase === "RECLAMO" && (quePaso === "PERDIDA" || quePaso === "DANO");

/** Envío elegido y su búsqueda, en todas las cuentas. Un único resultado queda elegido sin más pasos. */
export function useBuscadorEnvio(inicial: string | null, alCambiar: () => void) {
  // Mientras no se elija otra cosa sigue a `inicial`: una ficha recargada no queda pisada por lo que había al abrir.
  const [elegido, setEnvioId] = useState<string | null | undefined>(undefined);
  const envioId = elegido === undefined ? inicial : elegido;
  const [texto, setTexto] = useState("");
  const [ref, setRef] = useState("");
  const resolucion = useResolver(ref, undefined, true);
  const unico = resolucion.data?.resultado === "ENCONTRADO" ? resolucion.data.candidatos[0]?.envio_id : undefined;

  function elegir(id: string | null) {
    setEnvioId(id);
    setRef("");
    setTexto("");
    alCambiar();
  }
  // Al pintar y no en un efecto: al vaciar `ref`, `unico` desaparece y no se repite.
  if (unico !== undefined) elegir(unico);

  function buscar(e: FormEvent) {
    e.preventDefault();
    const nueva = texto.trim();
    if (nueva === "") return;
    // La misma referencia otra vez (tras un fallo de red) vuelve a preguntar.
    if (nueva === ref) void resolucion.refetch();
    else setRef(nueva);
  }

  return { envioId, texto, setTexto, resolucion, buscar, elegir };
}
