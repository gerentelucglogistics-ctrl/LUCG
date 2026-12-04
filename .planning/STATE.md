---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
current_phase: 01.1
current_phase_name: modelo
current_plan: 1
status: executing
stopped_at: Phase 1.1 planned (10 plans, 7 waves)
last_updated: "2026-12-04T06:58:29.351Z"
last_activity: 2026-12-04
progress:
  total_phases: 36
  completed_phases: 5
  total_plans: 76
  completed_plans: 66
  percent: 14
---

# STATE.md — leer al inicio de cada sesión

## Dónde vamos

Hito: H0 Arranque y descubrimiento · Fase en curso: 0.4 Legal y contable · Estado: cerrada en dev el 2026-12-03 (8/8 planes). Acta legal aprobada por el desarrollador en nombre de LUCG (solo hash en `.planning/phases/00.4-legal-y-contable/verificacion.md`); 24 riesgos legales abiertos con default. Siguiente fase: 1.1

## Decisiones vigentes

- Stack fijado (ver CLAUDE.md). ADR-1..8 en docs/adr.
- Un solo repo: el del sitio público, convertido en monorepo; el sitio vive en `apps/site` (ADR-007).
- Ambientes: `dev` (rama `dev`, automático) y `prod` (rama `main`, PR fusionado a mano) (ADR-008).
- ADR-009 (enmienda ADR-008): el bot `lucglogisticsbot` fusiona a dev solo con `scripts/fusionar-dev.sh`; prod con una sola aprobación de jaras97 en el entorno `prod`. Las credenciales de jaras97 siguen en la máquina (riesgo aceptado AR-09, R7).
- GSD: modo yolo, perfil balanced con Opus para decidir/analizar y Sonnet para ejecutar (`.planning/config.json`).
- Identidad visual única en `packages/ui/src/tokens.css`; el sitio público se ajusta a ella.
- IMILE: conciliación por archivos; repartidores siguen en la app de IMILE para esos paquetes.
- App del repartidor: PWA; Capacitor como contingencia si la prueba de 0.3 falla en iPhone. ADR-003 sigue en «Propuesta» porque la prueba de campo de 0.3 quedó parcial.
- `repartidor-dev` sin protección de Vercel (excepción de ADR-008, desactivada por el desarrollador en el panel).
- Se retiran en 3.5 el módulo `prueba_campo` de la API, las tablas `app.prueba_campo_*`, el bucket `prueba-campo` y el usuario `e2e-repartidor`.
- Plazo IMILE: 2 días calendario, corte 23:59 (default adoptado G-02, por confirmar con LUCG).
- Aprobaciones de LUCG (2026-12-02, D-05 enmendada): las da el desarrollador en su nombre; no crear pausas para firmas de gerencia.
- Legal (fase 0.4): LUCG opera como subcontratista de operadores postales habilitados; el servicio propio con guía LUCG queda bloqueado hasta obtener la habilitación postal (bloquea la salida a prod de H5). Marco en `docs/legal/`; impacto por fase en `docs/legal/impacto-por-fase.md`.

## Bloqueos y pendientes externos

- GitHub: no se pudo crear la organización de LUCG (2026-11-27). El repo sigue en `gerentelucglogistics-ctrl/LUCG`; esa cuenta hace los ajustes de admin. Transferir cuando exista la organización (D-19 enmendada). Revisar el 2027-02-28 (AR-08).
- Token classic del bot vence el 2027-02-26: lo renueva el desarrollador (`gh auth login` en el GH_CONFIG_DIR del bot desde su terminal).
- IMILE: ¿exportaciones de salida a ruta, fallidos y devoluciones? ¿correo automático o API?
- Contrato IMILE: fórmula de multas y valor por perdido.
- Lista de 18 repartidores con nombre exacto en IMILE y tarifa.
- Legal: respuestas de gerencia (GL-01..GL-09) y contador (CT-01..CT-07) y validación de un abogado; ver docs/legal/riesgos.md.
- Railway: Config as Code (`apps/api/railway.*.json`) es obsoleto en proyectos nuevos; la configuración vive en cada servicio. Migrar a `.railway/railway.ts` como fase nueva (2026-11-27).
- Cuentas de terceros (plan 00.1-10) listas el 2026-11-27; nombres de tokens del llavero en `00.1-10-SUMMARY.md`.
- Confirmar con LUCG: IMILE primero; portal (H5) y finanzas (H6) después del MVP.
- Dominio (1.1): IMILE_LLEGADA sobre un envío creado por RELACION_IMPORTADA (GUIA_CREADA) no tiene fila; hoy cae en la regla general del conector (sin cambio + CONFLICTO_CONECTOR). Confirmar en el discuss de 1.2 (con Open Question 6).
- Regla 1 de CLAUDE.md: `app.tarifas_repartidor` no lleva cuenta_id (decisión L-03, tarifa única para todas las cuentas). Registrar la excepción en un ADR o agregar cuenta_id nullable antes de cerrar 1.1.
- Prueba de campo de la PWA dada por hecha por el desarrollador (2026-12-03) con evidencia parcial: solo escaneo sin red en un iPhone. ADR-003 sigue en «Propuesta» (detalle en `00.3-identidad/verificacion.md`).

