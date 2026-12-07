# Verificación en dev — fase 1.4 Equivalencias de repartidor, cargos y liquidación por paquete entregado

**Fecha:** 2026-12-06 (UTC) · **Rama:** `fase/01.4-equivalencias-y-liquidacion` · **Veredicto gsd-verifier:** pendiente
(lo corre la sesión principal; el `[x]` de la fase 1.4 en la lista del hito espera ese veredicto)

Nada contra prod ni `main`: sin migraciones remotas a mano, sin `gh pr merge` a mano, sin PR a `main`. El MCP de Supabase y
`scripts/railway-dev.sh` apuntan solo a dev. Ningún dato personal en el repo: solo conteos, ids técnicos y SQL (T-01.4-54).

## Ciclo 1: código (plan 11)

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/43 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` |
| Commit de fusión (release Sentry) | `3f29a76a476a2c5c87a0e9eac7498e5a3207db1f` |
| CI del commit de fusión | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47700008078 (success) |
| Despliegue a dev (migraciones, apps, API y worker, sembrar-e2e, Sentry, e2e) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47700008095 (success) |
| e2e-dev | 118 pruebas en verde, entre ellas las 10 de `e2e/liquidacion-api.spec.ts` (`liquidacion-api`: equivalencias, repartidores, periodos, resumen, cargos, exportable .xlsx y .csv, 422 de periodo inválido, 404 de equivalencia inexistente, 401) |

Ciclo 2: PR de documentación (verificacion.md, 01.4-VERIFICATION.md con gsd-verifier passed 5/5, cierre en ROADMAP/STATE) fusionado a dev por el bot con scripts/fusionar-dev.sh; URL del PR y del despliegue en STATE.md.

## Base de dev (MCP de Supabase, solo lectura; plan 11)

- Última migración: `20261207000000` (0008).
- RLS activa en `app.cargos` y `app.periodos_liquidacion`.
- Extensión `btree_gist` instalada (tarifas sin solape).
- `repartidores.tarifa_por_entrega` retirada (0 columnas).
- Worker: `procrastinate_jobs` con `generar_cargos` succeeded = 3 y `reconciliar_cargos` succeeded = 1.
- Antes de la carga del plan 12: `app.cargos` = 0, `app.repartidores` = 0.

## Pruebas locales y cobertura (plan 11)

- Reinicio de la base local → `just test`: 1543 pruebas en verde; cobertura global 99 %; `app/modules/envios` 99 %,
  `app/modules/conectores/imile` 99 %, `app/modules/liquidacion` 99 % (los tres gates del 90 % y el 70 % global en verde).
- `just test-scripts`, `just lint`, `glosario --check`, `dominio_check` y `legal_check`: en verde.
- Regla 3 y Pitfall 1: ambos grep vacíos (solo `modules/envios` escribe eventos).
- CLI contra local: `importar-imile` → `cargos: generados=0 sin_tarifa=0 pendientes=13`; `liquidar-cargos` →
  `cargos: generados=0 sin_tarifa=0 no_liquidables=0 pendientes=13 inconsistentes=0`.

## /simplify y /code-review (sesión principal, plan 11)

- `/simplify` (4 revisores): 12 de 13 correcciones aplicadas (b60b382, ac1a483, d4f1b3b, cc6c9cd). Omitida:
  unificar `dentro_del_repo` con `scripts/imile_comun.py` (los scripts no pueden importar `app`; queda la prueba de paridad).
  Omitidas a propósito: relectura por lote de ADR-016, `auditar` en envios, índices nuevos y ajustes menores de worker/router.
- `/code-review` (alto): 10 hallazgos reales, todos con prueba que fallaba antes del arreglo: d1e670d (interbloqueo
  tarifa ↔ generador), 651fac2 y 1e50961 (encolado asíncrono tras el commit), 7f78d82 (un pago por envío), f72d516
  (cierre en orden con meses sin fila), 311130c (relectura bajo candado), b9c2867 (resumen por periodo de destino),
  e4abcb7 (la carga no confirma a un repartidor inactivo); resumen en ADR-016, «Enmienda 1».

## Reasignación: tiempo medido (plan 05, supuesto A7)

Reasignar el DA con más entregas de las fixtures (80 cargos activos) a otro repartidor con tarifa: **0,54 s** en local
(80 reversos + 80 cargos nuevos + auditoría), muy por debajo de 10 s. La reasignación se queda síncrona.

## Carga real en dev (plan 12, D-06, D-07, D-08)

Cuenta IMILE de dev `04d83fc5-6580-454e-9ed8-09cc5f9016d7`. Nada se cargó en prod (D-08: la carga real de prod sale de la
consola de 1.5). El CSV con los datos reales vive en una carpeta privada fuera del repo y nunca entró a él.

**Insumo (checkpoint):** el desarrollador pidió que el agente ubicara el CSV privado; se encontró fuera del repo. Traía 22
pares DA ↔ repartidor confirmados en la fase 0.2 (todos `confirmado = si`, distancia 0). El agente armó el CSV del CLI en la
misma carpeta privada (cabecera `nombre,tipo_documento,numero_documento,da,no_liquidable_motivo,tarifa,tarifa_desde,tarifa_hasta,tarifa_municipio`;
solo `nombre` y `da` con datos). Los 22 DA se compararon con los 22 DA pendientes de dev por hash md5: 22 de 22 coinciden.

**Conteos previos en dev (MCP, solo lectura; supuesto A9):** `app.repartidores` = 0, `app.tarifas_repartidor` = 0,
`app.equivalencias_repartidor` de la cuenta IMILE = 22 (todas pendientes).

**Meses cubiertos (Pregunta abierta 5 de RESEARCH, medido antes del cuadre):** entregas IMILE sin conflicto por mes de
Bogotá: 2026-10 = 1586, 2026-11 = 13 (dos periodos).

```sql
select to_char(hora_dispositivo at time zone 'America/Bogota', 'YYYY-MM') p, count(*)
from app.eventos
where cuenta_id = '04d83fc5-6580-454e-9ed8-09cc5f9016d7' and tipo = 'IMILE_ENTREGA' and payload -> '_servidor' is null
group by 1 order by 1;
```

**Comando de carga** (`APP_ENV=dev`; el CLI rechaza rutas dentro del repo):

```
./scripts/railway-dev.sh run --service api -- sh -c 'cd apps/api && uv run python -m app.modules.liquidacion.cli_carga "<csv privado>" --cuenta 04d83fc5-6580-454e-9ed8-09cc5f9016d7 --actor 44fce852-6cc9-41fd-9fbd-4a99e26fb8d9'
```

| Corrida | repartidores | equivalencias | tarifas | filas_con_error | cargos |
|---|---|---|---|---|---|
| 1 | creados=22 actualizados=0 sin_cambio=0 conflictos=0 | confirmadas=22 no_liquidables=0 sin_cambio=0 conflictos=0 da_sin_entregas=0 | creadas=0 sin_cambio=0 conflictos=0 | 0 | generados=0 sin_tarifa=1599 pendientes=0 |
| 2 (idempotencia) | creados=0 actualizados=0 sin_cambio=22 conflictos=0 | confirmadas=0 no_liquidables=0 sin_cambio=22 conflictos=0 da_sin_entregas=0 | creadas=0 sin_cambio=0 conflictos=0 | 0 | generados=0 sin_tarifa=1599 pendientes=0 |

La segunda corrida solo da `sin_cambio`: reenviar no duplica (regla 4). Después de la carga: `app.repartidores` = 22,
equivalencias confirmadas = 22, `app.cargos` = 0 (no hay tarifas reales, D-06).

**Desvío: actor del CLI.** Dev no tiene un usuario LUCG del desarrollador y `app.usuarios` estaba vacía en dev (nada en el
código ni en las semillas la escribe; usuarios y roles llegan en 2.1; `scripts/sembrar-usuario-e2e.sh` solo crea `auth.users`).
El CLI `--actor` exige una fila en `app.usuarios`. El desarrollador decidió (2026-12-06) usar el superadministrador e2e
(usuario de auth `44fce852-6cc9-41fd-9fbd-4a99e26fb8d9`) como actor. El agente insertó en dev UNA fila en `app.usuarios` para
ese id (`org_tipo` lucg, `roles` `{superadministrador}`, `estado` ACTIVO, nombre «E2E superadministrador»), reflejando su
`app_metadata` de `auth.users`, con `./scripts/railway-dev.sh run --service api` y la sesión de la API en contexto de
sistema. Por eso las filas de auditoría de la carga nombran al superadministrador e2e como responsable. Backlog: sembrar
`app.usuarios` para los usuarios e2e (o apoyarse en 2.1); en prod los CLI no tendrán actor hasta que 2.1 o 1.5 creen usuarios.

## Cruce DA ↔ repartidores (criterio 0, D-12)

SQL (DA de las entregas IMILE sin conflicto unidos a `app.equivalencias_repartidor`, clasificados por estado de equivalencia;
sin datos personales). Resultado tras la carga:

| Clase | DA | Entregas |
|---|---|---|
| CON_REPARTIDOR | 22 | 1599 |
| NO_LIQUIDABLE | 0 | 0 |
| PENDIENTE | 0 | 0 |
| SIN_FILA | 0 | 0 |

- Repartidores distintos con DA: 22. Coherencia: el pendiente de STATE hablaba de «18 repartidores», pero el cruce
  confirmado de 0.2 da 22 DA y 22 repartidores distintos (D-09 y D-10: un DA por repartidor en estos datos).
- Antes de la carga, las 22 equivalencias estaban pendientes; ninguna se confirmó por similitud (D-13): todas vinieron
  del cruce humano de 0.2.
- Candidatos sugeridos: con 0 repartidores previos no había nada que sugerir antes de la carga; después de la carga no
  quedan equivalencias sin confirmar.

## Cuadre del mes en dev (criterio 4, D-19)

Sin paso humano de cuadre: el agente compara el servicio con un SQL independiente de `app.cargos`.

- **Lado servicio:** `periodos.resumen(s, periodo, cuenta_id=04d83fc5-…, ahora=now)` ejecutado en dev con
  `./scripts/railway-dev.sh run --service api` (script solo en el scratchpad; contexto de un coordinador lucg, RLS aplicada);
  imprime por `repartidor_id` `entregas_liquidadas`, `entregas_sin_tarifa` y `entregas_por_generar`, y los conteos de
  `no_liquidables`, `pendientes`, `no_entregados` e `inconsistentes` (nunca nombres).
- **Lado SQL (MCP):** entregas por periodo y `repartidor_id` sin pasar por `app.cargos`:

```sql
select to_char(v.hora_dispositivo at time zone 'America/Bogota', 'YYYY-MM') p, eq.repartidor_id,
       count(*) filter (where e.estado_operativo = 'ENTREGADO')  entregadas,
       count(*) filter (where e.estado_operativo <> 'ENTREGADO') no_entregadas
