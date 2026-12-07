# Verificación — Fase 1.5 Consola

**Fecha:** 2026-12-07 (UTC) · **Rama:** `fase/01.5-consola` · **Veredicto gsd-verifier:** lo corre la sesión principal
(el `[x]` de 1.5 en la lista del hito espera ese veredicto).

Nada contra prod ni `main` desde el agente: sin migraciones remotas a mano, sin `gh pr merge` a mano, sin `usuarios.yml`
con entorno prod. El MCP de Supabase y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay conteos,
huellas, ids técnicos y enlaces (P-01.5-25): ningún nombre de repartidor ni de DA, guía, dirección, correo, token ni salida
cruda de Lighthouse.

## Criterios de éxito del ROADMAP

| # | Criterio | Evidencia |
|---|---|---|
| 1 | Nueve pantallas de D-01 en dev contra la API real, con estados; prototipos reemplazados borrados; recorrido carga → tablero → equivalencias → liquidación → cierre sin CLI | e2e-dev de la corrida https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47876289000 (ciclo 1): `consola-imile` 51/51 (500 con «Reintentar», vacío, sin conexión con escrituras deshabilitadas y axe por pantalla) y `consola-sesion` 2/2; prototipos de 0.3 borrados en el plan 12 (se conservan ingreso y recepción por escaneo). La compuerta del plan 15 hizo el recorrido completo en dev por la consola (carga, equivalencias y cierre) sin CLI |
| 2 | Compuerta H1: mes real cargado en dev desde la consola; cuadre con el reconteo independiente desde los Excel originales; re-subida sin duplicar | Sección «Compuerta H1»: `diferencias=0` en 2026-10 y 2026-11; re-subida idempotente; `app.eventos` de la cuenta IMILE 1818 antes y después |
| 3 | «Cerrar mes» congela en una transacción la liquidación y el reporte IMILE con huella y corte en Bogotá; lo rechazan DA pendientes o importación en curso; el reporte y su .xlsx no cambian tras importar más | Cierre único de 2026-10 y 2026-11 en dev con huellas (sección «Cierre»); misma huella y mismo contenido del .xlsx tras la reimportación de e2e-dev 47911960194; prueba del plan 05 (reporte congelado tras importar una entrega nueva) y 409 `CIERRE_BLOQUEADO` por `DAS_PENDIENTES` e `IMPORTACIONES_EN_CURSO` (plan 05; `cierre_mes.verificar` es la misma función de la pantalla y del POST) |
| 4 | Workflow de usuarios (y cuenta IMILE) de prod existe, es idempotente y queda probado en dev; runbook de arranque con los pasos humanos | `.github/workflows/usuarios.yml` y `scripts/provisionar-cuenta-imile.sh` (plan 10: 27/27 casos, dos corridas locales idempotentes); corridas en dev en la sección «Workflow de usuarios en dev»; `docs/runbooks/arranque-prod.md` (SMTP, redirecciones, secretos, pasos 0 a 4) |
| 5 | Playwright e2e, capturas de escritorio y móvil y Lighthouse de la consola en dev en `verificacion.md`; R26 Complete | Secciones «Ciclo 1», «Capturas» y «Lighthouse de la consola»; R26 Complete en `.planning/REQUIREMENTS.md` |

## Suite local (plan 14)

Base local reiniciada (`supabase db reset` + `just sembrar-local`), variables solo de la corrida.

| Comando | Resultado |
|---|---|
| `just test` | 1711 passed; cobertura global 99,35 % (umbral 70); `app/modules/envios` 99 %, `app/modules/conectores/imile` 99 % (`cierre_mes.py` 100 %), `app/modules/liquidacion` 99 % (umbral 90); web 125, ui 83, driver 64 passed |
| `just test-scripts` | OK (guardia 516 casos, compuerta, fusionar-dev, provisión, siembra, dominio, legal, glosario, importar-dev) |
| `just lint` | ruff, ruff format, mypy, eslint y tsc en verde |
| `glosario.py --check` / `dominio_check.py` / `legal_check.py` | OK / OK (21 estados, 51 transiciones, 32 eventos) / OK (54 obligaciones) |
| grep de la regla 3 (`app.eventos` en `cierre_mes`, `cuentas`, `catalogos`) | vacío |
| grep de la regla 5 (`estimar_multa`, `es_vencido`, `GRUPO_PANEL`, `NOMBRE_GRUPO` en `apps/web/src/consola`) | vacío |
| Playwright `--project=local --project=consola-imile` | 72 passed, 0 skipped |
| `pnpm gen-client` + `git diff --exit-code packages/api-client` | sin diff |
| `01.5-VALIDATION.md` | `status: validated`, `nyquist_compliant: true`, 19 filas en verde |

