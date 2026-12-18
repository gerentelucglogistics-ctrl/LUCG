# Verificación — Fase 3.5 Sincronización idempotente, conflictos, bandeja del coordinador

**Fecha:** 2026-12-18 (UTC) · **Rama:** `fase/03.5-sincronizacion` · **Requisitos:** R43 (cierra: conflictos de
sincronización y bandeja del coordinador); compuerta H3 en teléfonos reales (planes 18–20) para R34, R40, R41, R42, R44 y
R45

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main` fuera de
`scripts/promover-prod.sh`, sin `cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo
`select`) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, estados y
enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`: variables de la pila local y usuarios de e2e desechables solo
locales en un archivo del scratchpad de la sesión. Planes 01–16 más las correcciones de la revisión (`03.5-REVIEW.md`:
`f00053fc`, `35a54b2e`, `b771a248`, `5282d4c8`, `927fc9a6`, `746944bf`) en la rama, HEAD `8ed20219`. Sin correcciones
nuevas durante la suite.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; cadena 0001..0028 sobre base limpia, la última `20261220000000_0028_conflictos_sync.sql` |
| `just sembrar-local`, `just sembrar-local-repartidor`, `-2` .. `-17` | exit 0 los dieciocho (administrador y repartidores '', 2..17) |
| `just test` (API) | **6275 passed**, 0 fallidas; cobertura global 99 % (14258 sentencias, 107 sin cubrir; umbral 70 %). Las 5 pruebas que fallaban en local por usuarios de e2e sobrantes (`tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores` y 4 de `tests/test_migracion_0011.py`) pasan tras el reinicio |
| cobertura `app/modules/conflictos` (umbral de CI 100 %, plan 09) | 435 / 0: **100 %**, sin desviación |
| cobertura `app/modules/sync` | 233 / 0: **100 %** |
| cobertura `app/modules/entregas` | 489 / 0: **100 %** |
| cobertura `app/modules/novedades` | 359 / 0: **100 %** |
| cobertura `app/modules/envios` | 2463 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/hojas_ruta` | 1337 / 10: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % |
| cobertura `app/modules/etiquetas` | 273 / 2: 99 % |
| cobertura `app/modules/bodega` | 482 / 0: 100 % |
| cobertura `app/modules/inventario` | 580 / 1: 99 % |
| cobertura `app/modules/vehiculos` | 397 / 1: 99 % |
| cobertura `app/modules/dispositivos` | 258 / 0: 100 % |
| cobertura `app/core/auth.py`, `app/core/permisos.py` | 81 / 1: 99 % |
| `pnpm test` | exit 0; web 787 (53 archivos), driver 552 (36 archivos), ui 84 (8 archivos). Nota: dentro de la primera corrida de `just test`, con `just lint` corriendo a la vez en la misma máquina, 1 prueba de web (`Vehiculos.test.tsx`, «el alta reintenta con la misma Idempotency-Key…») se pasó del límite de 5 s por carga de CPU; `pnpm test` solo, sin carga concurrente, quedó 787/787 |
| `just lint` (ruff, ruff format, mypy, `pnpm lint && pnpm typecheck`) | exit 0 (ruff sin hallazgos, 459 archivos formateados, mypy sin errores en 197 archivos) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 55 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |

### e2e locales

Pila local: API en :8010, worker, web en :5173 y driver en :5174 (build + preview), levantada con un script del
scratchpad que no lee ningún `.env`; detenida al terminar.

| Comando | Resultado |
|---|---|
| `playwright test --project=local e2e/bodega.spec.ts e2e/rutas.spec.ts e2e/cierre-ruta.spec.ts` | **17 passed** (cierre-ruta 8/8) |
| `playwright test --project=local-driver` | **17 passed, 1 skipped** (escenario 6 de `driver-sin-red`, solo WebKit, por diseño); `driver-conflicto-sin-red` **3/3** (entrega sin red con la hoja cerrada → un conflicto en la bandeja, fotos suben; el coordinador lo aplica: ENTREGADO, reenviar no duplica), `driver-entrega-sin-red` 3/3, `driver-novedad-sin-red` 3/3, `driver-sin-red` 6, `driver-hoja` 1, `driver-offline` 1 |
| `playwright test --project=local-driver-webkit` | **16 passed**, 0 saltadas; `driver-conflicto-sin-red` **3/3**, `driver-entrega-sin-red` 3/3, `driver-novedad-sin-red` 3/3, `driver-sin-red` 7 |
