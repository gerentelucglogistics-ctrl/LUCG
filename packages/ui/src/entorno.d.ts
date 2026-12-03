// Subconjunto de los tipos de vite/client que usa el paquete (las apps Vite y Vitest definen import.meta.env).
// Se declara aquí para no agregar vite como dependencia; se fusiona sin conflicto con vite/client.
interface ImportMetaEnv {
  readonly DEV: boolean;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
