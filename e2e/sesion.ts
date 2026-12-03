import type { APIRequestContext } from "@playwright/test";

export const ARCHIVO_SESION = "playwright/.auth/admin.json";

/** Llave de localStorage donde supabase-js guarda la sesión del proyecto. */
export function claveSesion(supabaseUrl: string): string {
  return `sb-${new URL(supabaseUrl).hostname.split(".")[0]}-auth-token`;
}

/**
 * Obtiene la sesión de Supabase por API (nunca llenando el formulario: la contraseña no pasa por una acción de
 * página ni queda en el reporte). Lee E2E_SUPABASE_URL y E2E_SUPABASE_PUBLISHABLE_KEY. No imprime nada.
 */
export async function sesionPorApi(
  request: APIRequestContext,
  { email, password }: { email: string; password: string },
): Promise<Record<string, unknown> & { expires_at: number }> {
  const supabaseUrl = process.env.E2E_SUPABASE_URL;
  const apikey = process.env.E2E_SUPABASE_PUBLISHABLE_KEY;
  if (!supabaseUrl || !apikey) throw new Error("faltan E2E_SUPABASE_URL o E2E_SUPABASE_PUBLISHABLE_KEY");
  const r = await request.post(`${supabaseUrl}/auth/v1/token?grant_type=password`, {
    headers: { apikey },
    data: { email, password },
  });
  if (!r.ok()) throw new Error(`login por API: HTTP ${r.status()}`);
  const sesion = await r.json();
  sesion.expires_at ??= Math.floor(Date.now() / 1000) + sesion.expires_in;
  return sesion;
}