## Última verificación en dev

2026-11-29, fase 0.1.1 (guardia normalizada): dev (`6a4820e`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/46292620089, PR #14 fusionado por el bot) verificado; evidencia en `.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md`. Prod sigue en `8e0b133` (2026-11-28).
2026-12-03, fase 0.3 (PR 1): dev (`6626d1d`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47161338029, PR #26 fusionado por el bot, e2e-dev 96 pruebas) verificado; evidencia en `.planning/phases/00.3-identidad/verificacion.md`.

## Próximo paso

2026-12-02: fase 0.2 cerrada en dev con el acta aprobada por el desarrollador (solo hash en `.planning/phases/00.2-dominio/verificacion.md`). Los 25 riesgos abiertos pasan, como defaults adoptados, a la especificación de 1.1.
2026-12-03: fase 0.3 planeada (19 planes, 8 oleadas; 17 y 18 con pasos humanos: prueba en teléfonos reales y aprobación del acta de pantallas). Siguiente: `/clear` y `/gsd:execute-phase 0.3`. Pendiente humano previo: fusionar dev → main de 0.2 (ADR-009). Backlog: respaldo de preview por rama en CI (Vercel omite commits que no tocan sus proyectos y e2e-preview falla; fase nueva), Schemathesis en e2e-dev, Railway a `.railway/railway.ts`; menores de /code-review de 0.1.1; automatizar el PR dev→main; guardia de conflicto en el insert del contrato IMILE del seed (preexistente).
2026-12-03: planes 01-16 de 0.3 ejecutados; PR 1 en dev. Siguiente: plan 17 (prueba de campo en teléfonos, humano) y plan 18 (aprobar acta de pantallas desde dev, humano); luego plan 19 (cierre final).
2026-12-03: fase 0.3 cerrada en dev. Acta de pantallas aprobada (SHA-256 en `verificacion.md`); prueba de campo parcial por decisión del desarrollador. Siguiente paso humano: fusionar dev → main con la cuenta LUCG y la aprobación de jaras97. La migración 0003 llega a prod con tablas y bucket vacíos, y el router de prueba no se monta en prod. Luego `/clear` y `/gsd:discuss-phase 0.4`.
2026-12-03: fase 0.4 cerrada en dev (8 planes, 5 oleadas). Acta legal aprobada (SHA-256 en `verificacion.md`); `legal_check.py` en CI. Siguiente paso humano: el desarrollador fusiona dev → main con la cuenta LUCG y jaras97 aprueba prod (ADR-009). Luego `/clear` y `/gsd:discuss-phase 1.1`, que lee `docs/legal/impacto-por-fase.md`. Backlog de la revisión: conectar `legal_check.py --cierre` a `cierre-fase.sh`, ampliar C8 (celulares y montos con formato), decidir si las preguntas GL/CT entran al PDF del acta.

## Project Reference

See: .planning/PROJECT.md (updated 2026-11-26)

**Core value:** Nadie en LUCG necesita el chat ni el sistema del aliado para saber dónde está un bulto, quién lo tiene y qué pasó.
**Current focus:** Phase 01.1 — modelo

## Current Position

Phase: 01.1 (modelo) — EXECUTING
Plan: 1 of 10
**Current Phase:** 01.1
**Current Phase Name:** modelo
**Current Plan:** 1
**Total Plans in Phase:** 10
**Status:** Executing Phase 01.1
**Last Activity:** 2026-12-04
**Last Activity Description:** Phase 01.1 execution started

Progress: [░░░░░░░░░░] 0% (0 de 34 fases verificadas en dev)

## Session Continuity

**Last session:** 2026-12-04T05:42:43.425Z
**Stopped at:** Phase 1.1 planned (10 plans, 7 waves)
**Resume File:** .planning/phases/01.1-modelo/01.1-01-PLAN.md
