// @vitest-environment node
import { readFileSync } from "node:fs";
import { ESTADOS_OPERATIVOS, TIPOS_RECEPTOR } from "@lucg/domain";
import { describe, expect, it } from "vitest";
import * as equivalencias from "./equivalencias";
import { ENVIOS_IMILE, ESTADOS, INDICADORES_IMILE } from "./envios";
import * as importaciones from "./importaciones";
import * as liquidacion from "./liquidacion";
import * as recepcion from "./recepcion";

// D-08: los datos falsos solo usan nombres y grupos de docs/dominio (aprobados en 0.2).
const leer = (ruta: string) => readFileSync(new URL(`../../../../../${ruta}`, import.meta.url), "utf-8");
const ESTADOS_MD = leer("docs/dominio/estados.md");
const CATALOGOS_MD = leer("docs/dominio/catalogos.md");
const SKILL_IMILE = leer(".claude/skills/imile-conector/SKILL.md");

const GRUPO_KEBAB: Record<string, string> = {
  "Por recibir": "por-recibir",
  "En inventario": "en-inventario",
  "Asignados a repartidores": "asignados",
  "En ruta": "en-ruta",
  "Con novedades": "con-novedades",
  "Devueltos a bodega": "devueltos-bodega",
  "En devolución": "en-devolucion",
  Entregados: "entregados",
  "Cerrados sin entrega": "cerrados",
};

function celdas(linea: string): string[] {
  return linea.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
}

