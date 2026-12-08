# Verificación — Fase 2.1 Cuentas, contratos y reglas; usuarios y roles; RLS completa

**Fecha:** 2026-12-08 (UTC) · **Rama:** `fase/2.1-cuentas-usuarios-rls` · **Requisitos:** R01, R02, R03 ·
**Veredicto gsd-verifier:** lo corre la sesión principal (el `[x]` de 2.1 en la lista del hito espera ese veredicto).

Nada contra prod ni `main` desde el agente: sin migraciones remotas a mano, sin `gh pr merge` a mano, sin `usuarios.yml`
con entorno prod. El MCP de Supabase y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay conteos,
códigos, huellas, ids técnicos y enlaces (P-2.1-02): ningún correo (ni sintético), token, clave, NIT ni nombre de
persona. Las cuentas y personas de la compuerta se nombran por su nombre de compuerta («Compuerta 2.1 …») o por su rol.

## Resumen

LUCG administra desde la consola las cuentas de los cuatro tipos, sus contratos versionados por vigencia con reglas
validadas por un esquema estricto, y sus usuarios internos y externos con roles y permisos. Roles, organización y estado
salen de `app.usuarios` en cada petición (ADR-020): una baja vale en la siguiente petición y Auth deja de renovar la
sesión. Toda tabla del esquema `app` queda obligada por `test_rls_completa.py` (estructural y matriz de dos cuentas), que
corre en CI, y la separación por cuenta se probó también en dev con usuarios externos de dos cuentas (`rls-externos`).
La compuerta D-22 se hizo en la consola de dev: cuenta DIRECTO con contrato, contrato futuro de IMILE con la huella de
`fecha_limite` intacta, invitación de un coordinador y de un administrador de cuenta, y baja con 403 en la siguiente
petición y `user_banned` en Auth. La compuerta encontró dos defectos de la consola, corregidos con prueba de regresión.

## Criterios de éxito del ROADMAP

| # | Criterio | Evidencia |
|---|---|---|
| 1 | Roles, organización y estado salen de `app.usuarios` en cada petición; una baja se nota en la siguiente petición (D-01, D-15) | Planes 01 y 02 (`app.usuario_sesion`, `principal_actual` desde la fila, `test_auth_usuarios.py`); plan 09 (`test_baja.py`); compuerta paso `baja`: `GET /yo` 200 → desactivación por la consola → 403 con el mismo token |
| 2 | Contratos sin traslape ni huecos, inmutables una vez vigentes; la `fecha_limite` usa el contrato de la fecha de llegada (D-07, D-08, D-09) | Plan 05 (0012: exclusión `contratos_sin_traslape`, `t_contratos_sin_huecos`, `t_contratos_inmutables`; `test_migracion_0012.py`, 36 pruebas); plan 06 (API, `test_contratos.py`); plan 08 (`test_registrar_evento.py`, 5 pruebas `contrato_llegada`); compuerta paso `imile`: huella `be074eec7b693294f9fed0ca97122654` antes = después |
| 3 | Toda tabla de `app` con `cuenta_id` tiene RLS, y la matriz de dos cuentas pasa en CI y en dev (D-19, D-20) | `tests/test_rls_completa.py` (plan 04: 294 pruebas; 17 tablas con `cuenta_id` × 3 roles externos) en el job `api` del CI del PR #56; dev: tablas de `app` sin RLS = 0; e2e-dev `rls-externos` 8/9 (una omitida, ver «Ciclo 1») |
| 4 | Compuerta D-22 en dev: cuenta DIRECTO con contrato, contrato futuro de IMILE, invitación de un coordinador y de un administrador de cuenta, y baja con rechazo en la siguiente petición | Sección «Compuerta D-22 en dev» |

## Suite local (planes 18 y 20)

Base local reiniciada (`supabase db reset` + `just sembrar-local`), variables solo de la corrida, ningún `.env` leído.

