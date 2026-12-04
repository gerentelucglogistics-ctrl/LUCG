# Guía de preguntas — fase 0.4 Legal y contable

## Propósito

Confirmar o corregir con gerencia y con el contador los puntos legales y contables de `docs/legal/` que no se pueden
resolver con investigación. Las preguntas legales no van a un abogado porque LUCG no tiene uno hoy (D-01, D-02): se
resuelven con la investigación, se adopta un valor por defecto y quedan marcadas para el abogado en
`riesgos.md`. Cada pregunta trae una propuesta por defecto y dice qué archivo decide.

## Orden recomendado

1. **Gerencia** (`gerencia.md`), empezando por GL-01 (habilitación) y GL-02 (clientes directos): de ellas depende el
   riesgo más alto de la fase.
2. Resto de las preguntas de gerencia (GL-03 a GL-09).
3. **Contador** (`contador.md`), CT-01 a CT-07.

## Qué llevar

- El borrador de `docs/legal/` impreso o en PDF (generado con `scripts/acta-legal.sh`, plan 08).
- Los dos cuestionarios.
- Un computador o papel para anotar la respuesta literal.

## Cómo conducir

- Leer la propuesta por defecto y preguntar «¿así es o cómo es?».
- Anotar la respuesta literal con el ID de la pregunta (por ejemplo `GL-02`).
- Una pregunta a la vez; si no saben, anotar «no sabe» y seguir.
- No dar asesoría legal: lo que dependa de una interpretación de la norma queda para el abogado.

## Qué pasa con lo que no se responda

Queda el valor por defecto adoptado, editable (D-05), y una fila abierta en `riesgos.md` con su destinatario
(gerencia, contador o abogado). La fase no espera la respuesta ni se bloquea por ella.

## Qué va a la carpeta privada

El repo es público. Van a la carpeta privada de LUCG, nunca al repo:

- contratos de aliados y sus anexos;
- pólizas y su valor asegurado;
- la lista de activos y los estados financieros;
- nómina, tarifas y pagos a repartidores;
- el NIT, los nombres de personas y los datos de contacto.

Al agente solo se le entregan las decisiones escritas, sin datos personales ni montos.

## Cómo devolver las respuestas

Un texto por cuestionario, con una línea por pregunta en la forma `ID: respuesta`, sin nombres ni montos. Por ejemplo:

    GL-01: no
    CT-02: XLSX genérico

Las respuestas que contengan datos sensibles se guardan en la carpeta privada y al agente se le entrega solo la
decisión.
