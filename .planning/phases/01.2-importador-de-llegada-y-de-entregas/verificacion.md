# Verificación en dev — fase 1.2 Importador de llegada y de entregas

**Fecha:** 2026-12-05 · **Rama:** `fase/01.2-importador-imile` · **Veredicto gsd-verifier:** passed (5/5 criterios; criterio 5 con override aceptado por el desarrollador; `01.2-VERIFICATION.md`)

## Ciclo 1: código

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/36 (CI verde) |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` (vía `scripts/cierre-fase.sh`) |
| Commit de fusión (release Sentry) | `10cbe0b3df5e4652df52cee15f2b67ac0007a822` |
| Despliegue a dev con pruebas en dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47422057689 |
| e2e-dev | Playwright `dev` con `importaciones-api` (E2E IMILE: COMPLETADA, 13 filas, 0 errores) y Schemathesis en verde en el mismo run |

Nada contra prod ni `main`: sin `supabase db push` remoto, sin `gh pr merge` a mano, sin PR a `main`.

## Base de dev (MCP de Supabase, solo lectura)

```
última migración: 20261205000000 (0006 importaciones)
bucket importaciones: privado (public=false, file_size_limit=10485760)
RLS: app.importaciones = true · app.importacion_filas = true
```

### Cuentas IMILE de dev (plan 09, SQL idempotente en `01.2-09-SUMMARY.md`)

| id | nombre | uso |
|----|--------|-----|
| `04d83fc5-6580-454e-9ed8-09cc5f9016d7` | IMILE | carga del mes privado (este documento) |
| `5ea34888-5d79-44a0-a696-5b4a09ef243d` | E2E IMILE | e2e-dev (`E2E_CUENTA_IMILE` del entorno dev de GitHub) |

Ambas con contrato SUBCONTRATISTA desde 2026-11-04, `plazo_dias = 2`, `plazo_corte = fin_de_dia` (G-02, por confirmar con LUCG).

## Carga del mes privado (criterio 5, D-02) — datos reales

Archivos reales de la carpeta privada de LUCG (nunca en el repo; `git ls-files '*.xlsx'` solo lista fixtures anonimizadas).
Cargados con el CLI del conector (mismo servicio que el endpoint: `crear_importacion` + `procesar_importacion`) en el
entorno del servicio `api` de dev (`scripts/railway-dev.sh run --service api`, token de proyecto de dev; `APP_ENV=dev`
comprobado antes de cargar). Solo conteos; ningún valor de celda.

| Orden | Archivo | Importación | Estado | total | creadas | aplicadas | repetidas | conflictos | errores | sin_llegada_registrada | fuera_cobertura |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | llegada del mes | `f1dd429e-3619-404a-a1e0-76a86e1228b2` | COMPLETADA | 219 | 219 | 0 | 0 | 0 | 0 | 0 | 1 |
| 2 | entregas del día | `8488ea13-c367-495d-8aa8-82841e0bc89a` | COMPLETADA | 13 | 0 | 13 | 0 | 0 | 0 | 0 | 0 |
| 3 | entregas del mes | `8622c90d-3274-47aa-ba02-c291f48d46c7` | COMPLETADA | 1586 | 1586 | 0 | 0 | 0 | 0 | 1586 | 11 |

- Base de dev tras la carga (cuenta IMILE): 1 805 envíos (219 + 1 586), 219 eventos `IMILE_LLEGADA`, 1 599 `IMILE_ENTREGA` (13 + 1 586). Cuadra con los reportes por fila (`importacion_filas`: 219 creada, 13 aplicada, 1 586 creada).
- Idempotencia: reejecutar el archivo del día devolvió la misma importación `8488ea13…` (misma Idempotency-Key = sha256(sha256 + cuenta)), sin eventos nuevos.
- **Pitfall 4 (otra hora entre el archivo del día y el del mes): 0 conflictos, pero no medible con estos archivos.** El mes no comparte guías con el día ni con la llegada (0 repetidas, 0 aplicadas). Las 13 entregas del día cayeron sobre envíos de la llegada. La medida real queda para la primera carga diaria que se solape con un mes (1.3, controles de calidad); las pruebas del conector cubren el caso con fixtures.
- `sin_llegada_registrada = 1586`: el mes llegó sin su llegada (D-09: la entrega crea el envío y queda la marca). `fuera_cobertura`: 1 en la llegada, 11 en el mes (municipios fuera de Urabá según el catálogo; los revisa 1.3).
- Tiempo: 48 min para 1 586 filas desde la máquina del desarrollador (cerca de 1,8 s por fila por el pooler). El camino normal (endpoint 202 + worker junto a la base en Railway) no paga esa latencia. Las cargas grandes siguientes van por el endpoint (`just importar-imile-dev`).

## Pruebas locales y cobertura (plan 09)

- `just test`: 1003 pruebas. Cobertura global 99,18 %, `app/modules/envios` 99 %, `app/modules/conectores/imile` 99 % (gates 70/90/90).
- `just test-scripts`, `just lint` (ruff, mypy strict, pnpm typecheck/lint/test), `scripts/glosario.py --check`: en verde.
- Regla 3: `grep -rniE 'insert into app\.eventos|update app\.envios' apps/api/app/modules/conectores` vacío.

## /simplify y /code-review (plan 09)

- `/simplify` (commit `61dac18`): predicado `conexion_caida` y `fijar_contexto` únicos en `core/db.py`, `contrato_vigente` público, `utc_iso` único, fixtures compartidas. Omitidos a backlog en `01.2-09-SUMMARY.md`.
- `/code-review` high: 4 hallazgos `important` corregidos (datos de filas fuera de Sentry, lock por importación, carrera de Idempotency-Key, CLI que dejaba PROCESANDO) y 2 `nit` corregidos; 2 `nit` a backlog (reabrir FALLIDA con la misma clave; `hora_local` se conserva por la regla 7).

## Herramienta nueva

`scripts/railway-dev.sh`: corre el CLI de Railway con el token de proyecto de dev leído del llavero (`railway-lucg-dev-deploy`), sin imprimirlo; rechaza cualquier argumento que mencione prod. Permiso `allow` en `.claude/settings.local.json` (personal, ignorado por git).

## Pasos humanos para promover-prod

El agente no toca prod (regla 9). Antes o durante `just promover-prod "<título>"`:

1. Railway prod, servicio `worker`: cargar `SUPABASE_SERVICE_KEY` (el worker sube y lee originales en Storage) y confirmar `SENTRY_DSN`. Sin la clave, el job `procesar_importacion_imile` falla al leer el original.
2. Aprobar el despliegue en el entorno `prod` (jaras97).
3. No importar en prod hasta crear la cuenta IMILE de prod con su contrato real (fórmula de multas, valor por perdido, plazo confirmado). Eso llega con 1.4/1.5; 0006 llega a prod con tablas y bucket vacíos.

## Supuestos por confirmar con LUCG

- Plazo IMILE: 2 días calendario, corte 23:59 (G-02).
- Las 12 filas fuera de cobertura del mes y la llegada: confirmar si esos municipios entran al catálogo de zonas.
