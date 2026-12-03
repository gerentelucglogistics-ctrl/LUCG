/// <reference types="vite/client" />
declare const __APP_VERSION__: string;
interface ImportMetaEnv { readonly VITE_APP_ENV: string; readonly VITE_API_URL: string; readonly VITE_SUPABASE_URL: string; readonly VITE_SUPABASE_ANON_KEY: string; readonly VITE_SENTRY_DSN: string }
// packages/ui lee process.env.NODE_ENV (Vite lo reemplaza al compilar); se declara aquí sin cargar los tipos de Node en la app.
declare const process: { env: { NODE_ENV: string } };
