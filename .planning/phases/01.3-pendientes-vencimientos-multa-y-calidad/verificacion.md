# Verificación en dev — fase 1.3 Pendientes, antigüedad, vencimientos, multa estimada y controles de calidad

**Fecha:** 2026-12-06 (UTC) · **Rama:** `fase/01.3-pendientes-y-calidad` · **Veredicto gsd-verifier:** pendiente
(lo corre la sesión principal; el `[x]` de la fase 1.3 en la lista del hito espera ese veredicto)

Nada contra prod ni `main`: sin `supabase db push` remoto, sin `gh pr merge` a mano, sin PR a `main`, ningún
UPDATE de datos de dev (D-09). El MCP de Supabase y `scripts/railway-dev.sh` apuntan solo a dev.

## Ciclo 1: código (plan 09)

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/39 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` (vía `just cierre-fase`) |
| Commit de fusión (release Sentry) | `75666f732c2cd0c8bbbef121aaa835702a09a230` |
| CI del PR (api, web, guardia, e2e-preview, visual-sitio, Vercel) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47602341402 |
| CI en dev sobre el merge | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47603935915 (success) |
| Despliegue a dev (migrar, api, apps, sembrar-e2e, sentry, e2e) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47603935890 (success) |
| e2e-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47603935890/job/145938578784 — 108 passed, 1 skipped; `seguimiento-api.spec.ts` 5/5 (resumen 200 con rangos, vencidos, multa y aviso; pendientes y vencimientos paginados; `vencimientos.xlsx` adjunto; hallazgos por control; sin token 401) |

El ciclo 2 (este documento, REQUIREMENTS, ROADMAP y STATE) se registra en `01.3-10-SUMMARY.md` y en STATE.md.

## Base de dev (MCP de Supabase, solo lectura; plan 09)

```
última migración: 20261206000000 (0007)  — antes del ciclo: 20261205000000 (0006)
RLS: app.calculos_calidad = true · app.controles_calidad = true · app.hallazgos_calidad = true
app.controles_calidad: 8 controles
app.calculos_calidad: columnas llegadas y marca_eventos presentes (marca de agua, ADR-015)
```

Contratos ALIADO (sin ningún UPDATE desde la sesión):

| Cuenta | id | multa | flete_por_envio | MISMO_PUNTO | controles |
|---|---|---|---|---|---|
| IMILE | `04d83fc5-6580-454e-9ed8-09cc5f9016d7` | `{"tipo": null, "valor": null}` | `null` (clave presente) | `{"activo": true, "radio_m": 20, "max_por_dia": 5}` | 8 |
| E2E IMILE | `5ea34888-5d79-44a0-a696-5b4a09ef243d` | `{"tipo": null, "valor": null}` | `null` (clave presente) | `{"activo": true, "radio_m": 20, "max_por_dia": 5}` | 8 |

Worker (despliegue Railway `49a8f296`): arranca sin errores; `revisar_calidad` de 03:35 y 03:45 UTC en Success.

## Cuadre del mes en dev (criterio 5, D-17)

Sin paso humano de cuadre (D-17): el agente compara el servicio contra un SQL independiente en el mismo instante.
La compuerta formal de H1 queda para 1.5.

**T = `2026-12-06T03:45:00Z`** (UTC, al minuto; en Bogotá 2026-12-05 22:45). Cuenta IMILE de dev
`04d83fc5-6580-454e-9ed8-09cc5f9016d7`.

- **Lado servicio:** `cd apps/api && ../../scripts/railway-dev.sh run --service api -- uv run python -c "<script>"`
  (`APP_ENV=dev` comprobado antes). El script abre `SessionLocal()`, fija el contexto de un coordinador lucg
  (`Principal(org_tipo="lucg", org_id=None, roles=["coordinador"])`, la RLS aplica) y llama
  `seguimiento.resumen(s, cuenta, ahora=T)`; imprime solo conteos, estado y leyenda de la multa y las dos fechas del aviso.
- **Lado SQL:** MCP de Supabase (dev), el SQL independiente de `01.3-RESEARCH.md` con `now()` reemplazado por el
  literal de T en vencimiento y rangos (consulta abajo).

| Medida | Servicio | SQL independiente | ¿Igual? |
|---|---|---|---|
| pendientes | 206 | 206 | sí |
| rango 0 | 0 | 0 | sí |
| rango 1 | 0 | 0 | sí |
| rango 2 | 0 | 0 | sí |
| rango 3–5 | 0 | 0 | sí |
| rango 6+ | 206 | 206 | sí |
| pendientes sin llegada (sin llegada o llegada con fecha de Bogotá posterior a T) | 0 | 206 − 206 con llegada ≤ T = 0 (ningún `d < 0`) | sí |
| vencidos (`fecha_limite < T`) | 206 | 206 | sí |
| entregados tarde | 13 | 13 | sí |
| sin plazo | 1 586 | 1 586 | sí |
| multa | `POR_CONFIRMAR`, tipo null, total null, leyenda «por confirmar: gerencia» | `reglas->'multa'` = `{"tipo": null, "valor": null}` | sí |
| riesgo de perdido | null (`riesgo_perdido_dias` sin fijar) | — | — |
| `ultima_entrega_importada` | 2026-11-04 19:16:02 UTC | `max(hora_dispositivo)` de IMILE_ENTREGA sin `_servidor`: 2026-11-04 19:16:02 UTC | sí |
| `ultima_importacion_entregas` | 2026-12-05 16:08:31 UTC | `max(terminado_en)` de importaciones ENTREGAS COMPLETADA / COMPLETADA_CON_ERRORES: 2026-12-05 16:08:31 UTC | sí |

Coincide con lo esperado (206 pendientes, todos en 6+ y vencidos; 13 tarde; 1 586 sin plazo). Los dos lados
cuadran exactamente: no hizo falta ningún `fix(fase-01.3)`.

Consulta del lado SQL (sin datos personales; T literal):

```sql
with p as (select '04d83fc5-6580-454e-9ed8-09cc5f9016d7'::uuid c, timestamptz '2026-12-06 03:45:00+00' t),
term as (select unnest(array['ENTREGADO','DEVUELTO_REMITENTE','ENTREGADO_TRANSPORTADOR_TERCERO','SINIESTRADO','ANULADO']) s),
base as (
 select count(*) filter (where e.estado_operativo::text not in (select s from term)) pendientes,
        count(*) filter (where e.estado_operativo::text not in (select s from term) and e.fecha_limite < p.t) vencidos,
        count(*) filter (where e.fecha_limite is null) sin_plazo
 from app.envios e, p where e.cuenta_id = p.c),
