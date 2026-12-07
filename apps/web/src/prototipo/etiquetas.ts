/** Quita `?demo=` de la URL (el «Reintentar» de los estados) y avisa a `useEstadoDemo`. */
export function quitarDemo(
  params: URLSearchParams,
  poner: (siguiente: URLSearchParams, opciones: { replace: boolean }) => void,
): void {
  const siguiente = new URLSearchParams(params);
  siguiente.delete("demo");
  poner(siguiente, { replace: true });
  window.dispatchEvent(new PopStateEvent("popstate"));
}
