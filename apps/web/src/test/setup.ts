import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

// Sin `globals: true` RTL no limpia solo el DOM entre pruebas.
afterEach(() => cleanup());

// RTL solo lo activa solo con globals; las pruebas usan act() de forma explícita.
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

// Radix (Select, Dialog) usa APIs del navegador que jsdom no trae; algunas pruebas corren en entorno node.
if (typeof Element !== "undefined") {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.setPointerCapture ??= () => {};
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
}
