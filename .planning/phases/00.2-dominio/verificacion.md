# Verificación · Fase 0.2 Dominio

Fecha (UTC): 2026-12-02 · Rama: `fase/00.2-dominio` → `dev`

> D-22: evidencia = URLs de runs, PR y hashes; sin nombres ni montos.

| Criterio | Evidencia |
|----------|-----------|
| Acta firmada | Aprobada por el desarrollador el 2026-12-02 (D-05 enmendada: sin firma de gerencia). SHA-256 `44e993f892ab81087a51f70bc8280d0ba6a50741c58f063e89c0e7be61cdf913` del PDF generado desde el commit `822d796`; PDF fuera del repo (D-22) |
| Riesgos abiertos al firmar | 25 (ver docs/dominio/riesgos-abiertos.md); pasan, como defaults adoptados, a la especificación de 1.1 |
| Coherencia del dominio | `dominio_check.py --cierre` OK |
| Fixtures IMILE | test_fixtures_imile.py sin skip; verificación de fuga = 0 (plan 09) |
| Seed | test_seed_catalogos.py verde tras db reset |
| Alcance | estados, transiciones, catálogos y reglas aprobados en 0.2; pantallas se firman en 0.3 |
| Revisión de la fase | `/simplify` y `/code-review` del orquestador sobre los planes 08-11; resultado en 822d796 |
| Dev | PR https://github.com/gerentelucglogistics-ctrl/LUCG/pull/18 fusionado por el bot (`gh pr view 18 --json mergedBy,state` = `["lucglogisticsbot","MERGED"]`); run de Despliegue a dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/46992867107 en `success`; MERGE_SHA `2eb0c38f0a0697b7e8a1ab98e53c5aa7a5b47738` |
| Desviación de CI | e2e-preview: Vercel omitió el commit vacío 09c976d (Not affected); el desarrollador forzó el build del preview por API; backlog: respaldo de preview por rama en CI (fase nueva) |
