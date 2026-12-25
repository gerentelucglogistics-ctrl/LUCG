# Verificación de la fase 4.2: reporte diario a cuentas y exportación de facturables

Solo ids técnicos, conteos, semillas, tiempos y estados.

## Suite local

2026-12-25, desde `just db-reset` (cadena 0001 a 0030), sobre `a8d41049`, con la revisión de código de la fase aplicada
(`04.2-REVIEW-FIX.md` y `04.2-REVIEW-consola-FIX.md`). Orden: API, siembra del administrador y los repartidores 1 a 17, e2e y
contrato. `just test-scripts`, `just lint`, `pnpm test` y el build corrieron a la vez que la API.

| Comprobación | Resultado |
|---|---|
| API (`pytest --cov`, en ocho grupos) | 7.883 en verde, 3 saltadas, 0 fallos; 7.886 de 7.886 recolectadas |
| Cobertura global | 99 % (17.933 sentencias, 126 sin cubrir) |
| Cobertura `envios` | 99 % (2.697, 8 sin cubrir) |
| Cobertura `reportes` | 99 % (1.600, 4 sin cubrir) |
| Cobertura `conectores/imile` | 99 % (1.466, 4 sin cubrir) |
| Demás umbrales del `justfile` | todos cumplidos |
| `pnpm test` | web 1.302, repartidor 552, ui 87; 0 fallos |
| `just lint` (ruff, formato, mypy, eslint, typecheck) | 0 |
| `just test-scripts` | 0 |
| `pnpm --filter web build` | 0 |
| `pnpm e2e` | 105 en verde, con `reportes.spec`; `cierre_ms=1071` |

Las pruebas de `just test` se corrieron por grupos, con la cobertura combinada al final y los umbrales leídos del `justfile`.
La siembra local se hizo después de la suite de la API y no antes: con esos repartidores,
`test_pendientes_sin_repartidores` falla (`deferred-items.md`).

Migraciones de la fase frente a `origin/dev`: solo `20261226000000_0030_reportes.sql`.

### Contrato de API en local

`scripts/contrato-api.sh local`: **VERDE**. 165 operaciones probadas (15 excluidas), 3.645 casos, **0 respuestas 5xx**, 0
respuestas 401, 36 s, semilla `1364747302`. 41 escrituras con 2xx: `/bodega/clasificacion/lecturas` 14,
`/devoluciones/consulta` 13 (no escribe), `/devoluciones/marcas` 13 (con ids inexistentes solo guarda la clave de
idempotencia) y `/diagnostico/ping` 1. 178 incumplimientos informativos.

## Ciclo 1

`just cierre-fase` el 2026-12-25, de 14:55 a 15:44 de Bogotá.

PR del ciclo 1: #126 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/126), fusionado por `lucglogisticsbot`; SHA de
fusión y release `f2f90bb4ef5548aabe906bed8af7265268bc1ba2`.

| Paso | Run | Resultado |
|---|---|---|
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51839697920 | `cambios`, `guardia`, `api`, `web`, `visual-sitio` y `e2e-preview` en success |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51843649811 | `cambios`, `migraciones / migrar`, `desplegar-api`, `apps`, `sentry`, `sembrar-e2e` y `e2e / verificar` en success |
| e2e-dev (job del mismo run) | mismo run | 163 en verde y 5 saltadas; `cierre_ms=3146` |

- `reportes.spec`: pasaron las dos pruebas de dev. La tercera (CLI con la hora de mañana) es solo local y se saltó.
- Las otras 4 saltadas: una de `driver-sin-red`, una de `login`, una de `rls-externos` y una de `consola-imile`.
- Contrato de API en dev: **VERDE**, 165 operaciones (15 excluidas), 3.645 casos, **0 respuestas 5xx**, 0 respuestas 401,
  192 s de los 240 permitidos, semilla `2532109322`.

### Migración 0030 en dev

El job aplicó `20261226000000_0030_reportes.sql`. Con el MCP de Supabase, solo lectura: `list_migrations` la incluye, y
`reportes_diarios`, `reporte_diario_eventos`, `listas_facturables` y `lista_facturable_envios` tienen **RLS activa**.

### Ensayo del reporte

- `just reportes-dev emitir --cuenta c1c766b8-d934-4c75-8712-8dae9c06d7bb --dia 2026-12-25 --ahora 2026-12-26T07:00:00-05:00`:
  reporte nuevo, con contenido, correo ENVIADA y reconteo **COINCIDE**.
- `just reportes-dev estado --dia 2026-12-24`: 0 reportes.
- `just reportes-dev encendidas`:

```
cuenta=61c4fb0c-0a50-422e-9d9e-c47d49790384 contrato=vigente prueba=si
cuenta=c1c766b8-d934-4c75-8712-8dae9c06d7bb contrato=vigente prueba=si
```

Cuentas encendidas en dev: 2, todas de prueba

IMILE no está en la lista. Las pruebas dejaron programado el apagado de las dos desde el 2026-12-26.

Reporte real esperado: cuenta 61c4fb0c-0a50-422e-9d9e-c47d49790384, día 2026-12-25, después de las 07:00 de Bogotá del 2026-12-26

### Sentry y registros de dev

El job `sentry` registró la release. **La organización de Sentry de LUCG no se pudo consultar desde la sesión**, así que no
está comprobado que no haya errores nuevos en `web`. Sustituto para `api` y `worker`, como en la 4.1, con los registros de
Railway dev: `api`, últimas 5.000 líneas, y `worker`, 304 líneas: 0 trazas, 0 errores y 0 respuestas 5xx.