Revisión de la fase: `/simplify` y `/code-review` hechos por la sesión principal sobre `git diff origin/dev...HEAD`
(`01.5-REVISION.md`, tandas A `19bf769..7a46a91` y B `972ce17..7bfce87`: 10 hallazgos de code-review, todos corregidos con
prueba que fallaba antes) y sobre el fix de la compuerta `ffe9cd6` (correcciones en `db40a95`). Lo diferido está en
`deferred-items.md`.

## Ciclo 1 (plan 14)

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/49 («H1 / 1.5 Consola IMILE») |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` |
| SHA de fusión (release de Sentry) | `cb14be0fbf207aa5ea3a98a455909a7197dbb3c5` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47869749519 (api, web, e2e-preview, visual-sitio, guardia y cambios en verde) |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47876289000 (migraciones, apps, desplegar-api, sembrar-e2e, sentry y e2e en success) |
| e2e-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47876289000/job/146830249810: 134 passed, 1 skipped (`login.spec.ts`, solo local por diseño); `consola-sesion` 2/2, `consola-imile` 51/51 |

Fix del plan 15 (compuerta): PR https://github.com/gerentelucglogistics-ctrl/LUCG/pull/50, fusionado por el bot
(`3261170`), despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47909814721 con todos los jobs en
success.

## Esquema en dev

`migrate.yml` en el job `migraciones / migrar` (entorno `dev`, proyecto `lucg-dev`) aplicó
`20261208000000_0009_cierre_imile.sql` y `20261208000100_0010_usuarios_lucg.sql`. Consultas de solo lectura de la sesión
principal (MCP, 2026-12-07):

| Consulta | Resultado |
|---|---|
| versiones 0009 y 0010 en `supabase_migrations.schema_migrations` | 2 filas |
| RLS de `app.reportes_cierre_imile` | `true` |
| trigger `t_sincronizar_usuario` | 1 fila |
| usuarios lucg en `app.usuarios` frente a `auth.users` con `org_tipo = lucg` (D-18) | 2 = 2 |
| `app.reportes_cierre_imile` antes de la compuerta | 0 |
| `/clave` en `uri_allow_list` de Auth de dev | 0 → 1 URL (`https://app-dev.lucglogistics.com/clave`) |

## Compuerta H1 en dev (plan 15)

### Carga por la consola

Proyecto `compuerta-dev`, `COMPUERTA_FASE=borrador`, código de `3261170`, con un superadministrador dedicado de dev (no el
usuario e2e de CI). Los Excel originales, el CSV privado y las salidas viven en una carpeta privada fuera del repo
(`git status --porcelain` vacío tras cada corrida). Resultado: 6 passed, 2 skipped (los de `cerrar`).

| Cifra | Valor |
|---|---|
| archivos / importaciones | 3 / 3 |
| filas con error | 0 |
| importaciones con errores | 0 |
| DA en el CSV privado | 22 |
| DA pendientes tras la carga | 0 |
| repartidores creados por la consola | 0 |
| equivalencias confirmadas por la consola (paso 3 de D-12) | 0 |
| no liquidables marcados por la consola en la cuenta IMILE (paso 3 de D-12) | 0 |
| no liquidables marcados en la cuenta «E2E IMILE» (fase `cerrar`) | 2 |
| re-subida del primer archivo | misma importación / todo repetido; resumen de seguimiento idéntico |
| `app.eventos` de la cuenta IMILE antes / después | 1818 / 1818 (219 llegadas + 1599 entregas) |

