import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import { claveImportacion } from "./clave";

const BYTES = new Uint8Array([1, 2, 3, 250, 0, 77]);
const CUENTA = "11111111-2222-3333-4444-555555555555";

// Misma fórmula que scripts/importar-dev.sh: sha256( hex(sha256(archivo)) + "\n" + cuenta ).
function esperada(bytes: Uint8Array, cuenta: string): string {
  const hex = createHash("sha256").update(bytes).digest("hex");
  return createHash("sha256").update(`${hex}\n${cuenta}`).digest("hex");
}

describe("claveImportacion", () => {
  it("sigue la convención de importar-dev.sh", async () => {
    expect(await claveImportacion(new File([BYTES], "a.xlsx"), CUENTA)).toBe(esperada(BYTES, CUENTA));
  });

  it("es determinista por archivo y cuenta, y cambia con la cuenta", async () => {
    const a = await claveImportacion(new File([BYTES], "a.xlsx"), CUENTA);
    const b = await claveImportacion(new File([BYTES], "otro-nombre.xlsx"), CUENTA);
    const c = await claveImportacion(new File([BYTES], "a.xlsx"), "99999999-2222-3333-4444-555555555555");
    expect(b).toBe(a);
    expect(c).not.toBe(a);
  });
});
