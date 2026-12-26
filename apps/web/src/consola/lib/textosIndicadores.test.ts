import { describe, expect, it } from "vitest";

import { COMO_SE_CALCULA } from "./textosIndicadores";

describe("cómo se calcula", () => {
  it("«Pendientes al cierre» avisa que no cuenta el día sin terminar", () => {
    const definicion = COMO_SE_CALCULA.find(([nombre]) => nombre === "Pendientes al cierre")?.[1];

    expect(definicion).toMatch(/No cuenta un día que todavía no ha terminado\.$/);
  });
});
