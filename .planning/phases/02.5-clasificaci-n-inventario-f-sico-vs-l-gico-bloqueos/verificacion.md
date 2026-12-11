# Verificación — Fase 2.5 Clasificación, inventario físico vs. lógico y bloqueos

**Fecha:** 2026-12-11 (UTC) · **Rama:** `fase/02.5-clasificacion-inventario-bloqueos` · **Requisito:** R32

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`, sin
`cli_custodia sembrar` en dev. El MCP de Supabase (solo lectura) y `scripts/railway-dev.sh` apuntan solo a dev. En este
archivo solo hay ids técnicos, conteos, códigos HTTP, estados y enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero (`just db-reset`: migraciones hasta `20261215000000_0020_clasificacion_inventario.sql`
y seed), sin leer ningún `.env`. Planes 01–15 y las correcciones de la revisión (`02.5-REVIEW-FIX.md`) en la rama.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; aplica `20261215000000_0020_clasificacion_inventario.sql` sobre base limpia junto con el seed |
| `just sembrar-local` | exit 0; usuario de e2e local (superadministrador) listo |
| `just test` (API) | **4673 passed**, 0 failed (371 s); cobertura global 99,0 % (10537 sentencias, 103 sin cubrir; umbral 70 %) |
| cobertura `app/modules/envios` | 2035 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` | 1501 / 13: 99 % (umbral 90 %) |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % (umbral 90 %) |
| cobertura `app/modules/etiquetas` | 270 / 2: 99 % (umbral 90 %) |
| cobertura `app/modules/bodega` (umbral nuevo de la fase) | 482 / 0: 100 % (umbral 90 %) |
| cobertura `app/modules/inventario` (umbral nuevo de la fase) | 580 / 1: 99 % (umbral 90 %) |
| cobertura `app/core/auth.py` + `app/core/permisos.py` | 80 / 1: 99 % (umbral 90 %) |
| `pnpm test` (dentro de `just test`) | web **451 passed** (39 archivos), ui **84**, driver **64**; exit 0 |
| `just lint` (`ruff check`, `ruff format --check`, `mypy app`, `pnpm lint`, `pnpm typecheck`) | exit 0; mypy sin errores (145 archivos); 325 archivos formateados |
| `pnpm --filter web build` y `pnpm --filter driver build` | exit 0 (tras `10c5549`, ver nota) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 51 transiciones, 32 eventos) |
| `bash scripts/tests/dominio_check.test.sh` | OK (3 casos) |
| `python3 -I scripts/glosario.py --check` | OK |
| `playwright test e2e/recepcion.spec.ts e2e/captura-envio.spec.ts e2e/bodega.spec.ts --project=local` | **9 passed** (setup, recepción, 3 de captura-envio y los 4 de `bodega.spec.ts`: clasificar con la zona propuesta, retener desde el detalle, liberar desde Retenidos con la zona y DESBLOQUEADO con `zona_id`, conteo con el no encontrado retenido como no ubicado y PDF) |

Notas de la suite local:
- `pnpm --filter web build` (`tsc -b`, que revisa las pruebas y `pnpm typecheck` no) falló antes del ciclo por un cast
  en `apps/web/src/consola/pantallas/Conteo.test.tsx` (prueba de ME-02). Corregido en `10c5549`
  (`fix(fase-2.5)`), con la prueba en verde (16 de `Conteo.test.tsx`) y el build en verde antes del ciclo 1.
- La pila local (API, worker, web) corrió en :8014 y :5184 porque el :8000 lo ocupa un proceso ajeno al proyecto; las
  credenciales de la pila local salen de `supabase status`, con un usuario de e2e desechable solo local.

## Ciclo 1 en dev