from app.eventos v
join app.envios e on e.id = v.envio_id
join app.equivalencias_repartidor eq on eq.cuenta_id = v.cuenta_id
 and eq.nombre_externo_normalizado = v.payload->>'da_normalizado' and eq.confirmado
where v.cuenta_id = '04d83fc5-6580-454e-9ed8-09cc5f9016d7' and v.tipo = 'IMILE_ENTREGA' and v.payload->'_servidor' is null
group by 1, 2;
```

| Periodo | Estado | Repartidores | Suma servicio | Liquidadas | No liquidables | Pendientes | No entregados | Inconsistentes |
|---|---|---|---|---|---|---|---|---|
| 2026-10 | ABIERTO | 22 | 1586 | 0 | 0 | 0 | 0 | 0 |
| 2026-11 | ABIERTO | 2 | 13 | 0 | 0 | 0 | 0 | 0 |

El SQL devolvió 24 filas (22 de 2026-10 y 2 de 2026-11), `no_entregadas` = 0 en todas, total 1599. Comparación por
(periodo, `repartidor_id`): 24 filas contra 24, **0 diferencias**, total 1599 = 1599. Como no hay tarifas reales, todo
sale «sin tarifa» y `select count(*) from app.cargos where cuenta_id = '04d83fc5-6580-454e-9ed8-09cc5f9016d7'` = 0 (D-06).
Ambos lados cuadran sin ningún `fix(fase-01.4)`. La compuerta formal de H1 (cierre de mes IMILE) queda para 1.5.

## Supuestos vigentes (RESEARCH A1–A11)

| Id | Supuesto | Estado |
|---|---|---|
| A1 | Tipos de documento de los repartidores | Por confirmar con el contador (backlog) |
| A2 | Cierre de periodo en orden | Aplicado |
| A3 | Periodo global, sin `cuenta_id` | Aplicado (ADR-016); revisar si L-03 cambia |
| A4 | Umbral 2 de la sugerencia y empate sin candidato | Aplicado |
| A5 | Municipio de la tarifa por nombre | Aplicado |
| A6 | CSV con BOM y coma | Por confirmar con el contador (CT-02) |
| A7 | Reasignación síncrona | Medido: 0,54 s para 80 cargos |
| A8 | Cargos y periodos con RLS, `btree_gist` y 0008 en dev | Verificado en dev |
| A9 | Tablas de repartidores vacías antes de cargar | Verificado antes de cargar (0 repartidores, 0 tarifas) |
| A10 | Exportable de periodo abierto como BORRADOR | Aplicado |
| A11 | Solo envíos ENTREGADO generan cargo | Aplicado |

R14 (correcciones solo por `CORRECCION`, auditoría de acciones sensibles) ya está Complete desde 1.1; 1.4 lo ejerce con
los reversos de cargos y la auditoría de equivalencias, repartidores, tarifas y cierre de periodo.

## Pasos humanos para promover-prod

Ninguno nuevo de configuración. La migración 0008 llega a prod por `migrate.yml` con las tablas vacías; los repartidores
reales de prod se cargan desde la consola de 1.5 (D-08), no hay carga en prod en esta fase. El worker de prod ya tiene lo
que pidió 1.2. El único paso humano es la aprobación de jaras97 en el entorno `prod` tras
`just promover-prod "H1 / 1.4 Equivalencias, cargos y liquidación"` (el PR lleva también 1.2 y 1.3, aún sin promover).

## Supuestos por confirmar con LUCG / gerencia

- Tarifas reales por repartidor (gerencia): mientras no existan, la liquidación sale «sin tarifa» y no se generan cargos.
- Preguntas al contador A1 (tipos de documento) y A6 (formato del CSV, CT-02).
