# Verificación · Fase 0.4 Legal y contable

Fecha (UTC): 2026-12-03 · Rama: `fase/00.4-legal-y-contable` → `dev`

> D-22: evidencia = URLs de runs, PR y hashes; sin nombres ni montos.

| Criterio | Evidencia |
|----------|-----------|
| Acta firmada | Aprobada por el desarrollador en nombre de LUCG el 2026-12-03 (D-03f; D-05 de 0.2 enmendada). SHA-256 `371ea0681cf866116e9f784702777a3072116ea029e093d7ab43144dad75a00e` del PDF generado con scripts/acta-legal.sh desde el commit `e1a975a`; PDF fuera del repo (D-22) |
| Riesgos abiertos al aprobar | 24 (gerencia 8, contador 3, abogado 13; ver docs/legal/riesgos.md) |
| Coherencia legal | `legal_check.py --cierre` OK |
| Coherencia del dominio | `dominio_check.py` OK |
| Sin PDF | `git ls-files '*.pdf'` vacío |
| Alcance | documentos y especificaciones; sin código de producto ni trámites (PROJECT.md) |
| Revisión de la fase | `/simplify` y `/code-review` del orquestador sobre los planes 01-08; commits `fe393b4` y `0986dca` (ningún documento del acta cambió: el hash sigue valiendo) |
| Dev | PR https://github.com/gerentelucglogistics-ctrl/LUCG/pull/29 fusionado por el bot (`gh pr view 29 --json mergedBy,state`: lucglogisticsbot, MERGED; commit `9bcc2d4`); CI con el job guardia en verde (legal_check.py, legal_check.test.sh, acta-legal.test.sh, dominio_check.py): https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47240362150; despliegue a dev en verde (migraciones, api, apps, sentry, e2e): https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47243021651; sin despliegue de producto que verificar (D-04). Nota: GitHub Actions con rendimiento degradado retrasó el arranque de CI unos 15 min |