`just cierre-fase` desde el checkout principal (primer intento, exit 0). Después se recreó la rama
`fase/02.5-clasificacion-inventario-bloqueos` desde `origin/dev` (`8cd7ad3`); la fusión borró la rama remota.

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/84 |
| Fusionado por | lucglogisticsbot (`scripts/fusionar-dev.sh` vía `just cierre-fase`), 2026-12-11T20:04:37Z |
| SHA de fusión | `8cd7ad3692c02e0b840e82a067d6d7813f3292c9` (release de Sentry) |
| Run de CI | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48860867353 (success sobre `10c5549`, con los umbrales de bodega e inventario) |
| Run de deploy-dev (migración 0020, API, worker, web) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48864955865 (cambios, migraciones / migrar, apps, desplegar-api, sembrar-e2e, sentry, e2e / verificar en success) |
| Run de e2e-dev | mismo run: **150 passed, 3 skipped** (las tres omisiones conocidas: `login.spec.ts:6`, `rls-externos.spec.ts:77`, `consola-imile.spec.ts:166`) |
| `bodega.spec.ts` en dev | `:55` clasificar con la zona propuesta (7.5 s), `:74` retener desde el detalle y verlo en Retenidos (3.7 s), `:94` liberar desde Retenidos con la zona propuesta y DESBLOQUEADO con `zona_id` (3.6 s), `:121` conteo por cuenta, no encontrado retenido como no ubicado y PDF (8.7 s): passed, ninguna saltada |
| `captura-envio.spec.ts` en dev | `:61` (3.5 s), `:73` (3.1 s), `:85` (9.2 s): passed |
| `recepcion.spec.ts` en dev | `:74` relación, recepción, dañado, sobrante, faltante, acta, correo y aceptación (20.2 s): passed |

## Esquema en dev [BLOCKING]

MCP de Supabase, solo dev, solo lectura (consultas `select`).

| Comprobación | Resultado |
|---|---|
| `list_migrations` incluye `20261215000000` | sí (`0020_clasificacion_inventario`, aplicada por migrate.yml; última de 20) |
| `select count(*) from app.motivos_bloqueo where codigo = 'NO_UBICADO'` | 1 |
| RLS (`pg_class.relrowsecurity`) de `app.conteos_inventario` y `app.conteo_lecturas` | `true` y `true` |
| Índices (`pg_indexes`, esquema `app`) | `conteos_uno_abierto` (conteos_inventario), `conteo_lecturas_bulto` (conteo_lecturas), `bultos_en_bodega` (bultos): los 3 existen |
| `pg_get_triggerdef` de `t_envios_proyeccion` contiene `zona_id` | sí |

### DISPONIBLE_ASIGNACION sin zona (legado): 0 bultos, 0 envíos

`select count(*) from app.bultos b join app.envios e on e.id = b.envio_id where b.estado = 'DISPONIBLE_ASIGNACION'
and e.zona_id is null` = **0** (y 0 envíos distintos). Medido justo después de la migración, mientras corría e2e-dev
(0 bultos en DISPONIBLE_ASIGNACION en total), y otra vez después de e2e-dev y la compuerta (5 en DISPONIBLE_ASIGNACION,
los 5 con zona). La 3.1 no tiene bultos de dev que corregir con la CORRECCION de zona (D-06).

## Re-derivación (D-01)

`just custodia-dev comparar` (toda la base de dev, solo lectura; variables del servicio `api` de Railway dev; compara
estado, custodia y zona del envío con la proyección guardada): **revisados: 1889, iguales: 1889, distintos: 0**; exit 0.

## Sentry de dev

| Comprobación | Resultado |
|---|---|
| Sin errores nuevos de bodega, inventario ni envíos tras el despliegue | release registrado por el job `sentry` (success). Como en 2.2–2.4, la organización de Sentry no es consultable desde la sesión; sustituto: logs de Railway dev (`scripts/railway-dev.sh logs`) tras el despliegue, e2e-dev y la compuerta: `api` 1027 líneas (132 peticiones a `/bodega/` e `/inventario/`; códigos 200, 201, 202, 401, 403, 404 y 422) y `worker` 224 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx** |

## Compuerta D-19

`bash scripts/compuerta-2-5.sh todo <carpeta privada en el scratchpad de la sesión>` contra la consola de dev, el
2026-12-11 (20:17–20:18 UTC), corrida `FG4R950`, **exit 0** (preparar → clasificar → retener → contar → verificar,
2 passed por paso: setup y el paso). Nada de la carpeta privada se copió al repo (PDF de la etiqueta y del conteo,
estado de la corrida, guía del envío IMILE); aquí solo hay códigos sintéticos, conteos, números e ids.

