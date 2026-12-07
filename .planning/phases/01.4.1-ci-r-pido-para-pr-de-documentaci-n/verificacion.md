# Verificación en dev — fase 01.4.1 CI rápido para PR de documentación

**Fecha:** 2026-12-07 (UTC) · **Rama:** `fase/01.4.1-ci-rapido-docs` · **Veredicto gsd-verifier:** pendiente
(lo corre la sesión principal; el `[x]` de la fase en la lista del hito espera ese veredicto)

Nada contra prod ni `main`: sin PR a `main`, sin `gh pr merge` a mano; el bot fusionó con `scripts/fusionar-dev.sh`.

## Ciclo 1: código (criterios 2 y 3, rama código)

PR de la fase: toca `.github/`, `scripts/`, `justfile` y `docs/adr/`. El clasificador de `ci.yml` sale de la base (`origin/dev`),
que aún no lo tenía ⇒ `solo_docs=false` por diseño (falla cerrado); el de `deploy-dev.yml` sale del último despliegue, que
tampoco lo tenía ⇒ `solo_docs=false`.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/45 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` |
| Commit de fusión (release Sentry) | `366eb5c0848354d93ba6f8e460f25063b1486011` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47722408164 (success; 00:26:29 → 00:45:02, ~18,5 min) |
| Log de `cambios` (CI) | `solo_docs=false` |
| Checks del PR | `cambios` pass 5 s · `guardia` pass 47 s · `api` pass 4m54s · `web` pass 1m45s · `e2e-preview` pass 11m41s · `visual-sitio` pass 9s |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47724497880 (success; 00:45:19 → 00:52:11, ~7 min) |
| Log de `cambios` (despliegue) | `solo_docs=false` |
| Jobs del despliegue | cambios=success, migraciones / migrar=success, sembrar-e2e=success, apps=success, desplegar-api=success, sentry=success, e2e / verificar=success (ningún job `api`) |

Criterio 2 ✅ (los cinco jobs de antes corren igual, más `cambios`). Criterio 3, rama código ✅.

## Criterio 4

- `git diff --quiet origin/dev -- .claude/ .github/CODEOWNERS scripts/fusionar-dev.sh scripts/promover-prod.sh scripts/auditar-github.sh` sale 0 antes de la fusión: protección, guardia y scripts del bot sin cambios.
- `bash scripts/tests/guardia.test.sh` y `python3 -I scripts/tests/deny_check.py` en verde.
- El CI de push a `dev` y el PR `dev` → `main` corren completos: el clasificador solo actúa en `pull_request` con base `dev`.
- `./scripts/auditar-github.sh` (solo lectura): todo OK salvo `FALLA main: ruleset activo con Restrict updates (D-22)`,
  hallazgo previo e independiente de esta fase (la regla `update` dejó de existir con ADR-013); diferido, en STATE. `dev: sin strict` OMITIDA (sin token admin).

## Ciclo 2: documentación (criterios 1 y 3, rama docs)

PR solo de `.planning/` (este archivo, el SUMMARY del plan 03, ROADMAP y STATE). Clasificador de la base (`origin/dev` =
`366eb5c`, ya con el clasificador) y despliegue clasificado desde el run del ciclo 1 (último iniciado, success).

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/46 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` (2026-12-07T00:55:26Z) |
| Commit de fusión | `1eb4c4c8bcde0542bf44ef1526e2009d71149b97` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47725457097 (success) |
| Log de `cambios` (CI) | `solo_docs=true` |
| Checks del PR (`gh pr checks 46`) | `cambios` pass 6 s · `guardia` pass 44 s · `api`, `web`, `e2e-preview`, `visual-sitio` **skipping** |
| Tiempo de cola del CI | 2 s (creado 00:54:15, primer job 00:54:17) |
| Tiempo de ejecución del CI | 45 s (00:54:17 → 00:55:02); run completo 47 s. Ciclo 1 (código): ~18,5 min |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47725599482 (success; 00:55:29 → 00:55:40, 11 s; ciclo 1: ~7 min) |
| Log de `cambios` (despliegue) | `solo_docs=true` (con "Solo documentación desde 366eb5c" en el resumen del run) |
| Jobs del despliegue | cambios=success; migraciones, desplegar-api, apps, sembrar-e2e, e2e, sentry = **skipped** |

Criterio 1 ✅ (todos los checks requeridos reportan éxito en 47 s, < 2 min, y el bot fusionó; D-14 intacto).
Criterio 3, rama docs ✅ (sin migrar, sin redesplegar la API y sin e2e).

## Resumen de criterios

| Criterio | Estado | Evidencia |
|---|---|---|
| 1. PR solo docs < 2 min y fusionado | ✅ | Ciclo 2: 47 s, PR #46 por el bot |
| 2. PR de código corre los mismos jobs | ✅ | Ciclo 1: `api`, `web`, `e2e-preview`, `visual-sitio`, `guardia` en pass |
| 3. Despliegue: docs sin e2e ni API; código igual | ✅ | Ciclo 2 todo skipped salvo `cambios`; ciclo 1 todo success |
| 4. Protección y guardia sin debilitar | ✅ | Diff vacío de `.claude/` y scripts del bot; push y PR a `main` siempre completos; auditar-github solo con el hallazgo previo `main_ruleset` |

El ciclo 3 (este registro, solo `.planning/`) vuelve a pasar por el camino rápido; sus URLs quedan en el informe de la
sesión, no en el repo.