| Comando | Resultado |
|---|---|
| `just test` (API), suite final tras el arreglo de 422 en español del plan 20 | **2479 passed**, 0 failed; cobertura global 99 % (umbral 70 %) |
| cobertura `app/modules/envios` (plan 18) | 1293 sentencias, 3 sin cubrir: 99,8 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` (plan 18) | 1483 / 4: 99,7 % (umbral 90 %) |
| cobertura `app/modules/liquidacion` (plan 18) | 1501 / 13: 99,1 % (umbral 90 %) |
| cobertura núcleo de seguridad `app/core/auth.py` + `app/core/permisos.py` (plan 18) | 80 / 1: 98,8 % (umbral recomendado 90 %) |
| `pnpm test` (dentro de `just test`) | web 203, ui 84 (83 del plan 18 más la regresión de `dialogo.test.tsx` del plan 20), driver 64 |
| `uv run pytest -q` repetido sin `db reset` (plan 18) | en verde (2445 en ese momento) |
| `just lint` (ruff, format, mypy, eslint, tsc) | exit 0; mypy sin errores |
| `just test-scripts` | exit 0 (guardia 516 casos, compuerta, fusionar-dev, siembras, dominio, legal) |
| `glosario --check` / `dominio_check` / `legal_check` | OK / OK (21 estados, 51 transiciones) / OK (54 obligaciones) |
| Playwright `--project=local` | 21 passed |
| `just gen-client` + `git diff --exit-code packages/api-client` | sin diferencias |
| greps de las reglas 3 y 5, `app_metadata` y `requiere_rol` en la API | 0 líneas cada uno |
| `02.1-VALIDATION.md` | `status: validated`, `nyquist_compliant: true`, `wave_0_complete: true` |

Revisión de la fase: revisión a mano en el plan 18 (8 hallazgos de fase evaluados, cinco correcciones) y `02.1-REVIEW.md`
antes del ciclo 1 (`status: fixes_applied`: WR-01 a WR-08 e IN-06 corregidos, cada uno con prueba de regresión; IN-01 a
IN-05 e IN-07 a IN-09 abiertos, fuera del alcance de la corrección). Lo diferido está en `deferred-items.md`
(`POST/PATCH /repartidores` sin `Idempotency-Key`, heredado de 1.5).

## Ciclo 1 (plan 19)

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/56 |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` (2026-12-08T20:21:48Z) |
| SHA de fusión (release de Sentry) | `8da2d87bdb0e1d3cc38bf9c029af9624e9ab5ac4` |
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48148107256 (cambios, guardia, api, web, e2e-preview y visual-sitio en success). El job `api` corre `uv run pytest -q --cov=app` entero, incluido `tests/test_rls_completa.py` |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48152883450 (cambios, migraciones / migrar, apps, desplegar-api, sembrar-e2e, sentry y e2e / verificar en success) |
| e2e-dev | proyecto `dev`: **141 passed, 3 skipped** |
| `rls-externos` | 8/9 en verde: control positivo (B ve su envío sembrado: resolver 200 y detalle 200), A → 404 en ese envío, administrador de A → 403 con usuarios de B, consulta de B → 403 en usuarios, ambos → 403 en `/cuentas`. Omitida: «un envío de la cuenta IMILE responde 404 a A y B», porque toma el id de `seguimiento/pendientes` y la cuenta e2e IMILE no tiene pendientes (mejora pendiente: tomar cualquier envío IMILE) |

### Ciclo intermedio (arreglo de diálogos hallado por la compuerta)

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/57, fusionado por `lucglogisticsbot` con `scripts/fusionar-dev.sh` (2026-12-08T22:25:28Z) |
| SHA de fusión | `343891b552923c56042aa5a9e9c61dd3d79f2514` |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48176210865 (cambios, migraciones, apps, desplegar-api, sentry, sembrar-e2e y e2e en success) |

## Esquema en dev (plan 19)

`migrate.yml` en el job `migraciones / migrar` (entorno `dev`) aplicó `20261209000000_0011_roles_y_rls.sql`,
`20261209000100_0012_contratos.sql` y `20261209000200_0013_repartidores_legal.sql`. Consultas de solo lectura de la
sesión principal (MCP de Supabase, solo dev):

