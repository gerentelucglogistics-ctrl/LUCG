import { describe, expect, it } from "vitest";
import { cn } from "./utils";

describe("cn con tokens propios", () => {
  it.each([
    [["rounded-control", "rounded-full"], "rounded-full"],
    [["rounded-full", "rounded-tarjeta"], "rounded-tarjeta"],
    [["shadow-tarjeta", "shadow-dialogo"], "shadow-dialogo"],
    [["h-tactil", "h-tactil-pwa"], "h-tactil-pwa"],
    [["text-ink", "text-sm"], "text-ink text-sm"],
    [["bg-grupo-entregados-fondo", "bg-white"], "bg-white"],
    [["outline-foco", "outline-navy-700"], "outline-navy-700"],
  ])("cn(%j) = %s", (entradas, esperado) => {
    expect(cn(...entradas)).toBe(esperado);
  });
});
