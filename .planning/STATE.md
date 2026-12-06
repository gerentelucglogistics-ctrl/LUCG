---
gsd_state_version: 1.0
milestone: v1.0
milestone_name: milestone
current_phase: 1.4
current_phase_name: equivalencias de repartidor, cargos y liquidación por paquete entregado
current_plan: Not started
status: planning
stopped_at: Fase 1.3 cerrada en dev y verificada (gsd-verifier passed); espera promover-prod
last_updated: "2026-12-06T04:20:17.677Z"
last_activity: 2026-12-06
progress:
  total_phases: 36
  completed_phases: 8
  total_plans: 96
  completed_plans: 96
  percent: 22
---

# STATE.md — leer al inicio de cada sesión

## Dónde vamos

Hito: H1 · Fase 1.3 Pendientes, vencimientos y calidad: cerrada en dev el 2026-12-06 (10/10 planes, 1336 pruebas, cobertura de envíos y del conector 99 %; resumen del mes en dev cuadrado contra SQL independiente en T = 2026-12-06T03:45Z: 206 pendientes en 6+, 206 vencidos, 13 tarde, 1 586 sin plazo; hallazgos de 14/14 días), gsd-verifier passed (5/5). Fase 1.2 cerrada en dev, aún sin promover a prod. Siguiente: `just promover-prod "H1 / 1.3 Pendientes, vencimientos y calidad"` (lleva 1.2 y 1.3 en el mismo PR dev → main).

## Decisiones vigentes

- Stack fijado (ver CLAUDE.md). ADR-1..8 en docs/adr.
- Un solo repo: el del sitio público, convertido en monorepo; el sitio vive en `apps/site` (ADR-007).
- Ambientes: `dev` (rama `dev`, automático) y `prod` (rama `main`, PR fusionado a mano) (ADR-008).
- Fase 1.2: importación IMILE por endpoint 202 + worker (procrastinate) o CLI con el mismo servicio; original en Storage privado; Idempotency-Key = sha256(sha256 + cuenta); reporte por fila reanudable (ADR-014).
- Fase 1.1: modelo por eventos con proyección protegida por triggers (ADR-011), catálogos por migración idempotente (ADR-010), `registrar_evento` único escritor, API de lectura `/api/v1/envios`.
- ADR-013 (enmienda ADR-009): el bot lleva dev a main con `scripts/promover-prod.sh` al cerrar cada fase; el único paso humano es aprobar prod con jaras97.
- ADR-012: `app.tarifas_repartidor` sin cuenta_id (tabla interna, L-03), excepción acotada a la regla 1.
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

- Fase 1.3: seguimiento calculado al momento con `ahora` inyectado (D-01, D-18); hallazgos de calidad en tabla derivada recalculable con huella y marca de agua, periódico `revisar_calidad` cada 15 min (ADR-015); multa y flete en null hasta que gerencia confirme (D-09).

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
- Dominio (1.1): IMILE_LLEGADA sobre un envío creado por RELACION_IMPORTADA (GUIA_CREADA) no tiene fila; hoy cae en la regla general del conector (sin cambio + CONFLICTO_CONECTOR). Diferido a 2.3 (D-10 de 1.2).
- Prueba de campo de la PWA dada por hecha por el desarrollador (2026-12-03) con evidencia parcial: solo escaneo sin red en un iPhone. ADR-003 sigue en «Propuesta» (detalle en `00.3-identidad/verificacion.md`).

## Última verificación en dev

