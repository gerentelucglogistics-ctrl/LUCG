// Pruebas del CSV privado de la compuerta H1 (e2e/compuerta-csv.ts). Datos sintéticos; sin dependencias:
//   node --test scripts/tests/compuerta-csv.test.ts      (Node 24 quita los tipos de TypeScript solo)
import assert from "node:assert/strict";
import { test } from "node:test";
import { filaCompleta, leerCsv, normalizarDa, parsearCsv, revisarPendientes } from "../../e2e/compuerta-csv.ts";

const CABECERA = "nombre,tipo_documento,numero_documento,da,no_liquidable_motivo,tarifa";

// Como el CSV de 1.4: nombre y DA, sin documento (DA ya confirmados en dev). Más un DA completo y uno con motivo.
const CSV = [
  CABECERA,
  "Repartidor Uno,,,DA Ruta Uno,,",
  "Repartidor Dos,,,DA Ruta Dos,,",
  'Repartidor Tres,CC,"1000",DA  Ruta Tres,,',
  ",,,DA Prueba,cuenta de pruebas,",
].join("\r\n");

test("parsearCsv: BOM, comillas dobles, CRLF y filas vacías", () => {
  const filas = parsearCsv('\uFEFFa,b\r\n"x,""y""",z\r\n\r\n');
  assert.deepEqual(filas, [["a", "b"], ['x,"y"', "z"]]);
});

test("normalizarDa: sin acentos, espacios simples y minúsculas", () => {
  assert.equal(normalizarDa("  DA  Apartadó\tNorte "), "da apartado norte");
});

test("leerCsv no valida filas: acepta repartidores sin documento", () => {
  const mapa = leerCsv(CSV);
  assert.equal(mapa.size, 4);
  assert.equal(filaCompleta(mapa.get("da ruta uno")!), false);
  assert.equal(filaCompleta(mapa.get("da ruta tres")!), true);
  assert.equal(filaCompleta(mapa.get("da prueba")!), true);
});

test("leerCsv falla con otra cabecera o sin DA", () => {
  assert.throws(() => leerCsv("nombre,da\nx,y"), /cabecera/);
  assert.throws(() => leerCsv(`${CABECERA}\nSolo Nombre,,,,,`), /ningún DA/);
});

test("revisarPendientes: sin pendientes no revisa ninguna fila", () => {
  assert.doesNotThrow(() => revisarPendientes(leerCsv(CSV), []));
});

test("revisarPendientes: pendientes con fila completa o motivo pasan", () => {
  assert.doesNotThrow(() => revisarPendientes(leerCsv(CSV), ["DA RUTA TRES", "DA Prueba"]));
});

test("revisarPendientes: DA pendiente sin fila falla con el conteo y sin el DA", () => {
  assert.throws(
    () => revisarPendientes(leerCsv(CSV), ["DA Ruta Tres", "DA Nueva Uno", "DA Nueva Dos"]),
    (e: Error) => e.message === "DA pendientes sin fila en el CSV privado: 2",
  );
});

test("revisarPendientes: DA pendiente con fila incompleta falla con el conteo y sin nombres", () => {
  assert.throws(
    () => revisarPendientes(leerCsv(CSV), ["DA Ruta Uno", "DA Ruta Dos", "DA Ruta Tres"]),
    (e: Error) => /fila incompleta.*: 2$/.test(e.message) && !/Repartidor (Uno|Dos)|ruta (uno|dos)/i.test(e.message),
  );
});

test("revisarPendientes: tipo de documento fuera del catálogo es incompleto", () => {
  const csv = leerCsv(`${CABECERA}\nAlguien,DNI,123,DA X,,`);
  assert.throws(() => revisarPendientes(csv, ["DA X"]), /fila incompleta.*: 1$/);
});

test("leerCsv falla, con el conteo y sin el DA, si dos filas dan el mismo DA normalizado", () => {
  const repetido = [CABECERA, "Uno,,,DA Apartadó,,", ",,,da  apartado,motivo,"].join("\n");
  assert.throws(() => leerCsv(repetido), (e: Error) => e.message === "DA repetidos en el CSV privado: 1");
});

test("filaCompleta: un nombre heredado del prototipo no es un tipo del catálogo", () => {
  for (const tipo of ["constructor", "toString", "__proto__"]) {
    assert.equal(filaCompleta({ nombre: "X", tipo, numero: "1", motivo: "" }), false);
  }
});
