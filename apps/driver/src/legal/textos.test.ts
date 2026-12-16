import { describe, expect, it } from "vitest";
import { HASHES_PUBLICADOS, TEXTOS_LEGALES, VERSION_EMPAQUETADA, clavePublicada, textoPara } from "./textos";

async function sha256(texto: string): Promise<string> {
  const resumen = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(texto));
  return [...new Uint8Array(resumen)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

describe("textos legales empaquetados (A7, T-3.2-57)", () => {
  it("empaqueta la autorización del repartidor y el aviso de privacidad en la versión borrador", () => {
    expect(textoPara("AUTORIZACION_REPARTIDOR", VERSION_EMPAQUETADA)).toBeTruthy();
    expect(textoPara("AVISO_PRIVACIDAD", VERSION_EMPAQUETADA)).toBeTruthy();
    expect(textoPara("AUTORIZACION_REPARTIDOR", "no-existe")).toBeNull();
  });

  it("la autorización menciona la ubicación GPS y que se recoge solo durante la ruta (DP-13)", () => {
    const texto = textoPara("AUTORIZACION_REPARTIDOR", VERSION_EMPAQUETADA)!;
    expect(texto).toMatch(/GPS/);
    expect(texto).toMatch(/solo durante la ruta/);
  });

  it("sin marcadores de plantilla ni textos de subordinación (PR-11)", () => {
    for (const versiones of Object.values(TEXTOS_LEGALES)) {
      for (const texto of Object.values(versiones)) {
        expect(texto).not.toMatch(/\[[A-ZÁÉÍÓÚÑ ]+\]/);
        expect(texto).not.toMatch(/subordinaci|jefe|horario obligatorio/i);
      }
    }
  });

  it("cada hash publicado coincide con el SHA-256 del texto empaquetado", async () => {
    for (const [clave, hash] of Object.entries(HASHES_PUBLICADOS)) {
      const [codigo, version] = clave.split("@");
      const texto = textoPara(codigo, version);
      expect(texto, `falta el texto de ${clave}`).not.toBeNull();
      expect(await sha256(texto!)).toBe(hash);
    }
    expect(clavePublicada("AUTORIZACION_REPARTIDOR", "1")).toBe("AUTORIZACION_REPARTIDOR@1");
  });
});