2026-11-29, fase 0.1.1 (guardia normalizada): dev (`6a4820e`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/46292620089, PR #14 fusionado por el bot) verificado; evidencia en `.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md`. Prod sigue en `8e0b133` (2026-11-28).
2026-12-03, fase 0.3 (PR 1): dev (`6626d1d`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47161338029, PR #26 fusionado por el bot, e2e-dev 96 pruebas) verificado; evidencia en `.planning/phases/00.3-identidad/verificacion.md`.
2026-12-04, fase 1.1: dev (`b5a6022`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47299143773, PR #31 fusionado por el bot, e2e-dev 100 pruebas con las 4 de envios-api) verificado; catálogos y migraciones 0004/0005 consultados en la base de dev. Evidencia en `.planning/phases/01.1-modelo/verificacion.md`.
2026-12-04, fase 1.2 (ciclo 1): dev (`10cbe0b`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47422057689, PR #36 fusionado por el bot, e2e-dev con `importaciones-api`) verificado.
2026-12-05, fase 1.2 (mes real): llegada 219, día 13 y mes 1 586 filas cargados en la cuenta IMILE de dev, todos COMPLETADA con 0 errores y 0 conflictos (sin guías compartidas, Pitfall 4 sin medir). Evidencia en `.planning/phases/01.2-importador-de-llegada-y-de-entregas/verificacion.md`.
2026-12-06, fase 1.3 (ciclo 1): dev (`75666f7`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47603935890, PR #39 fusionado por el bot, e2e-dev 108 pruebas con las 5 de `seguimiento-api`) verificado; migración 0007 en dev; cuadre del mes y hallazgos en `.planning/phases/01.3-pendientes-vencimientos-multa-y-calidad/verificacion.md`.
2026-12-04, prod: PR #33 (0.1.1–1.1) fusionado por la cuenta LUCG y aprobado por jaras97; deploy-prod https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47385183636 en verde (migraciones, API y worker, humo, Sentry). Prod en `1f0cff0`.

## Próximo paso

2026-12-02: fase 0.2 cerrada en dev con el acta aprobada por el desarrollador (solo hash en `.planning/phases/00.2-dominio/verificacion.md`). Los 25 riesgos abiertos pasan, como defaults adoptados, a la especificación de 1.1.
2026-12-03: fase 0.3 planeada (19 planes, 8 oleadas; 17 y 18 con pasos humanos: prueba en teléfonos reales y aprobación del acta de pantallas). Siguiente: `/clear` y `/gsd:execute-phase 0.3`. Pendiente humano previo: fusionar dev → main de 0.2 (ADR-009). Backlog: respaldo de preview por rama en CI (Vercel omite commits que no tocan sus proyectos y e2e-preview falla; fase nueva), Schemathesis en e2e-dev, Railway a `.railway/railway.ts`; menores de /code-review de 0.1.1; automatizar el PR dev→main; guardia de conflicto en el insert del contrato IMILE del seed (preexistente).
2026-12-03: planes 01-16 de 0.3 ejecutados; PR 1 en dev. Siguiente: plan 17 (prueba de campo en teléfonos, humano) y plan 18 (aprobar acta de pantallas desde dev, humano); luego plan 19 (cierre final).
2026-12-03: fase 0.3 cerrada en dev. Acta de pantallas aprobada (SHA-256 en `verificacion.md`); prueba de campo parcial por decisión del desarrollador. Siguiente paso humano: fusionar dev → main con la cuenta LUCG y la aprobación de jaras97. La migración 0003 llega a prod con tablas y bucket vacíos, y el router de prueba no se monta en prod. Luego `/clear` y `/gsd:discuss-phase 0.4`.
2026-12-03: fase 0.4 cerrada en dev (8 planes, 5 oleadas). Acta legal aprobada (SHA-256 en `verificacion.md`); `legal_check.py` en CI. Siguiente paso humano: el desarrollador fusiona dev → main con la cuenta LUCG y jaras97 aprueba prod (ADR-009). Luego `/clear` y `/gsd:discuss-phase 1.1`, que lee `docs/legal/impacto-por-fase.md`. Backlog de la revisión: conectar `legal_check.py --cierre` a `cierre-fase.sh`, ampliar C8 (celulares y montos con formato), decidir si las preguntas GL/CT entran al PDF del acta.

2026-12-04: fase 1.1 cerrada en dev (10 planes, 7 olas; gsd-verifier passed). Siguiente paso humano: el desarrollador fusiona dev → main con la cuenta LUCG y jaras97 aprueba prod (ADR-009); 0004 y 0005 llegan a prod con catálogos y contrato real pendiente (1.4/1.5). Luego `/clear` y `/gsd:discuss-phase 1.2`, con las preguntas de dominio de este archivo (IMILE_LLEGADA sobre GUIA_CREADA o tras IMILE_ENTREGA). Backlog de 1.1: mover `HoraUTC` a `app/core` cuando lo use otro módulo; el nivel `referencia` del resolvedor no filtra por tipo; generalizar `fecha_limite` con el conector.

2026-12-04: prod al día con 1.1. Fase 1.1.1 (ADR-013): `promover-prod.sh`; pendiente humano único y de una vez: la cuenta LUCG cambia la regla de `main` a PR obligatorio con checks (ver ADR-013). Luego `/clear` y `/gsd:discuss-phase 1.2`.

2026-12-05: fase 1.2 cerrada en dev (10 planes, 7 olas; gsd-verifier passed con override del criterio 5). Siguiente: `just promover-prod "H1 / 1.2 Importador IMILE"` con los pasos humanos de `verificacion.md` (cargar `SUPABASE_SERVICE_KEY` en el worker de prod; jaras97 aprueba prod). Luego `/clear` y `/gsd:discuss-phase 1.3`. Backlog de 1.2: los omitidos de /simplify y /code-review en `01.2-09-SUMMARY.md`; medir Pitfall 4 con la primera carga diaria solapada; confirmar con LUCG los 12 envíos fuera de cobertura. `scripts/railway-dev.sh` da acceso de solo dev al entorno de Railway.

2026-12-05: contexto de la fase 1.3 capturado (D-01..D-18) en la rama `fase/01.3-pendientes-y-calidad`: vencimiento contra la hora actual con aviso de la última entrega importada; entregados tarde aparte; sin llegada = «sin plazo»; multa sobre vencidos y tarde (FIJO_POR_DIA con día iniciado; `flete_por_envio` null); hallazgos de calidad en una tabla derivada recalculable con umbrales en `contratos.reglas.controles_calidad`; API de lectura + .xlsx para coordinador. Siguiente: `/clear` y `/gsd:plan-phase 1.3`. Sigue pendiente `just promover-prod` de 1.2.

2026-12-06: fase 1.3 cerrada en dev (10 planes, 6 olas; ciclo 1 PR #39, ciclo 2 de documentos). Resumen del mes en dev cuadrado con SQL independiente (D-17) y hallazgos de calidad de los 14 días por el periódico; multa en null con «por confirmar: gerencia» (D-09). Siguiente: gsd-verifier (sesión principal) y, con passed, marcar 1.3 en la lista del hito; luego `just promover-prod "H1 / 1.3 Pendientes, vencimientos y calidad"` (1.2 aún no está en prod: va en el mismo PR dev → main; siguen sus pasos de prod del worker) con la aprobación de jaras97; luego `/clear` y `/gsd:discuss-phase 1.4`. Backlog de 1.3 (`verificacion.md` § Deuda): code-review 5 (`_HECHOS` sin filtros en SQL), 6 (`_AVISO` lee `app.importaciones`, ADR-006), 7 (`rango=6+` sin codificar; nombre `FalloImportacion`); solape del worker al desplegar (TaskNotFound, se repite al promover); `just gen-client` frágil con el puerto 8000 ocupado; límite residual de la marca de agua (ADR-015); preguntas A1–A3 para gerencia (fórmula PORCENTAJE_FLETE, redondeo, contrato vigente hoy); borde 23:59 del vencimiento estricto; Pitfall 4 de 1.2 aún sin medir.

2026-12-06: gsd-verifier de 1.3 passed (5/5 criterios, R24 y R25 cubiertos; `01.3-VERIFICATION.md`); 1.3 marcada en la lista del hito. Siguiente: `just promover-prod "H1 / 1.2 y 1.3 Importador, pendientes y calidad"` con la aprobación de jaras97 (lleva 1.2 y 1.3; pasos de prod del worker de 1.2); luego `/clear` y `/gsd:discuss-phase 1.4`.

## Project Reference

See: .planning/PROJECT.md (updated 2026-11-26)

**Core value:** Nadie en LUCG necesita el chat ni el sistema del aliado para saber dónde está un bulto, quién lo tiene y qué pasó.
**Current focus:** Phase 01.3 — pendientes-vencimientos-multa-y-calidad

## Current Position

Phase: 1.4 (equivalencias de repartidor, cargos y liquidación) — POR DISCUTIR; 1.3 verificada (passed)
Plan: 10 of 10
**Current Phase:** 1.4
**Current Phase Name:** equivalencias de repartidor, cargos y liquidación por paquete entregado
**Current Plan:** Not started
**Total Plans in Phase:** 10
**Status:** Ready to plan
**Last Activity:** 2026-12-06
**Last Activity Description:** Phase 01.3 complete, transitioned to Phase 1.4

Progress: [░░░░░░░░░░] 0% (0 de 34 fases verificadas en dev)

## Session Continuity

**Last session:** 2026-12-06T04:00:00.000Z
**Stopped at:** Fase 1.3 cerrada en dev y verificada; espera `just promover-prod` (1.2 + 1.3)
**Resume File:** .planning/phases/01.3-pendientes-vencimientos-multa-y-calidad/verificacion.md
