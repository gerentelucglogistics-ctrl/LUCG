// Identidad del dispositivo para la sesión (skill pwa-offline). crypto.randomUUID exige HTTPS o localhost.
const CLAVE = "lucg.dispositivo_id";

export function obtenerDispositivoId(): string {
  let id = localStorage.getItem(CLAVE);
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem(CLAVE, id);
  }
  return id;
}

type UaData = { getHighEntropyValues?: (k: string[]) => Promise<{ model?: string; platformVersion?: string; platform?: string }>; platform?: string };

function navegador(): string {
  const ua = navigator.userAgent;
  const m = /(Edg|OPR|Firefox|CriOS|FxiOS|Chrome|Version)\/([\d.]+)/.exec(ua);
  if (!m) return ua.slice(0, 80);
  const nombre = { Edg: "Edge", OPR: "Opera", CriOS: "Chrome", FxiOS: "Firefox", Version: "Safari" }[m[1]] ?? m[1];
  return `${nombre} ${m[2]}`;
}

/** Si el navegador no entrega modelo o sistema (iOS), devuelve null para que la lista guiada pida escribirlo. */
export async function datosDispositivo(): Promise<{ modelo: string | null; sistema: string | null; navegador: string }> {
  const ua = (navigator as Navigator & { userAgentData?: UaData }).userAgentData;
  let modelo: string | null = null;
  let sistema: string | null = null;
  if (ua?.getHighEntropyValues) {
    try {
      const v = await ua.getHighEntropyValues(["model", "platformVersion"]);
      modelo = v.model || null;
      sistema = v.platformVersion ? `${ua.platform ?? ""} ${v.platformVersion}`.trim() : null;
    } catch {
      // sin datos: se pedirá escribirlos
    }
  }
  return { modelo, sistema, navegador: navegador() };
}
