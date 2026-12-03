// Los 9 grupos del panel de docs/dominio/estados.md, en kebab-case. Los calcula la API; las apps solo los reciben.
export const GRUPOS_PANEL = [
  "por-recibir",
  "en-inventario",
  "asignados",
  "en-ruta",
  "con-novedades",
  "devueltos-bodega",
  "en-devolucion",
  "entregados",
  "cerrados",
] as const;

export type GrupoPanel = (typeof GRUPOS_PANEL)[number];
