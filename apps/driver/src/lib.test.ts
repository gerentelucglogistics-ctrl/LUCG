import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@supabase/supabase-js", () => ({
  createClient: () => ({ auth: { getSession: async () => ({ data: { session: { access_token: "tok" } } }) } }),
}));
vi.mock("./cola/dispositivo", () => ({ obtenerDispositivoId: () => "disp-1" }));

afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.resetModules();
});

describe("cliente de la API del driver", () => {
  it("cada llamada lleva X-Dispositivo-Id y el token del repartidor", async () => {
    vi.stubEnv("VITE_API_URL", "https://api.prueba/api/v1");
    vi.stubEnv("VITE_SUPABASE_URL", "https://sb.prueba");
    vi.stubEnv("VITE_SUPABASE_ANON_KEY", "anon");
    const fetch = vi.fn<(peticion: Request) => Promise<Response>>(async () => Response.json({ roles: ["repartidor"] }));
    // openapi-fetch toma globalThis.fetch al crear el cliente: se simula antes de importar lib.
    vi.stubGlobal("fetch", fetch);
    const { api } = await import("./lib");

    await api.GET("/api/v1/yo");

    const peticion = fetch.mock.calls[0][0];
    expect(peticion.url).toBe("https://api.prueba/api/v1/yo");
    expect(peticion.headers.get("X-Dispositivo-Id")).toBe("disp-1");
    expect(peticion.headers.get("Authorization")).toBe("Bearer tok");
  });
});