Los 22 DA del mes ya estaban confirmados desde 1.4 (cruce humano de 0.2, D-13); por eso la consola no tuvo que confirmar
ninguno en dev. El flujo de confirmar y marcar no liquidable por la pantalla está cubierto por `consola-imile` en e2e-dev.

### Cuadre contra el reconteo independiente (D-11, D-13)

`imile_reconteo.py contar` sobre los Excel originales y `comparar` contra `GET /cierres/imile/{p}` y
`GET /liquidacion/periodos/{p}/resumen`, después de `entregas_por_generar = 0`.

| Periodo | API (borrador) | Reconteo | Resultado |
|---|---|---|---|
| 2026-10 | 1586 entregas; 22 repartidores; pendientes 0 DA / 0 entregas; no liquidables 0; por generar 0 | `entregas=1586 pendientes=0 vencidos=0 tarde=0 repartidores=22 das_sin_equivalencia=0` | diferencias=0 |
| 2026-11 | 13 entregas; 2 repartidores; pendientes 0 / 0; no liquidables 0; por generar 0 | `entregas=13 pendientes=206 vencidos=206 tarde=13 repartidores=2 das_sin_equivalencia=0` | diferencias=0 |

Entregas por repartidor: todas caen en «sin tarifa» (dev no tiene tarifas reales, D-06 de 1.4); `comparar` compara los
liquidables del reconteo contra `entregas_liquidadas + entregas_sin_tarifa + entregas_por_generar`.

### Cierre único de 2026-10 y 2026-11 (D-06)

`COMPUERTA_FASE=cerrar CONFIRMAR_CIERRE=si`, una sola corrida (marca anti-repetición): 4 passed, 4 skipped. Ambos meses
cerrados por la pantalla «Cierre de mes IMILE».

| Consulta (MCP, solo lectura) | Resultado |
|---|---|
| `app.periodos_liquidacion` 2026-10 y 2026-11 | CERRADO, `cerrado_en` no nulo, `totales` con `reportes_imile` |
| reporte IMILE 2026-10 · cuenta IMILE | `e95db5d03454834a9916f34d7dedb6d59e9843b40f8b4535c37328dc5b3c3f82` |
| reporte IMILE 2026-11 · cuenta IMILE | `4d742895ad43d676a996e52926664e481863278d547f9efefcd11c62b3aa2e1e` |
| reporte IMILE 2026-11 · cuenta E2E IMILE | `43c9ed0b328f24272850b95caf58b6f2ac04b27f4d1d7a8e68496651bee8719f` |
| `app.auditoria` | `MES_IMILE_CERRADO` = 2, `PERIODO_CERRADO` = 2 |
| `app.eventos` cuenta IMILE | 1818, sin cambio |

Huella de liquidación igual en ambos periodos (sha256 de `[]`): dev tiene 0 tarifas y 0 cargos. Esperado; los montos se
prueban con tarifas sintéticas (planes 03 y 05).

**Misma huella tras reimportar:** reimportación por e2e-dev
https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47911960194 (133 passed, 2 skipped). Antes y después:

| Lectura | IMILE 2026-10 | IMILE 2026-11 | E2E IMILE 2026-11 |
|---|---|---|---|
| GET antes / después | `e95db5d0…3f82` / igual | `4d742895…2e1e` / igual | `43c9ed0b…719f` / igual |
| .xlsx (celdas sin `generado_en`) antes / después | `12608177e7d6729c` / igual | `1b0dec4cf690440b` / igual | `2bbd1ba91b53e0d4` / igual |

La prueba de que lo congelado ignora una entrega nueva llegada después del cierre es la del plan 05 (importa tras cerrar y
el reporte sigue saliendo de lo congelado con la huella verificada).

## Capturas (plan 13, datos de fixtures)

`.planning/phases/01.5-consola/capturas/` (20 archivos, escritorio y móvil por pantalla): `carga`, `cierre`,
`cierre-dialogo`, `envio`, `equivalencias`, `hallazgos`, `importaciones`, `liquidacion`, `repartidores` y `tablero`, cada una
como `-escritorio.png` y `-movil.png`.

## Lighthouse de la consola (D-14)