// Filas de la tabla Markdown cuya primera celda es un código (MAYÚSCULAS o dígitos) dentro de una sección.
function filasDeSeccion(md: string, encabezado: string | null): string[][] {
  let texto = md;
  if (encabezado) {
    const inicio = md.indexOf(`### ${encabezado}`);
    expect(inicio, `sección ${encabezado}`).toBeGreaterThanOrEqual(0);
    const resto = md.slice(inicio + 1);
    const fin = resto.search(/\n#{2,3} /);
    texto = fin === -1 ? resto : resto.slice(0, fin);
  }
  return texto
    .split("\n")
    .filter((l) => l.startsWith("|"))
    .map(celdas)
    .filter((c) => /^[A-Z0-9_]+$/.test(c[0]));
}

const FILAS_ESTADOS = filasDeSeccion(ESTADOS_MD, null).filter((c) => c.length >= 7);
const POR_CODIGO = new Map(FILAS_ESTADOS.map((c) => [c[0], { nombre: c[1], grupo: GRUPO_KEBAB[c[4]] }]));

function textos(valor: unknown, salida: string[] = []): string[] {
  if (typeof valor === "string") salida.push(valor);
  else if (Array.isArray(valor)) valor.forEach((v) => textos(v, salida));
  else if (valor && typeof valor === "object") Object.entries(valor).forEach(([k, v]) => {
    salida.push(k);
    textos(v, salida);
  });
  return salida;
}

const TODOS_LOS_TEXTOS = textos([ENVIOS_IMILE, INDICADORES_IMILE, equivalencias, importaciones, liquidacion, recepcion]);

describe("datos falsos del prototipo coinciden con docs/dominio", () => {
  it("estados.md define los 21 estados con grupo conocido", () => {
    expect(FILAS_ESTADOS.map((c) => c[0]).sort()).toEqual([...ESTADOS_OPERATIVOS].sort());
    for (const { grupo } of POR_CODIGO.values()) expect(grupo).toBeTruthy();
  });

  it("la tabla ESTADOS de envios.ts es la de estados.md (nombre y grupo)", () => {
    for (const codigo of ESTADOS_OPERATIVOS) expect(ESTADOS[codigo], codigo).toEqual(POR_CODIGO.get(codigo));
  });

  it("todo estado y grupo de envíos y eventos existe en estados.md", () => {
    for (const e of ENVIOS_IMILE) {
      const fila = POR_CODIGO.get(e.estado_codigo);
      expect(fila, e.guia_lucg).toBeDefined();
      expect(e.estado_nombre).toBe(fila!.nombre);
      expect(e.grupo).toBe(fila!.grupo);
      expect(e.eventos[0].codigo, "el evento más reciente primero").toBe(e.estado_codigo);
      for (const ev of e.eventos) {
        const f = POR_CODIGO.get(ev.codigo);
        expect(ev.nombre).toBe(f!.nombre);
        expect(ev.grupo).toBe(f!.grupo);
      }
    }
  });

  it("los códigos de tipos de receptor y causas coinciden con catalogos.md; municipios son de cobertura", () => {
    const receptores = filasDeSeccion(CATALOGOS_MD, "tipos_receptor").map((c) => c[0]);
    expect(receptores.sort()).toEqual([...TIPOS_RECEPTOR].sort());
    expect(filasDeSeccion(CATALOGOS_MD, "causas_novedad")).toHaveLength(9);
    const municipios = new Set(
      CATALOGOS_MD.split("### municipios")[1].split("### zonas")[0].split("\n").filter((l) => l.startsWith("| 05")).map((l) => celdas(l)[1]),
    );
    expect(municipios.size).toBe(9);
    for (const e of ENVIOS_IMILE) expect(municipios.has(e.municipio), e.municipio).toBe(true);
    for (const f of liquidacion.LIQUIDACION_MES.filas) for (const d of f.detalle) expect(municipios.has(d.municipio), d.municipio).toBe(true);
  });

  it("las marcas existen en la skill imile-conector o son «Entrega urgente» y «PQR»", () => {
    const usadas = new Set(ENVIOS_IMILE.flatMap((e) => e.marcas));
    expect(usadas.size).toBeGreaterThan(0);
    for (const marca of usadas) {
      if (marca === "Entrega urgente" || marca === "PQR") continue;
      expect(SKILL_IMILE.includes(marca), marca).toBe(true);
    }
  });

  it("ningún texto dice «paquete» ni «cliente» a secas", () => {
    expect(TODOS_LOS_TEXTOS.length).toBeGreaterThan(100);
    for (const t of TODOS_LOS_TEXTOS) {
      expect(t, t).not.toMatch(/paquete/i);
      expect(t, t).not.toMatch(/\bclientes?\b/i);
    }
  });

  it("hay al menos un envío por nivel de semáforo, con fecha límite y tiempo", () => {
    for (const nivel of ["ok", "alerta", "error"] as const) {
      expect(ENVIOS_IMILE.filter((e) => e.semaforo.nivel === nivel).length, nivel).toBeGreaterThan(0);
    }
    for (const e of ENVIOS_IMILE) {
      expect(e.semaforo.fecha_limite_texto.length).toBeGreaterThan(0);
      expect(e.semaforo.tiempo_restante_texto.length).toBeGreaterThan(0);
    }
    expect(ENVIOS_IMILE.length).toBeGreaterThanOrEqual(15);
    expect(new Set(ENVIOS_IMILE.map((e) => e.grupo)).size).toBeGreaterThanOrEqual(5);
  });

  it("los indicadores cuadran con los envíos y los totales de liquidación y cierre con sus filas", () => {
    const pendientes = ENVIOS_IMILE.filter((e) => e.grupo !== "entregados" && e.grupo !== "cerrados");
    expect(INDICADORES_IMILE.pendientes).toBe(pendientes.length);
    expect(INDICADORES_IMILE.proximos_a_vencer).toBe(pendientes.filter((e) => e.semaforo.nivel === "alerta").length);
    expect(INDICADORES_IMILE.vencidos).toBe(pendientes.filter((e) => e.semaforo.nivel === "error").length);
    const { LIQUIDACION_MES, CIERRE_MES } = liquidacion;
    for (const f of LIQUIDACION_MES.filas) expect(f.detalle).toHaveLength(f.envios_entregados);
    const sinEquivalencia = equivalencias.EQUIVALENCIAS_PENDIENTES.reduce((s, q) => s + q.entregas_afectadas, 0);
    expect(LIQUIDACION_MES.entregas_sin_equivalencia).toBe(sinEquivalencia);
    expect(CIERRE_MES.resumen.entregas_sin_equivalencia).toBe(sinEquivalencia);
    expect(CIERRE_MES.resumen.entregados).toBe(LIQUIDACION_MES.filas.reduce((s, f) => s + f.envios_entregados, 0));
    expect(CIERRE_MES.bloqueado_motivo).not.toBeNull();
    for (const r of [importaciones.REPORTE_LLEGADA, importaciones.REPORTE_ENTREGAS]) {
      expect(r.nuevas + r.repetidas + r.con_error).toBe(r.filas_leidas);
      expect(r.errores).toHaveLength(r.con_error);
    }
  });

  it("la recepción tiene resultado para cada guía de la relación", () => {
    for (const guia of recepcion.RELACION_LLEGADA) expect(recepcion.RESULTADOS_ESCANEO[guia]).toBe("coincide");
    expect(Object.values(recepcion.RESULTADOS_ESCANEO)).toEqual(expect.arrayContaining(["no-en-relacion", "no-reconocida"]));
  });
});