| Comprobación | Resultado |
|---|---|
| versiones `2026120900%` en `supabase_migrations.schema_migrations` | 3 (0011, 0012, 0013) |
| filas de `app.roles` | 7 |
| funciones `usuario_sesion` e `id_auth_por_correo` | 2 |
| restricción `contratos_sin_traslape` | 1 |
| RLS de `app.aceptaciones_legales` | `true` |
| tablas de `app` sin RLS | 0 |
| usuarios lucg de Auth sin fila en `app.usuarios` | 0 |
| usuarios de cuenta (e2e A y B, tras `sembrar-e2e`) | 2 |

**Avisos de las migraciones.** El run de `migrate.yml` muestra «Applying migration» para 0011, 0012 y 0013, pero no las
líneas `raise warning` (`supabase db push` no imprime los NOTICE/WARNING del servidor). Los conteos equivalentes se
comprobaron en dev con las consultas previas (siguiente sección). Nota menor: el aviso de 0013 cuenta todas las filas
actualizadas, no solo las normalizadas.

Configuración de dev hecha por la sesión principal: `URL_CLAVE` = `<web dev>/clave` en el servicio `api` de Railway dev
(`scripts/railway-dev.sh`; antes no existía); `uri_allow_list` de Auth de dev ya contenía `<web dev>/clave` (sin cambios);
secretos `E2E_USER_CUENTA_A`, `E2E_PASS_CUENTA_A`, `E2E_USER_CUENTA_B` y `E2E_PASS_CUENTA_B` en el entorno `dev` de
GitHub (claves aleatorias por tubería, nunca impresas ni guardadas).

## Comprobaciones previas (plan 19, antes del ciclo 1)

Dev, MCP de Supabase, solo lectura, solo conteos:

| Comprobación | Conteo |
|---|---|
| Cuentas con estado fuera de ACTIVA/INACTIVA | 0 |
| Contratos traslapados en la misma cuenta | 0 |
| Cuentas con dos contratos del mismo `vigente_desde` (aborto de 0012) | 0 |
| Contratos con `vigente_hasta < vigente_desde` (aborto de 0012) | 0 |
| Huecos en la cadena de contratos | 0 |
| Usuarios con roles fuera de catálogo o de otro ámbito | 0 |
| Usuarios con estado fuera de ACTIVO/INACTIVO | 0 |
| Usuarios sin roles | 0 |
| Usuarios lucg de `auth.users` sin fila en `app.usuarios` | 0 |
| Repartidores con vinculación fuera de POR_ENTREGA/NOMINA/MIXTO | 0 |
| Contratos que pasan `ReglasContrato` y `FormatoReporte` (script fuera del repo sobre `id, reglas, formato_reporte`) | 2 de 2 |

No hizo falta la migración de datos 0014 (D-10 en dev).

## Compuerta D-22 en dev (plan 20)

Sesión principal, proyecto `compuerta-dev-2-1` de Playwright (`e2e/compuerta-2-1.spec.ts`, por pasos con
`COMPUERTA_PASO`; sin capturas, trazas ni video; salida fuera del repo). Correos, token y claves solo en un archivo
privado del scratchpad (modo 600), nunca impresos ni en el repo.

**Insumos:** SMTP propio en Auth de dev: no (el correo integrado de Supabase solo entrega a miembros del equipo). Sesión de
la consola: el superadministrador dedicado de dev de la fase 1.5, con una clave aleatoria nueva. Personas de la compuerta:
dos usuarios sintéticos de Auth de dev sin `app_metadata` (sin fila en `app.usuarios`), para que la invitación por la
consola cree la fila. Cuenta IMILE real de dev («IMILE», ALIADO, 1805 envíos); la cuenta «E2E IMILE» de e2e no se usó
para la huella.