**Legitimidad del paquete** (agente, `npm view lighthouse@13.7.0 … --json`, 2026-12-07, antes de ejecutarlo):

| Campo | Valor |
|---|---|
| versión | 13.7.0 (fijada; solo `pnpm dlx lighthouse@13.7.0`, nada entra al lockfile) |
| repositorio | `github.com/GoogleChrome/lighthouse` |
| mantenedores | 3, del equipo de Chrome (uno con dominio chromium.org) |
| integridad | `sha512-sJeSt+pgsL37ITLZLOex1JbgrbhAIo+ohfI135paBgM3dUAix6zMYMMcEhuJi0hGxj/nN7ODNZ7456gmXGWl2g==` |
| scripts de instalación | sin scripts de instalación (`preinstall`, `install` y `postinstall` vacíos) |

**Medición con sesión** (`e2e/lighthouse-consola.spec.ts`, proyecto `lighthouse-dev`, 2026-12-07): Chromium persistente
lanzado por Playwright con `--remote-debugging-port=0` (el puerto real sale de `DevToolsActivePort`), sesión del
proyecto `setup` aplicada en localStorage, solo la cookie de bypass de Vercel, y `lighthouse --port --disable-storage-reset`.
Antes de medir, el spec espera el indicador de pendientes del tablero (la sesión funciona); después afirma que
`finalDisplayedUrl` de cada JSON es `/consola/imile` (no `/login`). Ruta medida: `/consola/imile`. Los JSON quedaron solo en
la carpeta privada del scratchpad con permisos 0600; el perfil temporal se borró al terminar. A6 confirmado.

Corrida vigente (2026-12-07, después de la revisión de `76acabc`):

```
lighthouse: movil performance=98 accessibility=100 best-practices=100
lighthouse: escritorio performance=99 accessibility=100 best-practices=100
```

**Hallazgo de la revisión (`/code-review`, sesión principal).** La primera corrida pasaba el bypass también como
`--extra-headers`. Lighthouse lo agregó a todas las peticiones de la página (Supabase dev, API dev, Sentry) y lo guardó
en sus JSON. Sus puntajes fueron móvil 100/100/96 y escritorio 98/100/96; el 96 de best-practices probablemente venía
de esa cabecera (errores de CORS hacia la API, el mismo motivo por el que `e2e/bypass.ts` no la usa global). Se corrigió
(solo cookie), los dos JSON con el secreto se borraron y el secreto nunca entró al repo (búsqueda en archivos
versionados y en la historia de la rama: 0). `VERCEL_BYPASS_WEB` ya estaba en la rotación de secretos del cierre del
proyecto (C-1 de `00.1-SECURITY.md`); esta exposición se suma a esa misma rotación.

## Workflow de usuarios en dev (D-15)

Opción A del plan 10: el agente lanzó `usuarios.yml` en `dev` con `entorno=dev` explícito; nunca prod.

| Corrida | Comando (entradas) | Enlace | Resultado |
|---|---|---|---|
| modo usuario | `--ref dev -f entorno=dev -f modo=usuario -f usuario_e2e=true -f enlace=false -f rol=superadministrador` | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47915321016 | success: «entradas válidas (dev, usuario)», «usuario interno (superadministrador) actualizado sin enlace» |
| modo cuenta-imile | `--ref dev -f entorno=dev -f modo=cuenta-imile` con el operador ficticio del seed | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47915400635 | success: «cuenta IMILE: ya existía; contrato: ya vigente» (no insertó nada) |

`rol=superadministrador` porque es el rol actual del usuario e2e de CI; con coordinador se le quitaría y fallarían
e2e-dev y la compuerta (T-01.5-64).

### Consultas dev — [sesión principal]

El ejecutor no tiene el MCP de Supabase. Consultas de solo lectura en lucg-dev (`mrmmnotufnenuanapdng`); anotar solo
conteos o booleanos. Corridas el 2026-12-07 por la sesión principal (MCP de Supabase, `read_only=true`).

