import { createHash } from "node:crypto";
import { renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { claveImportacion, useIntencion } from "./clave";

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

describe("useIntencion", () => {
  const usar = () => renderHook(() => useIntencion()).result.current;

  it("el mismo cuerpo conserva clave y hora; otro cuerpo lleva otra", () => {
    const intencion = usar();
    const primera = intencion({ a: 1 });
    expect(intencion({ a: 1 })).toEqual(primera);
    expect(intencion({ a: 2 }).clave).not.toBe(primera.clave);
  });

  it("olvidada tras un éxito, el mismo cuerpo es otra intención", () => {
    const intencion = usar();
    const { clave } = intencion({ a: 1 });
    intencion.olvidar(clave);
    expect(intencion({ a: 1 }).clave).not.toBe(clave);
  });

  it("olvidar una clave vieja no descarta la intención en curso", () => {
    const intencion = usar();
    const vieja = intencion({ a: 1 }).clave;
    const { clave } = intencion({ a: 2 });
    intencion.olvidar(vieja);
    expect(intencion({ a: 2 }).clave).toBe(clave);
  });
});
