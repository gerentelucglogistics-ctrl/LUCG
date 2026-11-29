# Guía de entrevista — fase 0.2 Dominio

## Propósito

Confirmar o corregir con LUCG el borrador de `docs/dominio/` (estados, transiciones, catálogos, reglas de IMILE,
riesgos abiertos y especificación de la migración 1.1). El agente no entrevista: lo hace el desarrollador. Cada
pregunta de los cuestionarios trae una propuesta por defecto y dice qué punto del documento decide.

## Orden recomendado

1. **Gerencia** (`gerencia-contrato-imile.md`), empezando por pedir el contrato IMILE (G-01): de él salen multas,
   valor por perdido, plazo, intentos y exportaciones.
2. **Bodega** (`bodega.md`).
3. **Coordinación de rutas** (`coordinacion-rutas.md`).
4. **Liquidación** (`liquidacion.md`).

## Qué llevar

- El borrador de `docs/dominio/` impreso o en PDF (generado con `scripts/acta-pdf.sh`).
- Los cuatro cuestionarios.
- Un computador o papel para anotar la respuesta literal.

## Cómo conducir

- Leer la propuesta por defecto y preguntar «¿así es o cómo es?».
- Anotar la respuesta literal, con el ID de la pregunta (por ejemplo `G-02`).
- No discutir pantallas ni diseño: eso se firma en la fase 0.3.
- Una pregunta a la vez; si no saben, anotar «no sabe» y seguir.

## Qué pasa con lo que no se responda

Si LUCG no responde un punto antes de firmar, queda el valor por defecto, editable (D-04), y se anota como riesgo
abierto en `docs/dominio/riesgos-abiertos.md`. No bloquea la firma.

## Flujo de la fase

Borrador → LUCG corrige → respuestas → acta firmada (D-03). La fase queda abierta hasta la firma y puede ocupar
varias sesiones del agente; cada sesión retoma desde `.planning/STATE.md`.

## Qué va a la carpeta privada

El repo es público. Van a la carpeta privada de LUCG (Drive), nunca al repo:

- nombres de repartidores y la lista de los 18 (CSV con una columna `nombre`);
- tarifas, montos de multas y valores por perdido;
- el contrato IMILE o su anexo de niveles de servicio;
- los Excel originales;
- el acta firmada (en el repo solo queda su hash).

Al agente solo se le entregan las decisiones escritas, sin datos personales ni montos. Ejemplo: «la multa es fija
por envío vencido», sin el valor. Cuando un plan necesite un archivo de la carpeta privada, el desarrollador da la
ruta, no el contenido.

## Cómo devolver las respuestas

Un texto por cuestionario, con una línea por pregunta en la forma `ID: respuesta`. Por ejemplo:

```
G-02: calendario, vence al final del día
G-05: sí, 3 intentos en 3 días
```

Las respuestas que contengan nombres o montos se guardan en la carpeta privada y al agente se le entrega solo la
decisión sin esos datos.