| # | SQL | Esperado | Resultado |
|---|---|---|---|
| 1 | `select 'superadministrador' = any(u.roles) as superadmin from app.usuarios u join auth.users a on a.id = u.id where a.id = '44fce852-6cc9-41fd-9fbd-4a99e26fb8d9';` (usuario e2e de CI) | `true` | `true` ✓ |
| 2 | `select a.raw_app_meta_data->'roles' ? 'superadministrador' as superadmin_auth from auth.users a where a.id = '44fce852-6cc9-41fd-9fbd-4a99e26fb8d9';` | `true` | `true` ✓ |
| 3 | `select count(*) from app.usuarios u join auth.users a on a.id = u.id where a.raw_app_meta_data->>'org_tipo' = 'lucg';` frente a `select count(*) from auth.users where raw_app_meta_data->>'org_tipo' = 'lucg';` | iguales (D-18), sin filas nuevas por la corrida | 3 = 3 ✓ (2 del plan 14 más el superadministrador dedicado de la compuerta del plan 15; la corrida de usuarios.yml no agregó filas) |
| 4 | `select count(*) from app.cuentas where tipo = 'ALIADO' and nombre = 'IMILE';` | 1 | 1 ✓ |
| 5 | `select count(*) from app.contratos c join app.cuentas k on k.id = c.cuenta_id where k.tipo = 'ALIADO' and k.nombre = 'IMILE' and (c.vigente_hasta is null or c.vigente_hasta >= current_date);` | 1 | 1 ✓ |

## Pasos humanos de prod

Los hace jaras97; ninguno bloquea el cierre de la fase en dev (resolución 2):

- SMTP propio en Auth de prod con el dominio de LUCG (sin él, las invitaciones terminan con código 3).
- `<web prod>/clave` (variable `URL_WEB_PROD`) en Redirect URLs de Auth de prod.
- Secretos `SUPABASE_SECRET_KEY` y `SUPABASE_ACCESS_TOKEN` (y la variable `SUPABASE_PROJECT_REF`) en el entorno `prod` de
  GitHub; el agente no puede leerlos (A2).
- Runbook `docs/runbooks/arranque-prod.md` desde el paso 0.
- VERCEL_BYPASS_WEB: rotar al cierre del proyecto (C-1 de 00.1-SECURITY.md más la exposición del plan 16).

## Después de aprobar prod (jaras97)

D-16, pasos 0 y 1 del runbook `docs/runbooks/arranque-prod.md`, en este orden. El agente no aprueba el entorno prod ni
dispara `usuarios.yml` contra prod.

1. Aprobar el despliegue en el entorno `prod` (corrida de `deploy-prod.yml` de la promoción, enlace en «Promoción»).
2. Requisitos humanos de Auth de prod (resolución 2): SMTP propio con el dominio de LUCG; `<web prod>/clave` (variable
   `URL_WEB_PROD`) en Redirect URLs; `SUPABASE_SECRET_KEY` y `SUPABASE_ACCESS_TOKEN` (y `SUPABASE_PROJECT_REF`) en el
   entorno `prod` de GitHub.
3. Actions → Usuarios → Run workflow en `main`, entorno `prod`, modo `cuenta-imile`, con la razón social y el NIT del
   operador habilitado del contrato con IMILE (paso 0); aprobar el entorno. Esperado: «cuenta IMILE: creada|ya existía;
   contrato: creado|ya vigente».
4. Modo `usuario` en prod (paso 1): jaras97 como `superadministrador` primero; luego uno o dos coordinadores de LUCG con rol
   `coordinador`, una corrida por persona, cada uno con su correo como entrada y `enlace` activado.
5. Cada usuario abre el correo y fija su clave en `/clave`; después entra por `/login`.

### Promoción

| Evidencia | Valor |
|---|---|
| PR dev → main | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/53 («Fase 1.5: Consola»), abierto por `lucglogisticsbot` con `scripts/promover-prod.sh` |
| Fusionado por | `lucglogisticsbot` con `scripts/promover-prod.sh` (merge commit), 2026-12-07T23:47:04Z |
| Merge en `main` | `3428fcfb2c15c2953d37c3063023bb1f76d495f5` |
| `deploy-prod.yml` | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47947681506, estado `waiting` |
| Aprobación (jaras97) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47947681506 → Review deployments → prod → Approve and deploy |
| Comentario con los pasos 1-5 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/53#issuecomment-7499873942 |

