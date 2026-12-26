// Fase 0.3: componentes compartidos por familia (base, consola, pwa). Los tokens de marca están en ./tokens.css.
// Regla: objetivos táctiles >= 44 px (consola) y 48 px (PWA).
export const TAMANO_TACTIL_MIN_PX = 44;
export const TAMANO_TACTIL_PWA_PX = 48;

export * from "./componentes/base";
export * from "./componentes/consola";
export * from "./componentes/pwa";
export * from "./lib/plazo";
export type { GrupoPanel } from "./tipos";
export { cn } from "./lib/utils";
