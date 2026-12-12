# Verificación — Fase 3.1 Hojas de ruta, vehículos, asignación por escaneo y confirmación

**Fecha:** 2026-12-12 (UTC) · **Rama:** `fase/03.1-hojas-de-ruta-vehiculos` · **Requisitos:** R34, R40

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`, sin
`cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo `select`) y `scripts/railway-dev.sh`
apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, códigos sintéticos, estados y enlaces: ningún correo,
token, clave, placa real ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env` (no existe ninguno en el checkout): variables de la pila local
desde `supabase status` y usuarios de e2e desechables solo locales (correos sintéticos `@lucg-e2e.test`, claves al azar en
un archivo del scratchpad de la sesión). Planes 01–18 y las correcciones de la revisión de la fase (`03.1-REVIEW*.md`:
front CR-01, WR-01..10; API CR-01, WR-01..06) en la rama, HEAD `2feb844`.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261216000000_0021_hojas_ruta_vehiculos.sql` sobre base limpia junto con el seed |
| `just sembrar-local`, `just sembrar-local-repartidor`, `just sembrar-local-repartidor-2` | exit 0; superadministrador y dos repartidores de e2e locales |
| `just test` (API) | **5083 passed**, 0 failed (360 s); cobertura global 99,10 % (11835 sentencias, 107 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2190 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % (umbral 90 %) |
| cobertura `app/modules/etiquetas` | 270 / 2: 99 % (umbral 90 %) |
| cobertura `app/modules/bodega` | 482 / 0: 100 % (umbral 90 %) |
| cobertura `app/modules/inventario` | 580 / 1: 99 % (umbral 90 %) |
| cobertura `app/modules/vehiculos` (umbral nuevo de la fase) | 397 / 1: **99 %** (umbral 90 %) |
| cobertura `app/modules/hojas_ruta` (umbral nuevo de la fase) | 710 / 3: **99 %** (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web **591 passed** (44 archivos), ui **84** (8), driver **104** (16); exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (161 archivos); 361 archivos formateados |
| `pnpm --filter web build` y `pnpm --filter driver build` | exit 0 (el driver genera `dist/sw.js`) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `bash scripts/tests/dominio_check.test.sh` | OK (4 casos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `playwright test e2e/bodega.spec.ts e2e/rutas.spec.ts --project=local` | **9 passed** (setup, 4 de `bodega.spec.ts` y 4 de `rutas.spec.ts`) |
| `playwright test e2e/driver-offline.spec.ts e2e/driver-hoja.spec.ts --project=local-driver` | **2 passed** (`driver-offline` y `driver-hoja`: A recibe y B recibe de A por transferencia) |

Notas: la pila local (API, worker, consola en :5173 con `vite`, driver con `vite build` + `vite preview` en :5174) corrió con
la API en :8010 porque el :8000 lo ocupa un proceso ajeno al proyecto. `test_pendientes_sin_repartidores` y
`test_acta_pdf_muestra_la_guia_del_sobrante_capturado` pasaron en la primera corrida (la base salió limpia de `db-reset`).
No hubo que corregir nada antes del ciclo.

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal (primer intento, exit 0). Después se recreó la rama
`fase/03.1-hojas-de-ruta-vehiculos` desde `origin/dev` (`06b575a`); la fusión borró la rama remota.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/88 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-12 |
| SHA de fusión | `06b575a49c7f03df367978d667aa6eee7f0e6fd3` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48956484357 (success: guardia, cambios, api con los umbrales de `vehiculos` y `hojas_ruta`, web, visual-sitio, e2e-preview) |
| Vistas previas de Vercel del PR | `lucg`, `lucg-web` y `lucg-driver`: Deployment has completed |
| Run de deploy-dev (migración 0021, API, worker, web, driver) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48958612244 (cambios, migraciones / migrar, apps, desplegar-api, sentry, sembrar-e2e, e2e / verificar: todos success) |
| `sembrar-e2e` | pasos «sembrar-usuario-repartidor.sh dev», «Segundo repartidor e2e» (`sembrar-usuario-repartidor.sh dev 2`) y «Repartidores del simulacro 3.1» en success, ninguno saltado; los avisos de secretos faltantes, saltados |
| Run de e2e-dev | mismo run (job `e2e / verificar`): **155 passed, 3 skipped** (las tres omisiones conocidas: `login.spec.ts:6`, `rls-externos.spec.ts:77`, `consola-imile.spec.ts:166`) |
| `bodega.spec.ts` en dev | `:55` (5.3 s), `:74` (3.3 s), `:94` (2.5 s), `:121` (6.0 s): passed, ninguna saltada |
| `rutas.spec.ts` en dev | `:53` vehículos apto y con SOAT vencido (5.6 s), `:68` hoja en hoy + 7 con rechazo legal y hoja con el apto (2.5 s), `:99` asignar por escaneo los 2 bultos y desasignar uno (3.0 s), `:122` relación de vehículos (1.3 s): passed |
| `driver-offline.spec.ts` en dev (`dev-driver`) | `:11` manifest instalable y abre sin red (1.6 s): passed |
| `driver-hoja.spec.ts` en dev (`dev-driver`) | `:74` A recibe su bulto y B lo recibe de A por transferencia (9.7 s): passed, no saltada |

Driver en Vercel (dev): el job `apps` recibió 200 del driver de dev y `driver-hoja.spec.ts` inició sesión y operó contra la
API de dev desde el build desplegado, así que `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` y `VITE_API_URL` están
presentes en el proyecto `lucg-driver`. No hizo falta tocar variables de Vercel (los proyectos de LUCG no son visibles
desde la cuenta de la CLI de esta máquina, y no se tocó prod).

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura (`list_migrations` y consultas `select`), justo después de la migración.

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261216000000` | sí (`0021_hojas_ruta_vehiculos`, aplicada por migrate.yml; última de 21) |
| RLS (`pg_class.relrowsecurity`) de `app.vehiculos`, `app.vehiculo_conductores`, `app.hojas_ruta`, `app.tipos_vehiculo`, `app.categorias_licencia` | las cinco `true` |
| `select count(*) from app.tipos_vehiculo` | 4 |
| `select count(*) from app.categorias_licencia` | 8 |
| `pg_indexes` (esquema `app`) | `hojas_ruta_unica`, `vehiculo_por_defecto` y `bultos_hoja` existen (`hojas_ruta_unica` también en `pg_constraint`) |
| `pg_get_triggerdef` de `t_bultos_proyeccion` contiene `hoja_ruta_id` | sí: `BEFORE INSERT OR UPDATE OF estado, custodia_tipo, custodia_id, hoja_ruta_id ON app.bultos ... app.proteger_proyeccion_bulto()` |

### Rutas sin hoja (legado)

`select count(*) from app.bultos where estado in ('ASIGNADO','EN_PODER_REPARTIDOR') and hoja_ruta_id is null` = **2**
(de 1 envío). Medido mientras corría e2e-dev y otra vez después de e2e-dev y la compuerta: 2 en ambas. Son asignaciones
de 2.2 anteriores a la 0021 (A5), sin hoja vigente; en el detalle del envío no muestran nada de rutas (`Envio.tsx`). No
se corrigen a mano ni hacen falta para la fase; `comparar` las da iguales.

## Re-derivación (regla 3)

`just custodia-dev comparar` (toda la base de dev, solo lectura; compara estado, custodia, zona y hoja vigente de cada
bulto con la proyección guardada):

| Momento | Resultado |
|---|---|
| Tras la migración, durante e2e-dev | revisados: 1918, iguales: 1918, **distintos: 0**; exit 0 |
| Después de e2e-dev y la compuerta | revisados: 1922, iguales: 1922, **distintos: 0**; exit 0 |

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de rutas, vehículos, envíos ni driver tras el despliegue | release `06b575a` registrado por el job `sentry` (success). Como en 2.2–2.5, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev (`scripts/railway-dev.sh logs`) tras el despliegue, e2e-dev y la compuerta: `api` 1049 líneas (162 peticiones a `/vehiculos`, `/hojas…` y `/repartidor…`; códigos 200, 201, 202, 401, 403, 404, 409 y 422) y `worker` 143 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Compuerta 3.1

`bash scripts/compuerta-3-1.sh todo <carpeta privada en el scratchpad de la sesión>` contra la consola, el driver y la API de
dev, el 2026-12-12 (09:45–09:46 UTC), corrida `E2E-RUT-MXK8C0BF7763`, **exit 0** en el primer intento (preparar → hoja →
asignar → recibir → transferir → verificar, 2 passed por paso: setup y el paso). Repartidores A y B del simulacro creados en
el ciclo 1 por el paso «Repartidores del simulacro 3.1» de `sembrar-e2e` (camino 1 del plan 18). Nada de la carpeta
privada se copió al repo; aquí solo hay códigos sintéticos, conteos, números e ids. Los eventos y la hoja se
re-comprobaron con el MCP de Supabase (solo `select`).

Cuenta del simulacro `fb6086ff-a931-4266-88e7-a071d28d5af5`; envío `bff0d663-b303-4c1a-9250-6966aae2afda`
(`E2E-RUT-MXK8C0BF7763`, 2 bultos: `…3c92` y `…8124`); coordinador `3a73d973-a42e-415a-93b5-15c7d29af54f`; usuario A
`1e0fdabe-ca39-4f81-a5c6-2ad827dc7402`; usuario B `bc26bb69-f6d6-4129-9c48-5eb77d279817`.

| Paso | Resultado |
|---|---|
| Vehículos de A por la consola | 2: apto `a218954d-0f37-461d-989e-2922b399167c` (capacidad 1) y con SOAT vencido `8dfd63b5-8167-4ee7-90ae-fbc2477fdec4`; B con su vehículo apto `4b84cea0-bcf0-4615-9b26-b43d8e440c61` |
| Rechazo legal | hoja de A con el vehículo vencido → **VEHICULO_NO_APTO** con motivo **SOAT_VENCIDO** («Requisito legal») |
| Hoja de A | **N.º 4** (`d974138f-29ed-4d9b-bba9-9f34627150fe`), creada ABIERTA con el apto; `hoja_reusada` = false |
| Hoja de B | **N.º 5** (`8775bed4-e48e-417b-98bf-af56a37c241c`), ABIERTA; `hoja_reusada` = false |
| Asignación por escaneo (lector) | 2 bultos a la hoja de A; avisos vistos: bulto 1 ninguno, bulto 2 **CAPACIDAD_SUPERADA** (no bloquea); 2 eventos ASIGNADO con `hoja_ruta_id` y `vehiculo_id` de la hoja de A, actor = coordinador |
| Recepción por A en el driver (D-02) | 2 recibidos: 2 eventos **CUSTODIA_REPARTIDOR** con actor A, `hoja_ruta_id` = hoja N.º 4 y `vehiculo_id` = apto de A en el payload |
| Transferencia a B (D-03) | 1: bulto 2, evento **TRANSFERENCIA** con actor B, `hoja_ruta_id` = hoja N.º 5 y `vehiculo_id` de B, `entrega_repartidor_id` = usuario A y **sin `custodia_id`** en el payload |
| Salida de la hoja de A (D-17) | REGISTRADA: `salida_autorizada_por` = coordinador del simulacro, `salida_en` = 2026-12-12 09:46:29 UTC (hora del servidor); hoja N.º 4 en **EN_CURSO** con 1 bulto; hoja N.º 5 sigue ABIERTA con 1 bulto |
| Verificar | bulto 1 EN_PODER_REPARTIDOR con custodia REPARTIDOR de A y hoja vigente N.º 4; bulto 2 EN_PODER_REPARTIDOR con B y hoja vigente N.º 5 |
| `custodia-dev comparar --cuenta fb6086ff-…` | revisados: 1, iguales: 1, **distintos: 0** |

La corrida no reusó hojas del día (`hoja_reusada` = a:false, b:false), así que no aplica la salida «EXISTENTE».

Prueba con cámara real en Android e iPhone: verificación manual que no bloquea la fase (VALIDATION §Verificaciones solo
manuales). Revisión humana sugerida (cubierta por e2e): escaneo rápido de la consola (CR-01) y cola de lectura del driver
(WR-03/04).
