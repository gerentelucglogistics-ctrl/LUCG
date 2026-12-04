import type { GrupoPanel } from "@lucg/ui";
import type { NivelPlazo } from "./datos/tipos";

// Textos de presentación de los grupos del panel (docs/dominio/estados.md), de las marcas de control
// (skill imile-conector) y del nivel de plazo. Solo traducen códigos que ya vienen en los datos; no derivan
// nada (D-04, D-08).
export const NOMBRE_GRUPO: Record<GrupoPanel, string> = {
  "por-recibir": "Por recibir",
  "en-inventario": "En inventario",
  asignados: "Asignados a repartidores",
  "en-ruta": "En ruta",
  "con-novedades": "Con novedades",
  "devueltos-bodega": "Devueltos a bodega",
  "en-devolucion": "En devolución",
  entregados: "Entregados",
  cerrados: "Cerrados sin entrega",
};

export const NOMBRE_NIVEL: Record<NivelPlazo, string> = {
  ok: "Dentro del plazo",
  alerta: "Próximo a vencer",
  error: "Vencido",
};

const TEXTO_MARCA: Record<string, string> = {
  WEB_SIN_APP: "Entrega desde la web, sin la app",
  SIN_COORDENADAS: "Sin coordenadas",
  MISMO_PUNTO: "Mismo punto de entrega",
  RAFAGA: "Entregas en ráfaga",
  RECEPTOR_OTROS_SIN_NOMBRE: "Receptor sin nombre",
  FUERA_HORARIO: "Fuera de horario",
  OFFLINE_TARDIO: "Registro tardío",
  MUNICIPIO_DISTINTO: "Municipio distinto",
};

/** Las marcas transversales («Entrega urgente», «PQR») ya vienen como texto; las de control, como código. */
export function textoMarca(marca: string): string {
  return TEXTO_MARCA[marca] ?? marca;
}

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
