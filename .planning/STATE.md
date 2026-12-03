---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
current_phase: 00.3
current_phase_name: identidad
current_plan: 19
status: executing
stopped_at: Fase 0.3 cerrada; pendiente dev → main (humano)
last_updated: "2026-12-03T17:30:47.644Z"
last_activity: 2026-12-03
progress:
  total_phases: 36
  completed_phases: 3
  total_plans: 58
  completed_plans: 55
  percent: 8
---

# STATE.md — leer al inicio de cada sesión

## Dónde vamos

Hito: H0 Arranque y descubrimiento · Fase en curso: 0.3 Identidad · Estado: cerrada en dev el 2026-12-03 (19/19 planes). Acta de pantallas aprobada (solo hash). Prueba de campo parcial y ADR-003 en «Propuesta». Siguiente fase: 0.4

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
- Prueba de campo de la PWA incompleta (2026-12-03, decisión del desarrollador). Solo se probó el escaneo sin red en un iPhone (10/10, sin duplicados). Faltan entregas con firma, foto y GPS, el cierre forzado y el reinicio, las 24 h, el reenvío y el Android. ADR-003 sigue en «Propuesta»: repetir la prueba completa en la fase 0.3.1 (ROADMAP), antes de usar la PWA en ruta real y antes de 3.5 (ver `00.3-identidad/verificacion.md`).

## Última verificación en dev

2026-11-29, fase 0.1.1 (guardia normalizada): dev (`6a4820e`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/46292620089, PR #14 fusionado por el bot) verificado; evidencia en `.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md`. Prod sigue en `8e0b133` (2026-11-28).
2026-12-03, fase 0.3 (PR 1): dev (`6626d1d`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47161338029, PR #26 fusionado por el bot, e2e-dev 96 pruebas) verificado; evidencia en `.planning/phases/00.3-identidad/verificacion.md`.

## Próximo paso

2026-12-02: fase 0.2 cerrada en dev con el acta aprobada por el desarrollador (solo hash en `.planning/phases/00.2-dominio/verificacion.md`). Los 25 riesgos abiertos pasan, como defaults adoptados, a la especificación de 1.1.
2026-12-03: fase 0.3 planeada (19 planes, 8 oleadas; 17 y 18 con pasos humanos: prueba en teléfonos reales y aprobación del acta de pantallas). Siguiente: `/clear` y `/gsd:execute-phase 0.3`. Pendiente humano previo: fusionar dev → main de 0.2 (ADR-009). Backlog: respaldo de preview por rama en CI (Vercel omite commits que no tocan sus proyectos y e2e-preview falla; fase nueva), Schemathesis en e2e-dev, Railway a `.railway/railway.ts`; menores de /code-review de 0.1.1; automatizar el PR dev→main; guardia de conflicto en el insert del contrato IMILE del seed (preexistente).
2026-12-03: planes 01-16 de 0.3 ejecutados; PR 1 en dev. Siguiente: plan 17 (prueba de campo en teléfonos, humano) y plan 18 (aprobar acta de pantallas desde dev, humano); luego plan 19 (cierre final).
2026-12-03: fase 0.3 cerrada en dev. Acta de pantallas aprobada (SHA-256 en `verificacion.md`); prueba de campo parcial por decisión del desarrollador. Siguiente paso humano: fusionar dev → main con la cuenta LUCG y la aprobación de jaras97. La migración 0003 llega a prod con tablas y bucket vacíos, y el router de prueba no se monta en prod. Luego `/clear` y `/gsd:discuss-phase 0.3.1` (prueba de campo completa) o `0.4`.

## Project Reference

See: .planning/PROJECT.md (updated 2026-11-26)

**Core value:** Nadie en LUCG necesita el chat ni el sistema del aliado para saber dónde está un bulto, quién lo tiene y qué pasó.
**Current focus:** Phase 00.3 — identidad

## Current Position

Phase: 00.3 (identidad) — EXECUTING
Plan: 19 of 19
**Current Phase:** 00.3
**Current Phase Name:** identidad
**Current Plan:** 19
**Total Plans in Phase:** 19
**Status:** Ready to execute
**Last Activity:** 2026-12-03
**Last Activity Description:** Phase 00.3 execution started

Progress: [░░░░░░░░░░] 0% (0 de 34 fases verificadas en dev)

## Session Continuity

**Last session:** 2026-12-03T05:44:43.868Z
**Stopped at:** Phase 0.3 UI-SPEC approved
**Resume File:** .planning/phases/00.3-identidad/00.3-UI-SPEC.md