El agente no aprobó el entorno prod ni disparó nada contra prod. El PR lleva también 1.4 y 01.4.1 (1.2 y 1.3 ya estaban en
`main` por el PR #42).

**visual-sitio en el PR #53:** Vercel ignoró la vista previa del sitio para `0f8b859` (el paso de build ignorado la dejó
CANCELED) y el check falló por tiempo y en el respaldo A10. La sesión principal creó por la API de Vercel una vista previa
(no producción) para ese mismo sha, solo en ese despliegue y sin cambiar la configuración del proyecto
(`dpl_Bpu1Wa7tt81wiB3JQwyNQy65MTJC`, READY), y volvió a correr solo el job fallado de la corrida 47941910698: en verde.
Arreglo de fondo: backlog «respaldo de preview por rama en CI» (fase nueva; ver `deferred-items.md`).

## Ciclos 2 a 4 (cierre en dev)

| Ciclo | PR | Merge | Despliegue a dev | Resultado |
|---|---|---|---|---|
| 2 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/51 | `2cf91d7` | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47923417050 | e2e-dev falló 3/3 en `consola-imile.spec.ts:137` (carrera de «Cerrar mes») |
| 3 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/52 | `ded4bc7` | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47932644081 | todo en success; e2e-dev 133 passed, 2 skipped. El check `web` del PR #53 falló después por un mock del tablero |
| 4 | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/54 | `0f8b859` | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47941895314 | todo en success; e2e-dev 133 passed, 2 skipped (`login.spec.ts`, solo local, y `consola-imile.spec.ts:167`, sin DA pendientes en dev) |

Correcciones: `8f6bb79` y `204c3fc` (el botón «Cerrar mes» solo aparece con la verificación de la API; prueba unitaria
que fallaba antes), `d640758` y `af344d6` (el mock de «contrato no vigente» reusa `responder` para todas las rutas).
/simplify y /code-review de las cuatro: [sesión principal].

## Supuestos (RESEARCH)

| Id | Supuesto | Resultado |
|---|---|---|
| A1 | Los únicos terminales sin entrega en H1 son SINIESTRADO y ANULADO | Aplicado; sin casos en el mes real |
| A2 | El entorno `prod` tiene `SUPABASE_SECRET_KEY` y solo despliega desde `main` | `usuarios.yml` valida `refs/heads/main` para prod; los secretos los verifica jaras97 (paso humano) |
| A3 | Supabase prod no tiene SMTP propio | Se trata como cierto: SMTP es paso humano previo al paso 1 del runbook |
| A4 | Cifras orientativas de dev (2026-10: 0; 2026-11: 13 tarde, unos 206 vencidos) | Confirmado por el reconteo: 2026-10 0 / 0; 2026-11 13 tarde, 206 vencidos |
| A5 | `reporte jsonb` de unos cientos de filas es aceptable | Aplicado (2026-10: 1586 entregas en un solo reporte) |
| A6 | Lighthouse 13 audita una página con sesión por CDP | Ver «Lighthouse de la consola» |

Assumption-delta: sin cambios detectados al planear.

## Decisiones

- ADR-018: cierre de mes IMILE congelado con huella y corte a fin de mes en Bogotá.
- ADR-019: provisión de usuarios antes de 2.1 (trigger `t_sincronizar_usuario`, `usuarios.yml` como única excepción a «un
  solo job con environment: prod»).
- Guardia del plan 10, opción A (jaras97, 2026-12-07): el agente lanza `usuarios.yml` solo con `entorno=dev` explícito.

## Pendientes para el usuario

1. `imile_reconteo.py`: ¿contar la última entrega por guía hasta el corte, como la API, o la más temprana? No afecta la
   compuerta: el mes real tiene 0 guías con dos entregas.
2. Revisión de los nombres de tipos de evento en `apps/web/src/consola/lib/etiquetas.ts` (AL-6 de `deferred-items.md`).
3. ¿Borrar el superadministrador dedicado de dev creado para la compuerta del plan 15?
