// @vitest-environment node
import { describe, expect, it } from "vitest";
import * as recepcion from "./recepcion";

// D-08: los datos falsos que se conservan (recepción por escaneo, H2) respetan el glosario. Los de tablero, envíos,
// importaciones, equivalencias y liquidación se borraron en 1.5 (D-03): esas pantallas ya son reales.
function textos(valor: unknown, salida: string[] = []): string[] {
  if (typeof valor === "string") salida.push(valor);
  else if (Array.isArray(valor)) valor.forEach((v) => textos(v, salida));
  else if (valor && typeof valor === "object")
    Object.entries(valor).forEach(([k, v]) => {
      salida.push(k);
      textos(v, salida);
    });
  return salida;
}

describe("datos falsos de la recepción del prototipo", () => {
  it("ningún texto dice «paquete» ni «cliente» a secas", () => {
    const todos = textos(recepcion);
    expect(todos.length).toBeGreaterThan(10);
    for (const t of todos) {
      expect(t, t).not.toMatch(/paquete/i);
      expect(t, t).not.toMatch(/\bclientes?\b/i);
    }
  });

  it("la recepción tiene resultado para cada guía de la relación", () => {
    for (const guia of recepcion.RELACION_LLEGADA) expect(recepcion.RESULTADOS_ESCANEO[guia]).toBe("coincide");
    expect(Object.values(recepcion.RESULTADOS_ESCANEO)).toEqual(
      expect.arrayContaining(["no-en-relacion", "no-reconocida"]),
    );
  });
});
