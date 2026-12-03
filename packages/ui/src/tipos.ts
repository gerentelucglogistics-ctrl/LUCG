// Los 9 grupos del panel de docs/dominio/estados.md, en kebab-case. Los calcula la API; las apps solo los reciben.
export type GrupoPanel =
  | "por-recibir"
  | "en-inventario"
  | "asignados"
  | "en-ruta"
  | "con-novedades"
  | "devueltos-bodega"
  | "en-devolucion"
  | "entregados"
  | "cerrados";