Primera corrida (misma tarde): se detuvo en preparar porque la herramienta recibía E2 y E4 por su guía LUCG y la API
responde LEER_CODIGO_BULTO para un envío con código propio (D-05, ME-01; en el conteo, HI-01). Es la regla del producto,
no un defecto: se corrigió la herramienta en `87ff622` (recepción por el rótulo, con la relación de la sesión primero;
E4 contado por su etiqueta LUCG) y se repitió desde preparar con una corrida nueva. La corrida fallida solo dejó dos
relaciones sintéticas abiertas en la cuenta del simulacro.

Cuenta del simulacro: `34633303-ed8c-4744-bb54-f63f5aebba03`; relación A `8cbb3add-e39d-49aa-8ec4-3e49d510ddf9`,
relación B `3c4a8e26-bf49-41ba-a3e1-818c154b7672`.

### Acta (recepción con diferencias)

| Dato | Valor |
|---|---|
| Acta de la relación A | N.º 1 (`81fc2008-d807-4f4c-8a23-1dc275815660`), huella verificada |
| FALTANTE | 1 (E3, `SIM25-FG4R950-E3-1`), exactamente el esperado |
| Recibidos | 4 bultos: E1 por sus 2 códigos, E2 por el rótulo `ROTULO-FG4R950` en A, E4 por el mismo rótulo en B |

### Clasificación

| Paso | Resultado |
|---|---|
| Bulto 1 de E1 por su código propio | clasificado con la zona propuesta → DISPONIBLE_ASIGNACION |
| Rótulo compartido `ROTULO-FG4R950` | **AMBIGUO** con exactamente 2 candidatos (E2 y E4); la pantalla pide imprimir la etiqueta LUCG |
| Etiqueta LUCG a pedido de E2 | PDF leído por zxing (`leer_etiquetas.py`): `LUCG000001895-01`; escaneada → **IDENTIFICADO** como el bulto de E2 y clasificado |
| Envío IMILE de dev en RECIBIDO_BODEGA (1 bulto, sin zona) | clasificado por su guía, **sin oferta de etiqueta LUCG** (nunca se reetiqueta IMILE) |
| Total | 3 bultos clasificados; E4 sigue RECIBIDO_BODEGA |

### Retener y desbloquear (D-17)

| Paso | Resultado |
|---|---|
| E4 (`5b452332-b512-44b0-870a-85063b1e7f64`), RECIBIDO_BODEGA y sin zona | retenido desde su detalle con `RETENIDO_POR_CUENTA` (BLOQUEADO); visible en Retenidos |
| Desbloqueo desde Retenidos | selector de zona visible con la zona propuesta preseleccionada; liberado confirmándola |
| Después del desbloqueo | E4 con zona `889c81ef-5e23-4a3c-894e-e1f860d73e2c`, su bulto en DISPONIBLE_ASIGNACION y el evento DESBLOQUEADO con `payload.zona_id` igual a esa zona |

### Conteo (inventario físico vs. lógico)

| Dato | Valor |
|---|---|
| Conteo | N.º 2 (`598f5847-66e8-4832-9203-482f1e13fe01`), filtrado por la cuenta del simulacro, CERRADO por el coordinador; 0 ABIERTO previos anulados |
| Lecturas | 4, todas LEIDO: bulto 2 de E1, etiqueta LUCG de E2, etiqueta LUCG de E4 y el faltante E3 |
| Totales por grupo | PRESENTE 3 · **NO_ENCONTRADO 25** · **FUERA_DE_INVENTARIO 1** · MOVIDO 0 · NO_IDENTIFICADO 0 · FUERA_DEL_FILTRO 0 |
| NO_ENCONTRADO de la corrida | bulto 1 de E1 (`bf65224c-34e3-43f9-864c-6a4fb11d77b9`), retenido como **NO_UBICADO** y visible en Retenidos; los otros 24 son bultos que siguen en bodega de simulacros anteriores (2.3, 2.4 y la corrida fallida) en esa cuenta y no se tocaron |
| FUERA_DE_INVENTARIO | 1: el faltante E3 (`fce3bda7-1b27-41a1-b463-b3f7882a4384`), en GUIA_CREADA |
| Huella del reporte congelado | `f849f7c9…3fb05297`, recalculada en el spec sobre el contenido: coincide |
| PDF del conteo | descargado por URL firmada, empieza con `%PDF`, 27 625 bytes (fuera del repo) |

Recepción real con diferencias en prod (compuerta del hito H2): `docs/runbooks/primera-recepcion.md` §10, paso humano
que no bloquea la fase (D-19).
