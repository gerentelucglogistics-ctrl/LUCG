---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
current_phase: 00.2
current_phase_name: dominio
current_plan: 1
status: executing
stopped_at: Phase 0.2 context gathered
last_updated: "2026-11-29T21:07:48.770Z"
last_activity: 2026-12-02
progress:
  total_phases: 36
  completed_phases: 2
  total_plans: 39
  completed_plans: 29
  percent: 6
---

# STATE.md — leer al inicio de cada sesión

## Dónde vamos

Hito: H0 Arranque y descubrimiento · Fase en curso: 0.2 Dominio · Estado: borrador de dominio en dev (planes 01-07) y skill IMILE contrastada con los Excel reales (plan 08); faltan cruce confirmado, fixtures, entrevistas y firma (planes 09-11)

## Decisiones vigentes

- Stack fijado (ver CLAUDE.md). ADR-1..8 en docs/adr.
- Un solo repo: el del sitio público, convertido en monorepo; el sitio vive en `apps/site` (ADR-007).
- Ambientes: `dev` (rama `dev`, automático) y `prod` (rama `main`, PR fusionado a mano) (ADR-008).
- ADR-009 (enmienda ADR-008): el bot `lucglogisticsbot` fusiona a dev solo con `scripts/fusionar-dev.sh`; prod con una sola aprobación de jaras97 en el entorno `prod`. Las credenciales de jaras97 siguen en la máquina (riesgo aceptado AR-09, R7).
- GSD: modo yolo, perfil balanced con Opus para decidir/analizar y Sonnet para ejecutar (`.planning/config.json`).
- Identidad visual única en `packages/ui/src/tokens.css`; el sitio público se ajusta a ella.
- IMILE: conciliación por archivos; repartidores siguen en la app de IMILE para esos paquetes.
- App del repartidor: PWA; Capacitor como contingencia si la prueba de 0.3 falla en iPhone.
- Plazo IMILE: 2 días (confirmar si hábiles o calendario en 0.2).

## Bloqueos y pendientes externos

- GitHub: no se pudo crear la organización de LUCG (2026-11-27). El repo sigue en `gerentelucglogistics-ctrl/LUCG`; esa cuenta hace los ajustes de admin. Transferir cuando exista la organización (D-19 enmendada). Revisar el 2027-02-28 (AR-08).
- Token classic del bot vence el 2027-02-26: lo renueva el desarrollador (`gh auth login` en el GH_CONFIG_DIR del bot desde su terminal).
- IMILE: ¿exportaciones de salida a ruta, fallidos y devoluciones? ¿correo automático o API?
- Contrato IMILE: fórmula de multas y valor por perdido.
- Lista de 18 repartidores con nombre exacto en IMILE y tarifa.
- Legal: habilitación postal, política de datos, pólizas.
- Railway: Config as Code (`apps/api/railway.*.json`) es obsoleto en proyectos nuevos; la configuración vive en cada servicio. Migrar a `.railway/railway.ts` como fase nueva (2026-11-27).
- Cuentas de terceros (plan 00.1-10) listas el 2026-11-27; nombres de tokens del llavero en `00.1-10-SUMMARY.md`.
- Confirmar con LUCG: IMILE primero; portal (H5) y finanzas (H6) después del MVP.

## Última verificación en dev

2026-11-29, fase 0.1.1 (guardia normalizada): dev (`6a4820e`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/46292620089, PR #14 fusionado por el bot) verificado; evidencia en `.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md`. Prod sigue en `8e0b133` (2026-11-28).

## Próximo paso

2026-12-02: fase 0.2, planes 01-08 hechos. Plan 08: skill `imile-conector` contrastada con los Excel reales (entregas en hoja `sheet1`), columnas reales clasificadas en el anonimizador y propuesta de cruce en la carpeta privada. IDs de amenaza renumerados (T-02-21..40). Siguiente, trabajo del desarrollador con LUCG:
(a) revisar `repartidores.csv` en la carpeta privada: lo derivó el agente de los DA de los Excel (22 nombres, se esperan 18); quitar a quien no sea de LUCG, dejar el nombre exacto, volver a correr el cruce y marcar `confirmado` en `propuesta-cruce.csv` (desbloquea el plan 09);
(b) confirmar dos clasificaciones: `Label Code` vaciada y `Certificate Type` intacta;
(c) entrevistar a LUCG con `docs/dominio/entrevistas/` y traer las respuestas sin datos personales ni montos (plan 10).
La fase sigue abierta hasta la firma del acta por gerencia (plan 11) y puede ocupar varias sesiones; cada una retoma desde este STATE.md con `/gsd:execute-phase 0.2`. Backlog: Schemathesis en e2e-dev, Railway a `.railway/railway.ts`; menores de /code-review de 0.1.1; automatizar el PR dev→main; guardia de conflicto en el insert del contrato IMILE del seed (preexistente).

<!-- Campos agregados al adoptar GSD (2026-11-26). Las herramientas de GSD leen y escriben estos campos; lo de arriba
     sigue siendo el resumen para personas. -->

## Project Reference

See: .planning/PROJECT.md (updated 2026-11-26)

**Core value:** Nadie en LUCG necesita el chat ni el sistema del aliado para saber dónde está un bulto, quién lo tiene y qué pasó.
**Current focus:** Phase 00.2 — dominio

## Current Position

Phase: 00.2 (dominio) — EXECUTING
Plan: 1 of 11
**Current Phase:** 00.2
**Current Phase Name:** dominio
**Current Plan:** 1
**Total Plans in Phase:** 11
**Status:** Executing Phase 00.2
**Last Activity:** 2026-11-29
**Last Activity Description:** Phase 00.2 execution started

Progress: [░░░░░░░░░░] 0% (0 de 34 fases verificadas en dev)

## Session Continuity

**Last session:** 2026-11-29T19:01:03.739Z
**Stopped at:** Phase 0.2 context gathered
**Resume File:** .planning/phases/00.2-dominio/00.2-CONTEXT.md