| Paso | Resultado |
|---|---|
| `cuentas` | ✓ Cuenta DIRECTO «Compuerta 2.1 Directo 2026-12-08» creada por la consola con contrato SUBCONTRATISTA vigente desde hoy; insignia «Vigente». La primera corrida falló por el defecto 1 (diálogos); pasó tras el ciclo intermedio (PR #57) |
| `imile` | ✓ Contrato programado desde 2027-01-01 con `plazo_dias = 3`; el vigente quedó cerrado el 2026-12-31 (D-07). Reglas: solo cambian `plazo_dias` y `ventana_horaria: null` explícito (equivalente a ausente). Huella de `fecha_limite` igual (D-09) |
| `usuarios` | ✓ con `CORREO_NO_ENVIADO` esperado: las invitaciones de «Compuerta 2.1 Coordinador» (interno, rol `coordinador`) y «Compuerta 2.1 Administrador» (cuenta DIRECTO, rol `administrador`) crearon su fila ACTIVA con el rol y la organización pedidos, y la consola mostró «No se pudo enviar el correo de invitación» (D-13). El spec exige «enviada» y por eso termina en rojo; con el SMTP integrado de dev es el resultado correcto |
| `baja` | ✓ `GET /yo` con el token del coordinador: 200 → desactivación por la consola con motivo → **403** con el mismo token (D-01, D-15). Renovación del token: **400 `user_banned`**; inicio de sesión nuevo: **400 `user_banned`**. No se reactivó |

Comprobaciones adicionales con la API de dev: `GET /yo` del administrador de cuenta → roles `["administrador"]`, 3
permisos, con `cuenta_id`; `GET /cuentas/{IMILE}/contratos` → superadministrador **200**, administrador de otra cuenta
**403**.

### Huellas de `fecha_limite` de la cuenta IMILE real (D-09)

`md5` de los pares `id:fecha_limite` de todos sus envíos (MCP de Supabase, solo dev):

| Momento | Envíos | Con `fecha_limite` | Huella |
|---|---|---|---|
| antes | 1805 | 219 | `be074eec7b693294f9fed0ca97122654` |
| después | 1805 | 219 | `be074eec7b693294f9fed0ca97122654` |

### Auditoría del día (Bogotá)

| Acción | Conteo | Con correo |
|---|---|---|
| `CUENTA_CREADA` | 3 (incluye cuentas de e2e sembradas por el despliegue) | 0 |
| `CONTRATO_CREADO` | 3 | 0 |
| `CONTRATO_CERRADO` | 1 | 0 |
| `USUARIO_INVITADO` | 2 | 0 |
| `USUARIO_DESACTIVADO` | 1 | 0 |

### Defectos encontrados por la compuerta (corregidos)

1. **Diálogos sin desplazamiento** (`fa37ec8`): `Dialogo`/`DialogoConfirmacion` de `@lucg/ui` eran fijos y centrados sin
   altura tope; en 1280×720 «Crear cuenta» quedaba fuera de la vista. Ahora `max-h-[calc(100dvh-2rem)] overflow-y-auto`,
   con regresión en `dialogo.test.tsx`. En dev desde el ciclo intermedio (PR #57).
2. **Errores 422 en inglés**: la consola mostraba el `msg` de Pydantic tal cual. La API traduce los errores de validación
   a español operativo (`app/core/errors.py`, `mensaje_validacion`), conserva `type` y `loc`, y ya no devuelve `input` ni
   `ctx` (no refleja lo enviado). Pruebas en `tests/test_errores_validacion.py`. Sale a dev en el ciclo 2.

**Ajustes al spec:** el contrato abierto de IMILE en dev es anterior a la 0012 (`formato_reporte = {}`, sin operador
responsable) y el nuevo los exige; como el vigente no se corrige (ADR-021), el paso `imile` elige «Cierre IMILE» y llena
el operador responsable con datos de la compuerta solo si vienen vacíos. La comparación de reglas trata una clave en
`null` igual que una ausente. Repetir el paso `imile` está bloqueado a propósito («IMILE ya tiene un contrato
programado»); la huella «después» y las fechas se comprobaron por SQL.

**Datos de la compuerta que quedan en dev (sintéticos):** la cuenta «Compuerta 2.1 Directo 2026-12-08», el contrato
programado de IMILE desde 2027-01-01, «Compuerta 2.1 Coordinador» desactivado y «Compuerta 2.1 Administrador» activo.

## Cobertura de decisiones (D-01..D-22)

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 Roles, organización y estado desde `app.usuarios`; el JWT solo identifica | 01, 02 | `test_migracion_0011.py`, `test_auth_usuarios.py`, `test_auth.py` | ADR-020; compuerta `baja`: 403 en la siguiente petición; dev: usuarios lucg sin fila = 0 |
| D-02 Catálogo de 7 roles con ámbito interno/externo | 01, 03 | `test_migracion_0011.py` (trigger de ámbito), `test_permisos.py` (compara con `app.roles`) | dev: `app.roles` = 7; usuarios con roles de otro ámbito = 0 |
| D-03 Varios roles, permisos por unión | 03, 09, 15 | `test_permisos.py`, `Usuarios.test.tsx` (roles con casillas) | `/yo` devuelve la unión de permisos |
| D-04 Matriz rol → permiso en código, documentada y probada | 03, 13 | `test_permisos.py`, `test_permisos_rutas.py` (toda ruta futura cubierta), `Marco.test.tsx` | `docs/dominio/permisos.md`; grep de `requiere_rol` = 0 |
| D-05 Cuentas y contratos los editan superadministrador y coordinador | 06, 07, 22 | `test_api_cuentas.py` (403 por rol; sin DELETE, 405), `test_contratos.py` | compuerta `cuentas` e `imile` hechas por el superadministrador |
| D-06 Una organización por usuario | 01, 09 | `test_invitar.py` (otra organización → 409 `USUARIO_NO_INVITABLE`) | check de `app.usuarios` conservado |
| D-07 Cambiar una regla = contrato nuevo; el vigente se cierra el día anterior | 05, 06, 14, 18 | `test_migracion_0012.py` (`t_contratos_inmutables`), `test_contratos.py`, `ContratosCuenta.test.tsx` | ADR-021; compuerta `imile`: vigente cerrado 2026-12-31, nuevo desde 2027-01-01; `CONTRATO_CERRADO` = 1 |
| D-08 Sin traslapes ni huecos; futuros sí; nada retroactivo | 05, 06 | `test_migracion_0012.py` (exclusión, huecos, retroactivo), `test_contratos.py` (409 `CONTRATO_TRASLAPADO`, `CONTRATO_CON_HUECO`, 422 `CONTRATO_RETROACTIVO`) | dev: `contratos_sin_traslape` = 1; traslapes y huecos previos = 0 |
| D-09 Regla del contrato vigente el día de llegada | 08 | `test_registrar_evento.py` (5 pruebas `contrato_llegada`) | huella `be074eec7b693294f9fed0ca97122654` antes = después (1805 / 219) |
| D-10 Reglas con esquema Pydantic estricto; contratos existentes pasan | 23, 05, 14 | `tests/cuentas/test_reglas.py`, `test_migracion_0012.py` (claves de 0012 = esquema), `FormularioContrato.test.tsx` | dev: 2 de 2 contratos pasan `ReglasContrato` y `FormatoReporte`; prod: verificación de solo lectura en «Después de aprobar prod» |
| D-11 Cuenta INACTIVA: sin importaciones ni envíos nuevos; reactivable | 05, 07, 08, 22 | `test_api_cuentas.py` (desactivar/reactivar con motivo, `consulta` 200 → 403 → 200), pruebas `inactiva` de `conectores/imile/test_servicio.py` y `envios/test_registrar_evento.py` (409 `CUENTA_INACTIVA`) | `Cuentas.test.tsx`; dev: cuentas con estado fuera de catálogo = 0 |
| D-12 OCASIONAL y TIENDA con el mismo formulario y reglas por defecto | 07, 22 | `test_api_cuentas.py` (422 `CONTRATO_INICIAL_REQUERIDO`; reglas de `ReglasContrato()`), `Cuentas.test.tsx` | alta de los 4 tipos en la consola |
| D-13 Invitación por correo desde la API; sin claves, enlaces ni correos en logs | 09, 15 | `test_invitar.py`, `test_auth_admin.py`, `Usuarios.test.tsx` (502 `CORREO_NO_ENVIADO` rota la clave) | compuerta `usuarios`: 2 filas creadas, mensaje claro; auditoría con correo = 0 |
| D-14 El administrador de cuenta gestiona operador y consulta de su cuenta | 10 | `test_admin_cuenta.py`, `test_rls_completa.py` (`test_admin_externo_*`) | dev: administrador de A → 403 con usuarios de B (`rls-externos`); `/yo` del administrador: 3 permisos |
| D-15 Baja = INACTIVO + baneo en Auth; reactivable; nunca se borra | 09, 15 | `test_baja.py` | compuerta `baja`: 403 y `user_banned` (renovación e inicio de sesión) |
| D-16 Solo el superadministrador asigna superadministrador y coordinador; último superadministrador protegido | 01, 09 | `test_migracion_0011.py` (trigger), `test_baja.py` (409 `ULTIMO_SUPERADMINISTRADOR`), `test_invitar.py` (`usuarios.invitar_superior`) | compuerta: el coordinador lo invitó el superadministrador |
| D-17 Rol repartidor ligado a una ficha | 09, 11, 12, 15, 16 | `test_invitar.py` (422/404/409 de ficha), `test_migracion_0013.py` (`repartidores_usuario_unico`), `Repartidores.test.tsx` | `GET /repartidores?sin_usuario=true` |
| D-18 `usuarios.yml` solo para el arranque; el trigger no pisa la consola | 01, 17 | `test_migracion_0010.py`, `test_migracion_0011.py` (el trigger solo crea filas faltantes) | ADR-020 (enmienda ADR-019); usuarios de la compuerta creados por la consola |
| D-19 RLS completa con prueba automática que obliga a tablas futuras | 01, 04, 10, 11 | `tests/test_rls_completa.py` (294 pruebas; estructural y matriz de dos cuentas) | CI https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48148107256 (job `api`); dev: tablas de `app` sin RLS = 0 |
| D-20 Externos solo por la API, probados con usuarios e2e de dos cuentas | 17 | `e2e/rls-externos.spec.ts` | e2e-dev del run 48152883450: `rls-externos` 8/9 |
| D-21 Obligaciones legales de 2.1 (SERVICIO_PROPIO, vinculación y documentos, aceptaciones, cláusula de transmisión) | 05, 06, 07, 11, 12, 16, 22 | `test_contratos.py` (SERVICIO_PROPIO sin habilitación y SUBCONTRATISTA sin operador → 422), `test_aceptaciones.py`, `test_migracion_0013.py`, `test_repartidores.py`, `test_api_cuentas.py` (cláusula) | ADR-022; `legal_check` OK (54 obligaciones); dev: `aceptaciones_legales` con RLS |
| D-22 Compuerta en dev | 18, 19, 20 | `e2e/compuerta-2-1.spec.ts` (proyecto `compuerta-dev-2-1`) | Sección «Compuerta D-22 en dev» |

## Decisiones de arquitectura

- **ADR-020** (`docs/adr/ADR-020-roles-desde-app-usuarios.md`): roles, organización y estado desde `app.usuarios` en cada
  petición; `app.set_contexto` con `usuario_id`; matriz de permisos en código; catálogo `app.roles`;
  `t_sincronizar_usuario` solo crea filas faltantes (enmienda ADR-019).
- **ADR-021** (`docs/adr/ADR-021-contratos-versionados-por-vigencia.md`): cambiar una regla = contrato nuevo; exclusión
  sin traslape, sin huecos e inmutabilidad en la base; nada retroactivo (A5); contrato de la fecha de llegada; cláusula de
  transmisión en `app.cuentas`; `ReglasContrato` única validación; corrección de contratos en vigor por versionado
  (decisión 9).
- **ADR-022** (`docs/adr/ADR-022-aceptaciones-legales-y-textos-versionados.md`): `app.textos_legales` vacío hasta que un
  abogado publique; hash desde el catálogo; aceptaciones inmutables y únicas; `cuenta_id` nulable solo para internos.

## Supuestos adoptados (para que LUCG los confirme)

| Id | Supuesto | Dónde vive | Qué pasa si es falso |
|---|---|---|---|
| A1 | Rangos de `ReglasContrato`: intentos 1–10, ventana de intentos 1–30 días, plazo 0–60 días, riesgo de perdido 1–365 días, semáforo amarillo 1–720 h, PQR y recurso 1–60 días hábiles | constantes con nombre en `apps/api/app/modules/cuentas/reglas.py` | un contrato real se rechaza; se ajusta la constante con prueba |
| A3 | `evidencias_requeridas` acepta solo `foto` y `firma` | `ReglasContrato` | se amplía el catálogo en 3.3 |
| A4 | Aviso de documentos del repartidor por vencer a 30 días | parámetro `documentos_aviso_dias` (editable) | alerta tarde o ruidosa; se cambia el parámetro |
| A5 | Un contrato nuevo sobre una cuenta con contrato empieza como pronto mañana (Bogotá); el primero, hoy | ADR-021 decisión 4; 422 `CONTRATO_RETROACTIVO` | si LUCG necesita un cambio para hoy, aceptar `>= hoy` y documentar el efecto sobre los envíos del día |
| A9 | Formato de reporte por cuenta con plantilla `LUCG_ESTANDAR` (defecto) o `IMILE_CIERRE` | `FormatoReporte` | R02 pide formato por cuenta y no hay catálogo: se amplía la lista |
| P2 | Sin contrato nuevo con `vigente_desde = hoy` sobre una cuenta con contrato | ADR-021 (A5) | ver A5 |
| P3 | Cuenta desactivada con una importación ya encolada: el trabajo termina; las guías nuevas quedan en error por fila `CUENTA_INACTIVA` | plan 08 | si LUCG quiere cortar en seco, se cancela la importación al desactivar |
| P4 | `aceptaciones_legales.cuenta_id` nulo solo para usuarios internos (repartidores), con trigger de coherencia | ADR-022 | si se exige cuenta, habría que inventar una «cuenta LUCG» |
| P5 | La cláusula de transmisión vive en `app.cuentas` (`{version, firmada_el}`), no en aceptaciones | ADR-021 decisión 6 | se mueve a una tabla si la firma pasa a la plataforma |
| P6 | `app.textos_legales` vacío hasta que un abogado publique; el hash sale del catálogo | ADR-022 | ninguna aceptación se registra hasta publicar textos |
| P7 | Envío cuya llegada es anterior al primer contrato: usa el vigente hoy | ADR-021 decisión 5; plan 08 | caso borde; se cambia con prueba |

## Después de aprobar prod (jaras97)

El agente no aprueba el entorno prod, no dispara `usuarios.yml` contra prod ni toca datos de prod (regla 9).

### Pasos humanos

1. Aprobar el despliegue en el entorno `prod` (corrida de `deploy-prod.yml` de la promoción, enlace en «Ciclo 2 y
   promoción»). La 1.5 ya está en prod (run 47947681506, success).
2. Fijar `URL_CLAVE=<web prod>/clave` en el servicio `api` de Railway prod. Mientras falte, invitar responde 503
   `INVITACION_NO_CONFIGURADA` (T-2.1-89).
3. Si siguen pendientes de 1.5: SMTP propio en Auth de prod con el dominio de LUCG, y `<web prod>/clave` en Redirect URLs
   de Auth de prod. La entrega real del correo de invitación no se comprobó en dev (sin SMTP propio): confirmarla con SMTP
   propio antes de invitar personas reales.
4. Desde ahora los usuarios se crean en la consola (D-18): `usuarios.yml` solo para el arranque (paso 0 `cuenta-imile` y
   el primer superadministrador de prod, runbook `docs/runbooks/arranque-prod.md`). Después, el superadministrador de prod
   invita a coordinadores, bodega, repartidores y administradores de cuenta desde la consola.
5. Contrato de IMILE en prod: el de dev es anterior a la 0012 (`formato_reporte = {}`, sin operador responsable). Si el
   de prod también lo es, el primer contrato nuevo de IMILE en prod pedirá plantilla y operador responsable reales; lo
   llena el superadministrador en la consola. No es un defecto.

### Verificación de solo lectura del agente (D-10 en prod)

Sin MCP ni credenciales de prod, después de la aprobación:

1. `gh run list --workflow deploy-prod.yml` para ubicar el run aprobado y `gh run view <id> --log` de ese run.
2. Anotar en este archivo que las migraciones 0011, 0012 y 0013 se aplicaron («Applying migration» de cada una) y copiar
   las líneas de aviso con sus conteos: `0011:` (usuarios con estado normalizado; usuarios con roles fuera de catálogo),
   `0012:` (cuentas con estado normalizado, contratos re-cerrados, contratos con reglas fuera del esquema, con
   `formato_reporte` fuera del esquema) y `0013:` (repartidores con vinculación normalizada). Se comparan con las de dev
   del plan 19 (todas en 0 por las comprobaciones previas).
3. Si el log no trae las líneas (en dev `supabase db push` no imprimió los WARNING del servidor, plan 19), se anota así:
   la migración aplicada sin abortar prueba que 0012 no encontró dos contratos con el mismo inicio ni
   `vigente_hasta < vigente_desde`; el contrato IMILE de prod se provisionó con `REGLAS` de
   `scripts/provisionar-cuenta-imile.sh`, que el plan 23 prueba contra `ReglasContrato`. Los conteos de prod quedan como
   pendiente de una lectura que no requiera credenciales de prod en el agente.
4. Si algún conteo es mayor que 0, se registra como pendiente de una migración de datos en la fase siguiente (2.2), nunca
   una edición manual de prod. Por ADR-021 decisión 9, esa migración corrige los contratos en vigor por versionado
   (cerrar el vigente en hoy Bogotá - 1 e insertar el contrato corregido desde hoy), nunca con `UPDATE` de reglas, que
   `t_contratos_inmutables` rechaza también como `postgres`; desactivar el trigger solo como último recurso, dentro de
   la transacción de la migración y con prueba.

## Ciclo 2 y promoción

`just cierre-fase` desde `fase/2.1-cuentas-usuarios-rls` lleva esta evidencia y el arreglo de 422 en español a dev (CI
rápido de documentación si aplica, ADR-017). Con el ciclo 2 en verde, `just promover-prod "Fase 2.1: Cuentas,
contratos, usuarios y RLS"` deja el PR de promoción del bot `dev` → `main` y el enlace para que jaras97 apruebe prod. El
agente no aprueba ni dispara prod.

| Evidencia | Valor |
|---|---|
| Ciclo 2: PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/58 (fusionado por lucglogisticsbot) |
| Ciclo 2: SHA de fusión | `8af49907ef095d92609f4ec49d12cf8547e689bb` |
| Ciclo 2: despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48184502218 (cambios, migraciones, apps, desplegar-api, sentry, sembrar-e2e y e2e: success). Comprobado en dev: `GET /cuentas?tipo=XYZ` → 422 `literal_error` «Elige una de las opciones.», sin `input` |
| PR de promoción dev → main | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/59, fusionado por el bot en `main` (`3702905`) |
| `deploy-prod.yml` (espera la aprobación de jaras97) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/48188188487 |
| Comentario con los pasos humanos de prod | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/59#issuecomment-7534790694 |

## Pendientes

1. Lectura de los avisos `0011:`/`0012:`/`0013:` del run de deploy-prod tras la aprobación (agente; sección anterior).
2. `rls-externos`: tomar cualquier envío IMILE para la prueba 404 en vez de un pendiente.
3. `POST/PATCH /repartidores` sin `Idempotency-Key` (`deferred-items.md`).
4. Hallazgos informativos abiertos de `02.1-REVIEW.md`: IN-01 a IN-05 e IN-07 a IN-09.
5. Confirmación de LUCG de los supuestos de la tabla anterior.
6. Comprobar con SMTP propio y un buzón real la llegada del correo de invitación (única verificación humana de `02.1-VERIFICATION.md`).
7. El paso `usuarios` de `e2e/compuerta-2-1.spec.ts` exige «enviada»: sin SMTP propio termina en rojo por diseño.