tarde as (
 select count(*) tarde from app.envios e, p
 where e.cuenta_id = p.c and e.estado_operativo = 'ENTREGADO' and e.fecha_limite is not null
  and (select min(v.hora_dispositivo) from app.eventos v where v.envio_id = e.id and v.tipo = 'IMILE_ENTREGA'
       and v.payload -> '_servidor' is null) > e.fecha_limite),
rangos as (
 select case when d < 0 then 'futura' when d = 0 then '0' when d = 1 then '1' when d = 2 then '2'
             when d <= 5 then '3-5' else '6+' end r, count(*) n
 from (select ((p.t at time zone 'America/Bogota')::date - (min(v.hora_dispositivo) at time zone 'America/Bogota')::date) d
       from p, app.envios e join app.eventos v on v.envio_id = e.id and v.tipo = 'IMILE_LLEGADA' and v.payload -> '_servidor' is null
       where e.cuenta_id = p.c and e.estado_operativo::text not in (select s from term)
       group by e.id, p.t) x group by 1)
select ... ;  -- base, tarde, rangos, reglas->'multa' del contrato, max de la última entrega y de la última importación
```

Resultado: `pendientes 206, vencidos 206, sin_plazo 1586, tarde 13, rangos {"6+": 206}, multa [{"tipo": null, "valor": null}]`.

### Hallazgos de calidad del mes (R25, D-11, D-17)

Cobertura de `app.calculos_calidad` (cuenta IMILE de dev), consultada a las 03:49 UTC:

| Medida | Valor |
|---|---|
| Días de Bogotá con IMILE_ENTREGA sin `_servidor` | 14 |
| Filas en `app.calculos_calidad` | 14 (suma de `entregas` = 1 599 = total de IMILE_ENTREGA sin `_servidor`) |
| Camino que lo cubrió | el periódico `revisar_calidad` (03:35 y 03:45 UTC; último cálculo 03:45:03). No hizo falta el CLI por `railway-dev.sh` |
| Jobs | `recalcular_calidad_imile`: 15 succeeded, 13 failed (solape de despliegue del ciclo 1, ver Deuda 4, reparado por el periódico); `revisar_calidad`: 2 succeeded |

Hallazgos por control (cuenta IMILE) frente al SQL simple de RESEARCH sobre las 1 599 entregas:

| Control | `app.hallazgos_calidad` | SQL independiente | Lectura |
|---|---|---|---|
| WEB_SIN_APP | 8 | 8 (`lower(payload->>'origen_datos') = 'web'`) | cuadra |
| SIN_COORDENADAS | 60 | 60 (`coordenadas_foto` y `coordenadas_reportadas` en null) | cuadra |
| FUERA_HORARIO | 29 | 29 (hora de Bogotá `< 06:00` o `> 21:00`) | cuadra |
| MISMO_PUNTO | 542 | — | radio 20 m, más de 5 por DA y día; con datos reales difiere de las fixtures (coordenadas anonimizadas, Pitfall 4 de RESEARCH) |
| RAFAGA | 144 | — | entregas en ráfaga por DA; difiere de las fixtures por las horas anonimizadas |
| RECEPTOR_OTROS_SIN_NOMBRE | 0 | — | ningún receptor «otros» sin firmante en el mes real |
| OFFLINE_TARDIO | 0 | — | ninguna diferencia offline/sincronización por encima del umbral (supuesto A5, `abs()`) |
| MUNICIPIO_DISTINTO | 0 | — | el mes llegó sin su llegada (1 586 sin llegada) y las 13 del día coinciden con su llegada |

Nota: el plan 09 contó RAFAGA 146 sumando todas las cuentas; son 144 de IMILE + 2 de la cuenta E2E IMILE
(fixture del día).

### D-09

`reglas->'multa'` de la cuenta IMILE de dev = `{"tipo": null, "valor": null}` (sin UPDATE desde la sesión) y el
resumen responde `multa.estado = POR_CONFIRMAR` con la leyenda «por confirmar: gerencia».

## Pruebas locales y cobertura (plan 09)

- `just test`: 1 336 pruebas en verde (93 s). Cobertura global 99,38 %, `app/modules/envios` 99 %,
  `app/modules/conectores/imile` 99 % (gates 70/90/90).
- `pnpm test`: ui 76, web 9, driver 64. `just test-scripts`, `just lint` (ruff, mypy, eslint, typecheck),
  `scripts/glosario.py --check`, `ruff format --check`: en verde.
- Regla 3: ningún `insert into|update|delete from app.eventos` ni `update app.envios` en `conectores`, `seguimiento.py`,
  `vencimientos.py`, `exportacion.py` ni `router_seguimiento.py`.
- D-15: OpenAPI regenerado con la secuencia de CI, idéntico al versionado; `pnpm typecheck` verde.
- `01.3-VALIDATION.md`: `nyquist_compliant: true`, `wave_0_complete: true`.

## /simplify y /code-review (sesión principal, plan 09)

- `/simplify` (reuso, simplificación, eficiencia, altitud): commits 049ee26, 42478bf, c99596f, 6fb463e (merge
  9baa0fc). La suite bajó de ~28,5 min a ~70–100 s; OpenAPI idéntico.
- `/code-review` high: 8 hallazgos. Corregidos: llegada futura sin antigüedad (ea039fd), CLI de calidad sin traza
  ni parámetros en errores (49b6e81), `guia_aliado` determinista con `min(valor)` (6eedb9a), marca de agua en
  `calculos_calidad` con `llegadas` y `marca_eventos` (16ea7d2; ADR-015). Merge e510391. Los otros tres, a la deuda.

## Deuda (backlog de la fase)

1. (code-review 5) `_HECHOS` de seguimiento carga todos los pendientes y todos los entregados con plazo en cada
   request, con 3 subconsultas correlacionadas por fila: empujar los filtros a SQL antes de que crezca el volumen.
2. (code-review 6) `envios/seguimiento.py` `_AVISO` lee la tabla del conector `app.importaciones` y fija a mano sus
   estados completados: invierte ADR-006 y duplica `conectores.imile.servicio.COMPLETADAS`.
3. (code-review 7) `?rango=6+` sin codificar llega como `'6 '` → 422; los clientes deben mandar `%2B`. Además, el
   nombre `FalloImportacion` se reutiliza en los jobs de calidad.
4. Solape de despliegue del worker: el worker anterior siguió vivo unos segundos y tomó 13 de los 15
   `recalcular_calidad_imile` del primer `revisar_calidad`; fallaron con `procrastinate.exceptions.TaskNotFound`.
   Se autorreparó en el ciclo siguiente. **Pasará igual al promover a prod** (inocuo: el periódico reencola), pero
   conviene evitar el solape (drenaje / `overlapSeconds` de Railway, o desplegar el worker antes de encolar tareas
   nuevas).
5. `just gen-client` depende de una API en `localhost:8000`; si otro proceso ocupa el puerto genera un cliente ajeno
   sin avisar. Usar la secuencia de CI (`app.openapi()`) o validar el título del esquema.
6. Límite residual de la marca de agua (ADR-015): un día sin calcular cuyos eventos queden más de 6 h por detrás
   de la marca más reciente de su cuenta (su recalculo falló del todo mientras otro día posterior sí se calculó y el
   periódico no corrió en ese lapso) queda fuera de la ventana; lo repara un cambio de umbrales o
   `just recalcular-calidad`.
7. Borde 23:59: con `ahora` = 23:59 del día límite hay 0 vencidos y un segundo después 206 (vencido estricto
   `fecha_limite < ahora`, D-01); confirmar con LUCG que el corte de IMILE es a fin de día (G-02).
8. Pitfall 4 de 1.2 (otra hora entre el archivo del día y el del mes): en esta fase no hubo carga diaria solapada
   con el mes; sigue pendiente medirlo con la primera que llegue.

## Supuestos vigentes (RESEARCH A1–A8)

| Supuesto | Estado |
|---|---|
| A1 PORCENTAJE_FLETE en escala 0–100, una vez por envío | documentado en `docs/dominio/reglas-imile.md`; por confirmar con gerencia (no bloquea: multa null) |
| A2 redondeo 0,01 HALF_UP por envío, total = suma de redondeados | documentado en `docs/dominio/reglas-imile.md`; por confirmar con gerencia |
| A3 multa con el contrato vigente hoy | aplicado (docstring de `seguimiento.py`); por confirmar con gerencia mientras no haya histórico (D-18) |
| A4 recalcular también tras COMPLETADA_CON_ERRORES y llegadas | aplicado (encadenado del worker y del CLI; aviso cuenta COMPLETADA_CON_ERRORES) |
| A5 OFFLINE_TARDIO con `abs()` | aplicado; 0 casos en el mes real |
| A6 `hallazgos_calidad` sin política `cuenta_propia` | aplicado (solo interno); H5 necesitaría una política nueva |
| A7 tablas nuevas `calculos_calidad` y `controles_calidad` | aplicado (0007, ADR-015) |
| A8 horas reales iguales a las de las fixtures | confirmado por el cuadre: 13 tarde y 206 vencidos en 6+ |

## Pasos humanos para promover-prod

Ninguno nuevo de configuración. 0007 llega a prod por `migrate.yml` con las reglas de multa y flete en null y
`hallazgos_calidad` / `calculos_calidad` vacías; el periódico `revisar_calidad` llena los hallazgos cuando haya
entregas en prod. El único paso humano es la aprobación de jaras97 en el entorno `prod`.

- `just promover-prod "H1 / 1.3 Pendientes, vencimientos y calidad"`: 1.2 aún no está en prod (`origin/main` en
  `d624955`, 1.1.1), así que el PR dev → main lleva 1.2 y 1.3 juntas. Siguen vigentes los pasos de prod de 1.2
  (`SUPABASE_SERVICE_KEY` y `SENTRY_DSN` en el worker de prod; no importar en prod hasta tener la cuenta IMILE de
  prod con su contrato real).
- Esperar el TaskNotFound del solape del worker (Deuda 4) durante el cambio: lo repara el siguiente periódico.

## Supuestos por confirmar con LUCG / gerencia

- A1–A3 (fórmula de la multa, redondeo, contrato vigente hoy) y la fórmula real de multas de IMILE.
- Plazo IMILE: 2 días calendario, corte 23:59 (G-02).
