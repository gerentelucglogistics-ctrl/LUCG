// Matriz declarativa de las pantallas que se conservan del prototipo de la consola (ingreso y recepción por escaneo, H2)
// y el texto que cada estado debe mostrar. Las demás pantallas de 0.3 se borraron en 1.5 (D-03): son reales y su matriz
// vive en consola-pantallas.ts. La usan prototipo-consola.spec.ts y acta-pantallas.spec.ts.
import { CARGANDO, NO_APLICA, type EsperadoEstado, type EstadoPantalla } from "./matriz-estados";

export { ESTADOS_PANTALLA, NO_APLICA } from "./matriz-estados";

export type PantallaConsola = {
  id: string;
  nombre: string;
  ruta: string;
  estados: Record<EstadoPantalla, EsperadoEstado>;
};

// El aviso sin conexión de la consola difiere del de la PWA; cada matriz declara el suyo.
const SIN_CONEXION = { texto: /Sin conexión\. Los datos pueden estar desactualizados/ };

export const PANTALLAS_CONSOLA: PantallaConsola[] = [
  {
    id: "ingreso",
    nombre: "Ingreso",
    ruta: "/prototipo/consola/ingreso",
    estados: {
      cargando: { texto: "Entrando…" },
      vacio: NO_APLICA,
      error: { texto: "Correo o contraseña incorrectos" },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "recepcion",
    nombre: "Recepción por escaneo",
    ruta: "/prototipo/consola/recepcion",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "Aún no has escaneado envíos" },
      error: { texto: /No pudimos cargar la relación de llegada/ },
      "sin-conexion": { texto: /Confirmar la recepción no está disponible sin conexión/ },
    },
  },
];
