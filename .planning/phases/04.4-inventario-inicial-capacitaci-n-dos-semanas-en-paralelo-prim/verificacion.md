# Verificación de la fase 4.4: inventario inicial, capacitación y operación en paralelo

Solo ids técnicos, conteos, códigos y estados.

## Comprobaciones tempranas

2026-12-26, plan 04.4-03. Todo contra dev (A4 es de la organización de Sentry; la segunda mitad de P2, contra el stack
local). La única escritura fue la de P1, dentro de una transacción revertida. Prod no se consultó.

| Supuesto | Resultado | Evidencia | Salida si falla |
|----------|-----------|-----------|-----------------|
| A1 `postgres` de dev puede crear el rol de copias | **Sí** (probado creando el rol y leído en el catálogo) | P1: `create role … login bypassrls` y `grant pg_read_all_data` funcionaron; dentro de la transacción `rolcanlogin`, `rolbypassrls` y la pertenencia salieron verdaderas. MCP, 2026-12-26: `rolbypassrls`, `rolcreaterole` y `admin_option` verdaderos | No aplica en dev. Si en prod fallara: rol sin BYPASSRLS y volcado con `postgres`, riesgo en ADR-039 |
| A2 versión de Postgres de dev | **17.12**: sirve la imagen `postgres:17` | MCP, 2026-12-26. Prod no se consulta: la versión se anota para el runbook | Si no es 17, cambiar la imagen del plan 05 |
| A3 Railway llega a la base y a los archivos | **Conecta**, con evidencia indirecta. `railway ssh` respondió `Unauthorized` con el token de proyecto: no hay conexión ni código HTTP tomados desde el contenedor | Run `52009152395` (Despliegue a dev, job `e2e / verificar`): `importaciones-api.spec.ts:36` pasó, el worker de dev dejó la importación COMPLETADA, y para eso lee la base y descarga el original de Storage (`conectores/imile/servicio.py:501`). No prueba el endpoint S3 | Copias desde otro proveedor |
| A4 monitor de Sentry Crons libre | **Libre**: 0 monitores en la organización | API de monitores de la organización: HTTP 200, lista vacía. Documentación de Sentry: cada plan incluye 1 monitor de cron; los adicionales exigen plan de pago. No se probó dev y prod como entornos de un mismo monitor | healthchecks.io o pagar un segundo monitor (USD 0,78 al mes) |
| P1 escritura en dev para poner la contraseña del rol | **agente** | `psql` de `postgres:17-alpine` por el pooler de sesión con `lucg-dev-postgres`, contraseña como verificador SCRAM ya calculado, `rollback`; después, en la misma sesión, 0 roles con ese nombre; el MCP lo confirma (0). No se probó iniciar sesión con el rol | Persona: el plan 28 la pide en su punto de control |
| P2 clave propia de Storage para las copias | **Posible con una clave `sb_secret_` nueva** (probado en local). La clave actual de dev es **JWT** y no sirve sola en `apikey` | Dev, con las variables del worker leídas por `railway run` desde esta Mac: con `apikey` y `Authorization` 200; solo `apikey` 400. Local, clave secreta de `supabase status`, solo `apikey`: 200. No se creó ni probó una `sb_secret_` en dev | Clave de la API por referencia, con el riesgo de ADR-039 §7 |
| P3 configuración viva de Railway y crear el servicio | `api` y `worker` de dev: `cronSchedule` nulo, `restartPolicyType` `ON_FAILURE`, máximo 10 reintentos. **Crear un servicio: hará falta el panel** | `railway api` con el token de proyecto. Hay sesión de cuenta del CLI (`whoami` responde), pero no ve el proyecto de LUCG; el token de cuenta `railway-lucg` responde no autorizado. No se probó crear con el token de proyecto: dejaría algo creado | El plan 09 pide a una persona crear el servicio en el panel |

### SQL que corrió el orquestador (MCP de dev, solo lectura, 2026-12-26)

```sql
-- A1: los tres deben ser verdaderos
select r.rolbypassrls, r.rolcreaterole,
       exists (select 1 from pg_auth_members m
                where m.roleid = 'pg_read_all_data'::regrole and m.member = r.oid and m.admin_option) as admin_option
  from pg_roles r where r.rolname = 'postgres';

-- A2
show server_version;

-- P1: debe dar 0
select count(*) from pg_roles where rolname like 'zz\_prueba\_%';
```

## Servicio de copias en dev

2026-12-26, plan 04.4-09. Solo dev. **Completo** desde el 2026-12-27.

| Qué | Estado |
|-----|--------|
| Servicio `respaldo` en Railway dev | **Creado** con el token de proyecto (`railway add --service respaldo`), al contrario de lo previsto en P3. El comando terminó con «Project not found» y código 1, pero la lectura posterior muestra el servicio |
| Reinicio | `NEVER`, leído del servicio vivo |
| Región | `us-east4-eqdc4a` con 1 réplica, la del `worker`, leída de la configuración del entorno |
| Horario | Ninguno (`cronSchedule` nulo) |
| Despliegue | Ninguno. `RESPALDO_ACTIVO` no se creó |
| Variables puestas | `AMBIENTE`, `COPIAR_BASE`, `COPIAR_ARCHIVOS`, `DESTINO` (con `--skip-deploys`), leídos sus nombres |
| `SUPABASE_URL` y `SENTRY_DSN` por referencia a `api` | **Puestas** por jaras97 en el panel (la guardia de Bash niega al agente el comando con las referencias). La primera vez quedaron con un espacio al inicio; corregidas. Leído: resuelven, empiezan por `https://` y tienen el mismo largo que en `api` |
| `SUPABASE_SERVICE_KEY` | **Puesta** por jaras97: clave secreta nueva de Supabase dev, con el formato `sb_secret_`. El valor no se mostró; que la clave funciona se verá en la primera corrida (plan 28) |
| Cambios pendientes del panel | El agente los confirmó con `environmentPatchCommitStaged` y `skipDeploys`, tras leer que solo traían esas variables. `respaldo` sigue sin despliegues |
| Presencia del servicio en el entorno prod de Railway | No comprobada: el token es de dev |

## Volumen

2026-12-26, plan 04.4-17. Base local (`supabase_db_lucg`, 55322), Mac de 12 núcleos, con otros procesos activos (carga de la
máquina entre 5 y 16; durante la carga completa corrieron además las pruebas e2e del cruce del plan 16). Datos sintéticos en
una transacción revertida: una cuenta, 60 días, 2.000 llegadas y 2.000 entregas al día (120.000 envíos).
`tests/cruce/medir_volumen.py`. Son tiempos de local, no de dev.

Dos regímenes, según cuándo quedó registrado cada evento: **carga** (la inicial de D-03: todo el mismo día) y **operación**
(a la hora del hecho).

Un día: 7 s

Es un día reciente en operación, con recuento. La meta de 20 s **no se cumple** en dos casos: los 7 días recientes de la carga
inicial (hasta 71 s) y volver a medir desde el inicio un día muy viejo (27 s con 59 días).

| Qué | Antes del ajuste | Después | Meta |
|-----|------------------|---------|------|
| Leer un original de 2.000 filas | 0,06 s | — | — |
| Leer un original de 60.000 filas (1,2 MB) | 1,4 s | — | — |
| Guardar 60.000 hechos (sin cambios en el código) | — | 2,4 a 3,5 s | — |
| Operación: día reciente con recuento | — | 6,5 s; sin cambios 6,8 s | 20 s: cumple |
| Operación: día anterior al recuento (medio y viejo) | — | 3,9 y 6,9 s | 20 s: cumple |
| Operación: día viejo, con inicio 59 días atrás | — | 26,5 s | 20 s: **no cumple** |
| Carga: día sin recuento | 13 s (viejo) | mín 5,2 s | 20 s: cumple (los sin recuento) |
| Carga: día con recuento | 68 a 89 s | máx 71 s al medir, 47 s al volver a medir | 20 s: **no cumple** |
| Carga: día viejo, con inicio 59 días atrás | 38 s | 27 s | 20 s: **no cumple** |
| Carga: medir los 60 días | no se corrió | 13,7 min | 20 min: cumple |
| Carga: volver a medir los 60 días | no se corrió | 10,9 min | 20 min: cumple |
| `GET` avance, días, detalle y diferencias, 60 días | 0,05 s o menos | 0,05 s o menos | 2 s: cumple |
| Lo mismo con 2.000 diferencias cada día (120.000) | — | 0,25 s o menos | 2 s: cumple |
| `dias_por_medir`, primera vuelta y siguiente (sin cambios en el código) | — | carga 4,4 y 3,4 s; operación 2,2 y 0,4 s | — |
| Memoria máxima del proceso | 723 MB (medir); 189 MB (lector) | 614 MB (60 días); 195 MB (operación) | — |

Ajustes (ADR-038, «Volumen medido»):

- `cruce/fuentes.py`: la plataforma se lee por la hora del hecho, no solo por la de carga.
- `DIAS_RECONTEO`: de 35 a 7.
- Sin índices ni migración nuevos.

**Conteos de la base.** Las corridas de un día terminaron con los conteos iguales antes y después. La de 60 días terminó con
filas de más en varias tablas: son de las cuentas `IMILE E2E Cruc…` que otro proceso creó mientras medía. Consultada la base
después, no quedó ninguna fila de la siembra (cuenta, guías, hechos ni diferencias).

**No medido:** dev; una cuenta con varios meses anteriores a los dos cargados; el peso de la carga sobre la API a la vez.

## Restauración local

2026-12-27, plan 04.4-12. Todo en local, en esta Mac. Es el ensayo del script; el de D-19 con una copia de dev lo hace el
plan 28.

**Cómo.** La base de trabajo (55322) solo se leyó: se copió con la imagen `lucg-respaldo:prueba` (usuario `postgres`, sin
tocar roles) para dos llaves de prueba. Como no se conoce la contraseña de ningún usuario de esa base, el ingreso se probó
con un **origen desechable**: una pila propia restaurada de esa copia, con un usuario de prueba nuevo, copiada otra vez con
la misma imagen y el rol `lucg_respaldo`. Esa segunda copia se restauró dos veces, una con cada llave.

| Comprobación | Llave 1 | Llave 2 |
|---|---|---|
| Filas por tabla contra las del volcado | ok, 83 tablas y 168.207 filas | ok, iguales |
| Envíos / eventos | ok, 4.752 / 7.413, los de la base de trabajo | ok, 4.752 / 7.413 |
| Última migración | ok, `20261228000100` | ok |
| `lucg_api` usa el esquema `app` | ok | ok |
| Trigger `t_sincronizar_usuario` | ok | ok |
| RLS en `app` | ok, 75 de 75 | ok, 75 de 75 |
| Archivos pendientes | ok, ninguno | ok, ninguno |
| Archivos (cantidad y tamaño) | ok, 443 de 443, 11.442.631 bytes | ok, igual |
| Ingreso del usuario de prueba | ok | ok |
| Usuario nuevo queda en `app.usuarios` | ok | ok |
| API de la rama: `/health` con `rol_db = lucg_api` y `/yo` | ok | ok |
| Código de salida | 0 | 0 |

Tiempo total: 27 s (cada restauración; 9 s son levantar la pila y 9 s subir los archivos).

- La restauración directa de la copia de la base de trabajo dio los mismos conteos (168.201 filas: el origen suma las de sus
  dos usuarios de prueba) y los mismos 443 archivos; lo único sin probar ahí fue el ingreso, y el script salió con código 1.
- Fallo provocado a mitad (un archivo que se descifra y no es un volcado): código 1, sin pila, volúmenes ni temporales, y
  las pilas de los otros proyectos siguieron en marcha.
- Tras cada corrida: sin contenedores ni volúmenes `lucg-restauracion`, sin carpetas temporales y el puerto 57800 libre.
- **No probado:** una copia de dev o alojada (su esquema `auth` puede ser más nuevo que el local); `rezagados/`, marcas
  pendientes y un tamaño distinto con datos reales (solo en la prueba con falsos).

## Revisión final

Diff completo de la fase contra `origin/dev`, con `/code-review` (seis defectos, corregidos en `89bb17b3` con su prueba) y
`/simplify` (`eeb0df13` y `8c30c5b4`). Lo que no se corrigió está en `deferred-items.md` con su motivo.

| R | Pregunta | Respuesta | Archivo |
|---|---|---|---|
| R1 | ¿El cruce importa el conector o lee `importacion_filas`? | No. Del conector solo toma la clase de error `ImportacionNoEncontrada`. Una prueba revisa el árbol de código de todo el módulo | `apps/api/tests/cruce/test_independencia.py` |
| R2 | ¿Hay una sola definición de resultado, de operación y de días seguidos, y ninguna diferencia queda detrás de SIN_MOVIMIENTO? | Sí. Resultado y días seguidos salen de `avance.py`; qué es operación, de `fuentes.ES_OPERACION`, que usan la medición y el barrido; los candados y lo vigente, de `vigente.py`. Una diferencia en un día quieto lo deja «Por explicar» | `apps/api/tests/cruce/test_avance.py`, `test_una_diferencia_en_un_dia_quieto_gana_sobre_sin_movimiento` |
| R3 | ¿El cruce escribe reportes o notificaciones? | No. Solo inserta en tablas `app.cruce_*`. El reconteo se calcula sin guardar un reporte ni enviar correos | `apps/api/tests/cruce/test_reconteo_sin_correo.py` |
| R4 | ¿Alguna nota va a auditoría, idempotencia o Sentry? | No. La auditoría lleva ids, códigos y fechas; la idempotencia guarda un hash del cuerpo y una respuesta sin la nota; Sentry recibe solo el tipo o el código del error | `apps/api/tests/cruce/test_api.py`, `test_cada_escritura_se_audita_sin_el_texto_de_las_notas` |
| R5 | ¿Hay secretos o llaves en el diff? | No. La búsqueda dio una coincidencia, un valor inventado de una prueba, que se partió para que no se confunda con una llave | `scripts/tests/respaldo.test.sh` |
| R6 | ¿S-1 a S-11 y los tres respaldos de la UI-SPEC tienen prueba? | Sí, en la tabla de abajo | `apps/api/tests/cruce/`, `e2e/cruce.spec.ts` |
| R7 | ¿Se construyó algo aplazado en CONTEXT? | No. El diff solo agrega el cruce, las copias, la siembra de práctica, las guías y los scripts de la fase; los conteos solo se leen | `apps/api/app/modules/cruce/fuentes.py` |

Pruebas de R6. Los archivos `test_*.py` están en `apps/api/tests/cruce/`; «e2e» es `e2e/cruce.spec.ts`:

| Regla | Prueba |
|---|---|
| S-1 | `test_api.py`, `test_un_error_anotado_de_nuevo_vuelve_a_pedir_correccion`; e2e «con «Error de la plataforma» los días vuelven a empezar» |
| S-2 | `test_api.py`, `test_corregir_deja_una_fila_nueva_y_la_ya_corregida_409` y `test_sacar_una_causa_de_error_de_la_plataforma_es_del_superadministrador` |
| S-3 | `test_medicion.py`, `test_sin_el_archivo_de_entregas_el_dia_espera_y_al_cargarlo_queda_otra_medicion`; e2e «un archivo tardío mide otra vez y marca «Cambió después»» |
| S-4 | `test_medicion.py`, `test_una_causa_sigue_vigente_en_la_medicion_siguiente` y `test_cuando_la_diferencia_desaparece_la_causa_queda_y_no_cuenta` |
| S-5 | `test_api.py`, `test_cambiar_el_inicio_exige_motivo_y_quedan_las_dos_filas`; e2e «registrar el inicio y ver «1 de 10»» |
| S-6 | `test_consulta.py`, `test_marcar_el_error_corregido_solo_lo_ofrece_al_superadministrador`; e2e con los dos roles |
| S-7 | `test_avance.py`, `test_por_explicar_detiene_y_al_anotar_la_causa_suma` |
| S-8 | `test_consulta.py`, `test_el_logro_guardado_no_desaparece_con_un_error_posterior` |
| S-9 | `test_reconteo_sin_correo.py`, `test_una_cuenta_sin_tramo_recuenta_y_no_escribe_nada` |
| S-10 | `test_comparacion.py`, `test_la_entrega_sin_hoja_se_cuenta_aparte_y_no_es_diferencia` |
| S-11 | `test_avance.py`, `test_un_error_corregido_vuelve_a_empezar_el_dia_siguiente` |
| Respaldo 1: 600 diferencias | e2e «con 600 diferencias: pagina, la guía queda fija y se anotan en una acción» |
| Respaldo 2: ningún paso partido ni páginas de más | `bash scripts/guias-pdf.sh --comprobar`: las tres guías, sin problemas |
| Respaldo 3: ningún texto de captura bajo 10 px | El mismo comprobador |

Segunda revisión, 2026-12-28, antes de promover: revisión de código, auditoría de seguridad y verificador, cada uno por su lado
(`04.4-REVIEW.md`, `04.4-SECURITY.md` y `04.4-VERIFICATION.md`). Encontraron lo siguiente, corregido en `85b6d8cf`, `47baef1e` y
`b98a6588`:

| Hallazgo | Corrección | Prueba |
|---|---|---|
| Cambiar el inicio al día siguiente de un error de la plataforma sin corregir daba los diez días por completos | 409 `INICIO_SALTA_ERROR`, para todos los roles y también en dos pasos. Un error anotado después de mover el inicio deja el avance en cero | `test_cambiar_el_inicio_no_deja_atras_un_error_de_la_plataforma` y `test_un_error_anotado_despues_de_mover_el_inicio_tambien_cuenta` |
| Una entrega registrada en la app un día después del archivo no salía como diferencia | `FECHA_DISTINTA` en el día del archivo | `test_la_entrega_que_el_archivo_fecha_un_dia_antes_que_la_app` |
| El logro podía guardarse con días en cola para medirse otra vez | Espera a que no quede ninguno desde el inicio, tampoco midiéndose | `test_el_logro_espera_a_los_dias_que_faltan_por_volver_a_medir` |
| Un Excel con un salto enorme de filas vacías podía ocupar el worker (T-4.4-16) | Tope de filas recorridas | `test_un_salto_enorme_de_filas_vacias_tiene_tope` |
| El ensayo de restauración decía «ok» con cero archivos en el volcado | Falla | `restaurar-ensayo.test.sh`, «paquetes sin objetos en el volcado» |

La jornada y el contraste de dev se corrieron **antes** de estas correcciones y no se repitieron. El ensayo completo sí, después
del ciclo 2 (ver «Cierre»).

## Suite local

2026-12-27, base local recreada con `just db-reset` (33 migraciones, hasta `20261228000100`) y con los usuarios de prueba
sembrados. Migraciones de la fase frente a `origin/dev`: solo `20261228000000_0032_cruce.sql` y
`20261228000100_0033_rol_respaldo.sql`. Los pasos del `<verify>` se corrieron por partes, sobre el código de `939cbb61`.

| Comprobación | Resultado |
|---|---|
| API, `pytest --cov` | 9.211 en verde, 3 saltadas, 0 fallos, 11 min |
| Cobertura global | 99,37 % (21.126 sentencias, 134 sin cubrir) |
| Cobertura `envios` | 99 % (2.813, 8 sin cubrir) |
| Cobertura `cruce` | 99 % (1.503, 3 sin cubrir) |
| Cobertura `reportes` | 99 % (1.610, 4 sin cubrir) |
| Cobertura `conectores/imile` | 99 % (1.466, 4 sin cubrir) |
| Demás umbrales del `justfile` | todos cumplidos |
| `pnpm test` | web 1.764, repartidor 580, ui 135; 0 fallos |
| `just lint` | 0 |
| Builds de la web y del repartidor | 0 y 0 |
| `just test-scripts` | 0 |
| `pnpm e2e` (`local` y `consola-imile`) | 121 en verde |
| `scripts/contrato-api.sh local` | VERDE: 190 operaciones (16 excluidas), 4.198 casos, 0 respuestas 5xx, 17 s, semilla `2038248174` |
| `scripts/compuerta-4-4.sh local todo` | 44 ok, 0 fallos |

- La primera corrida de e2e dio 119 en verde y 2 fallos (`recepcion.spec` y `reportes.spec`): esas dos llaman al CLI de la API y
  faltaban en el entorno la base y la clave del Supabase local. Con las variables puestas se repitió la suite entera.
- Los tres fallos de la API vistos antes de este plan salían de datos viejos de la base local y de una prueba que ordenaba con
  Python lo que ordena la base (`84686220`). Con la base nueva no volvieron.
- El contraste local de la jornada (plan 24) corrió antes de recrear la base: 7 ok, 0 fallos.
- No se corrieron los proyectos de Playwright del repartidor: van en CI, contra `preview` y dev.

## Ciclo 1

`just cierre-fase` el 2026-12-27; el despliegue terminó hacia las 18:00 de Bogotá.

PR del ciclo 1: #134 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/134), fusionado por `lucglogisticsbot`; SHA de
fusión y release `45537243b2a893b51a261e825ae630493a6f5111`.

| Comprobación | Resultado |
|---|---|
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/52183552592, todos los jobs en success |
| «Desplegar copias (Railway)» | omitido, como se esperaba: `RESPALDO_ACTIVO` aún no existe (plan 28) |
| Migraciones | `20261228000000` y `20261228000100` en la lista de dev (MCP, solo lectura) |
| RLS | activa en todas las `cruce_*` y en `causas_cruce` |
| `lucg_respaldo` | BYPASSRLS sí, puede entrar sí, superusuario no |
| Playwright (dev) | 176 en verde y 8 saltadas, 7,4 min |
| `cruce.spec` | 8 en verde y 2 saltadas: la del coordinador (el e2e de dev no tiene uno) y la de 600 diferencias (solo local) |
| Contrato de API | VERDE: 190 operaciones (16 excluidas), 4.198 casos, 0 respuestas 5xx, 0 respuestas 401, 173 s de 360, semilla `3656983849` |

- El job `api` del CI falló dos veces en `supabase start`, antes de correr ninguna prueba, porque un puerto de Supabase ya
  estaba ocupado (55324 y luego 55322). `488dfb6d` reserva los puertos 55320 a 55329 en el runner; la tercera corrida pasó.
- La rama de la fase se recreó desde `dev` después de la fusión.

## Comprobaciones en dev

2026-12-27, después del ciclo 1, con el coordinador del simulacro (solo existe en dev) y la cuenta IMILE de dev.

1. Tiempos en dev: avance 1,02 s, 0,65 s y 0,56 s; días 0,43 s, 0,21 s y 0,25 s; un día 0,47 s, 0,28 s y 0,23 s; diferencias
   0,19 s, 0,40 s y 0,21 s; causas 0,35 s, 0,19 s y 0,19 s (tope 2 s). En una tanda anterior el máximo fue 1,85 s, en la primera
   llamada de avance.
2. Lighthouse /consola/imile/cruce: móvil performance=94 accessibility=100 best-practices=100; escritorio performance=89 accessibility=100 best-practices=100.
   Un día (`/consola/imile/cruce/2026-11-01`): móvil performance=97 accessibility=100 best-practices=100; escritorio
   performance=95 accessibility=100 best-practices=100. `lighthouse-consola.spec` admite ahora las dos pantallas. Los JSON
   quedaron fuera del repositorio.
3. Anchos: la lista y un día a 412, 1024 y 1440 px, sin desplazamiento horizontal, 0 excepciones y 0 respuestas 5xx.
4. Barrido: leyó 56 archivos sin errores y midió solo cuentas con archivos de IMILE, desde el primer día de cada una. Los
   trabajos `medir_cruce` y `revisar_cruces` no tuvieron fallos.
   - Cuenta IMILE: 14 días sin diferencias, 18 sin movimiento y 55 en espera de archivos. Ninguno por explicar.
   - Cuentas e2e que ya tenían archivos: 109 días en espera. La cuenta que crea `cruce.spec`: 1 por explicar, 1 explicado y 1 sin
     diferencias.
   - Muestra de diferencias: 0 de la cuenta IMILE, porque no tiene ninguna; no hubo cinco que revisar. En todo dev había 2, las
     que `cruce.spec` crea a propósito, y las dos son ciertas: la guía está en el archivo y no en la plataforma.
   - En su lugar se contaron los 14 días sin diferencias por fuera del cruce, con SQL sobre los eventos: 13 días de entregas
     (1.586) y uno de llegadas (219), con el mismo número en el archivo y en la plataforma cada día.
   - Límite: los eventos de esa cuenta salieron de importar esos mismos archivos y no hay registros propios. Prueba que el
     cruce no inventa diferencias; que las encuentra lo prueban `cruce.spec`, la compuerta y la jornada con su contraste.
5. Sentry (API, solo lectura, últimas 24 h de `dev`): 0 errores del cruce y ninguno nuevo de la versión. Hay 5 avisos, todos de
   antes de esta fase: 4 de consultas repetidas en la API (`novedades`, `bodega/retenidos`, `devoluciones/consulta` y
   `operacion/resumen`) y `sw.js load failed` en la app del repartidor, visto desde el 2026-12-16 y, en esta versión, solo con el
   WebKit de las pruebas. Sin correos ni tokens en los títulos; el usuario va sin correo, nombre, id ni IP. Registros de Railway dev
   (`api`, últimas 5.000 líneas; `worker`, 1.432): 0 trazas, 0 errores, 0 respuestas 5xx, 0 correos y 0 tokens.
6. Notificaciones de reporte para cuentas con archivos de IMILE: 0, antes y después del despliegue.

## Jornada en dev

Jornada del 2026-12-27: 8 ok, 0 fallos. De 18:08 a 18:09 de Bogotá, con `scripts/compuerta-4-4.sh dev jornada`.

- Tres guías nacieron de un archivo de llegada de ayer. Bodega clasificó A y B; A salió en la hoja del repartidor de prueba y se
  entregó en la app, con un teléfono emulado; B sigue en bodega. Los 6 eventos propios tienen hora de hoy.
- Ningún archivo cargado trae la entrega de A. El contraste va después de la medianoche (plan 29). Hasta entonces no se toca esa
  cuenta ni se le cargan archivos.
- La sesión de la consola fue la del coordinador del simulacro, pasada por el entorno: en este equipo no hay superadministrador
  de dev y para este paso basta el coordinador. El contraste puede correr igual; el paso `cierre` sí pide superadministrador.

## Copias en dev

2026-12-27, servicio `respaldo` de Railway dev. Horas de Bogotá. El punto de control se saltó: P1 dio «agente» y había un monitor
de Sentry libre.

Corrida con archivos: 921 archivos, código 0. A las 18:13, dentro de Railway, 130 s: base 5.137.320 bytes en 7 s; evidencias (405)
55.056.128 bytes en 56 s; documentos (516) 2.959.712 bytes en 67 s; 0 pendientes. El registro no dice cuántos archivos son: el
número sale de los paquetes de la copia hecha después en esta Mac, que miden lo mismo.

Corrida programada: 2026-12-27 18:20, código 0. La lanzó el horario (`*/5 * * * *`, solo para la prueba): base 5.138.062 bytes en 5 s.

Aviso de fallo: a las 18:21, con `COPIAR_BASE=0` y `COPIAR_ARCHIVOS=0`, la corrida falló con «configuración inválida», Sentry
recibió el check-in `error` y abrió «Cron failure: respaldo». La corrida siguiente, a las 18:22, salió bien y Sentry lo cerró solo.
No se comprobó a quién le llega el correo de ese aviso.

| Qué | Estado |
|---|---|
| Contraseña de `lucg_respaldo` | Generada en local, guardada en el llavero y enviada a la base solo como verificador SCRAM. El rol entra por el pooler de sesión en solo lectura |
| `URL_BASE` y `AGE_DESTINATARIOS` | Cargadas por entrada estándar; las dos llaves son de prueba |
| Clave propia de Supabase (`sb_secret_`) | Funciona: con ella bajaron los archivos |
| `RESPALDO_ACTIVO` | `1` en el entorno `dev` de GitHub, creada después de la primera corrida buena |
| Horario | `0 6 * * *` (01:00 de Bogotá), leído del servicio vivo; reinicio `NEVER` |
| Variables al terminar | `COPIAR_BASE=1`, `COPIAR_ARCHIVOS=0`: el destino de dev se pierde al terminar |
| Registros | Solo etapas, tamaños y segundos; ningún secreto |

- Corrida nocturna: 2026-12-28 01:00, bien (`EXITED`, 45 s). La lanzó el horario definitivo; el registro dice «base: lista»,
  5.416.611 bytes en 5 s.
- Hallazgo: `age` 1.4 crea por defecto llaves de un tipo nuevo (`age1pq…`) y no deja mezclarlas con las clásicas (`age1…`). Con una
  de cada tipo la copia fallaría. `copias.md` pide ahora que las dos sean del mismo tipo.

## Restauración de dev

2026-12-27, en una Mac, con una copia de dev hecha con la imagen `lucg-respaldo` y las variables del servicio (base, 405
evidencias y 516 documentos; 6 min 14 s, casi todo en bajar los archivos). Se restauró con `scripts/restaurar-ensayo.sh`.

Tiempo total: 32 s (completa, llave de prueba 1). Solo la base, con la llave de prueba 2: 17 s.

| Comprobación | Dev | Restaurado |
|---|---|---|
| Envíos | 2.634 | 2.634 |
| Eventos | 6.236 | 6.236 |
| Usuarios | 26 | 26 |
| Archivos | 921 | 921 (56.410.753 bytes) |
| Última migración | `20261228000100` | `20261228000100` |

- Filas: 82 tablas y 176.309 filas, iguales a las del volcado. RLS en las 75 tablas de `app`.
- El permiso de `lucg_api`, el trigger de usuarios, el ingreso, un usuario nuevo, `/health`, `/yo` y `/cruce/avance`: todo en ok en las
  dos corridas. La lectura de `/cruce/avance` se agregó al script, con su prueba.
- Corrección posterior: la lectura de `/cruce/avance` solo comprobaba la respuesta 200, así que en esas dos corridas no prueba que la
  API viera los datos del cruce. El script lee ahora `/cruce/dias` y exige al menos un día. Repetido el 2026-12-27 con una copia de la
  base **local** (solo la base): todo en ok, 17 s. Con una copia de dev no se repitió, porque la copia ya se había borrado.
- La red no se cortó: el usuario confirmó que era de confianza. La pila se borró sola al terminar, sin contenedores ni volúmenes.
- El tiempo es el del script. Una restauración real en un proyecto alojado no está ensayada y tarda más.

Copias borradas: sí. También las dos llaves privadas de prueba. El servicio de dev sigue cifrando para esas dos llaves, que ya nadie
puede abrir; no importa, porque su destino se pierde al terminar cada corrida.

## Ensayo completo

2026-12-27, dev, con cuentas de ensayo propias. `scripts/compuerta-4-4.sh dev todo`:

Compuerta 4.4: 44 ok, 0 fallos

| D-20 | Resultado |
|---|---|
| Arranque | Cuenta nueva con contrato, 2 repartidores, vehículo y tarifas; 12 de 12 envíos nacieron de los archivos de dos meses |
| Conteo inicial | 3 leídos y 1 código sin envío; el no leído quedó como no encontrado y NO_UBICADO; el conteo no creó envíos ni eventos |
| Días simulados | 14 días: sin diferencias, sin movimiento, en espera que se completa al llegar su archivo y uno por explicar |
| Avance | Se detiene en 5 con el día por explicar y, con la causa anotada, llega a 13 días seguidos; el décimo es el día 11 |
| Error de la plataforma | La cuenta vuelve a 0; el coordinador recibe 403 al marcarlo corregido y el superadministrador sí puede; el logro de los diez días se conserva |

Son días simulados sobre fechas pasadas: no cuentan para H4, que sigue pendiente de diez días reales.

Práctica: 48 envíos y 48 envíos. `scripts/sembrar-practica.sh dev`, dos veces seguidas (la primera con `--usuarios`). El primer total
sale de los conteos de la primera siembra (24 y 24 creados); el segundo, de la base después de la segunda: 48 envíos y 3 importaciones.

Credenciales: se renovó la clave del superadministrador de dev dedicado a las compuertas (fase 1.5) con
`scripts/sembrar-usuario-e2e.sh`, y se crearon tres usuarios de práctica. Las claves están solo en el llavero.

## Guías seguidas en dev

2026-12-27, con las personas de la cuenta de práctica y los datos de `sembrar-practica.sh`. Se siguieron los 45 pasos de
las tres guías (Coordinación 16, Bodega 9, Repartidor 20) y se corrigió el texto donde no coincidía con la pantalla.

| Guía | Paso | Se pudo | Corrección |
|---|---|---|---|
| Coordinación | 1.1 Entrar a «Cargar archivo» y elegir el Excel | sí | Se añadió revisar «Cuenta» antes de cargar: la consola abrió con otra cuenta elegida. |
| Coordinación | 1.2 «Cargar»; subir dos veces no duplica | sí | Ninguna. Comprobado en dev (24 repetidas, 6 creadas). |
| Coordinación | 1.3 «Importaciones» en Completada; abrir la que tiene errores | sí | Ninguna. |
| Coordinación | 2.1 «Operación»: tocar la tarjeta con cifra | sí | Ninguna. |
| Coordinación | 2.2 «Pendientes» y filtro «Plazo» | sí | Ninguna. |
| Coordinación | 3.1 «Nueva hoja» y «Crear hoja»; vehículo vencido; una por día | sí | Ninguna. El vencido se probó con un vehículo que ya tenía el SOAT vencido; la hoja no se creó. |
| Coordinación | 3.2 Asignar y «Registrar salida» | sí | Se añadió que el kilometraje es opcional y que se confirma en dos ventanas. |
| Coordinación | 4.1 «Novedades»: «Autorizar intento extra» y «Devolver» | sí | Ninguna. Comprobado en local: en la práctica de dev no se puede agotar intentos hoy. |
| Coordinación | 4.2 «Conflictos»: «Ver detalle», «Aplicar», «Descartar» | sí | Ninguna. |
| Coordinación | 5.1 «Marcar faltante» y «Confirmar faltante» | sí | Ninguna. |
| Coordinación | 5.2 «Legalizar», desmarcar, «Registrar regreso» | sí | Ninguna. «Legalizar» y el desmarcado, en local (la cuenta de práctica no tiene recaudo); «Registrar regreso», en dev y local. |
| Coordinación | 6.1 «Inventario», «Cerrar conteo», no encontrados y no identificados | sí | Ninguna. |
| Coordinación | 7.1 «Registrar inicio» | sí | La ventana pide «Primer día» y confirmar: se añadió. |
| Coordinación | 7.2 Ver el resultado y abrir el día | sí | Ninguna. «Faltan archivos de IMILE» se vio en el historial del día; «Falta el reconteo» no se pudo provocar (solo código). |
| Coordinación | 7.3 «Anotar causa» y «Anotar causa a las…» | sí | Ninguna. El botón para varias se vio, no se usó. |
| Coordinación | 7.4 «Guardar causa» y «Corregir causa» | sí | La corrección pide motivo y «Guardar corrección»: se añadió. |
| Bodega | 1.1 «Clasificar»: escanear, Enter o «Usar cámara» | sí | Ninguna. Código escrito; la cámara abre (simulada), no leyó un rótulo real. |
| Bodega | 1.2 «Confirmar zona» | sí | Ninguna. |
| Bodega | 2.1 Escanear en la hoja y «Bulto asignado a esta hoja.» | sí | Ninguna. |
| Bodega | 2.2 «Registrar salida» | sí | Se añadió que el kilometraje es opcional y que se confirma en dos ventanas. |
| Bodega | 3.1 «Cierre de ruta» y aviso de teléfono sin sincronizar | sí | Ninguna. |
| Bodega | 3.2 «Registrar regreso» (apagado si falta un bulto) | sí | Ninguna. |
| Bodega | 4.1 «Inventario», «Abrir conteo» | sí | Ninguna. |
| Bodega | 4.2 Escanear estantes, «Ya leído», avisar a coordinación | sí | Ninguna. |
| Bodega | 5.1 «Retener», motivos, observación con «Otro motivo», «Retenidos» | sí | Ninguna. |
| Repartidor | Instalar en iPhone con Safari (sin número) | sí | Ninguna. Coincide con la pantalla de la app y con la guía de Apple. Por confirmar con los teléfonos reales (D-15). |
| Repartidor | Instalar en Android con Chrome (sin número) | sí | La ayuda actual de Google dice «Instalar y crear acceso directo»: se añadió. «Instalar» se vio simulando el aviso del navegador. Por confirmar con los teléfonos reales (D-15). |
| Repartidor | 2.1 «Entrar», avisos y «Registrar este teléfono» | sí | Ninguna. En dev no salió casilla. |
| Repartidor | 3.1 «Escanear bulto» | sí | Ninguna. La cámara abre (simulada); no leyó un código real. |
| Repartidor | 3.2 «Escribir código», «Recibido» y «Recibido (por subir)» | sí | Ninguna. |
| Repartidor | 4.1 «Iniciar ruta» y «Actualizar» | sí | Con señal y sin salida de bodega la app no acepta el inicio: se añadió esperar la salida. |
| Repartidor | 5.1 Tocar la parada | sí | Una parada de IMILE sin destinatario no tiene nombre: ahora dice «el nombre de la parada o su número». |
| Repartidor | 5.2 «Entregar» | sí | Ninguna. |
| Repartidor | 5.3 «Reportar novedad» (botón) | sí | Ninguna. |
| Repartidor | 5.4 Quién recibe y nombre | sí | Ninguna. |
| Repartidor | 5.5 Tipo y número de documento | sí | Ninguna. |
| Repartidor | 5.6 «Tomar foto» y aviso | sí | Ninguna. |
| Repartidor | 5.7 Cobro y casilla | sí | Ninguna. Comprobado en local (la práctica de dev no tiene recaudo). |
| Repartidor | 5.8 «Guardar entrega», «Firma», entrega parcial | sí | Ninguna. Firma y entrega parcial en local; guardar, en dev. |
| Repartidor | 6.1 «Reportar novedad» y causa | sí | Ninguna. |
| Repartidor | 6.2 Foto si la causa la pide | sí | Ninguna. |
| Repartidor | 6.3 «Guardar novedad», «Acordé otra fecha» | sí | Ninguna. |
| Repartidor | 7.1 Volver la señal y «Todo subido» | sí | Ninguna. |
| Repartidor | 7.2 «No se pudo subir» y «Entendido» | sí | Ninguna. |
| Repartidor | 8.1 «Salir» | sí | Ninguna. |

**Solo en local, no en dev:** el cobro, «Legalizar», «Autorizar intento extra», «Devolver», la firma y la entrega parcial.
La práctica de dev no tiene recaudo ni intentos agotados.

**Sin comprobar:** leer un código real con la cámara (se simuló), instalar la app en teléfonos reales (D-15), «Falta el
reconteo» (no se pudo provocar) y anotar una causa a varias diferencias a la vez (se vio el botón, no se usó).

**Defectos de pantalla encontrados.** Los tres primeros se corrigieron en el ciclo 2. Visto en dev el 2026-12-28: la barra de la
consola con el rol de coordinador, a 360, 768 y 1440 px (nada se sale y aparece el nombre). El texto nuevo de la app está en los
archivos que sirve dev, pero no se abrió esa pantalla. Que un faltante no baje al teléfono solo tiene prueba automática.

| Defecto | Corrección | Comprobación |
|---|---|---|
| App: un bulto marcado faltante seguía en la lista como «Por recibir» | La ruta del teléfono ya no trae bultos faltantes, siniestrados ni anulados | `test_faltante_no_baja_en_la_ruta_del_telefono` (solo el faltante) |
| App: con señal y sin salida de bodega, el texto invitaba a iniciar y el servidor lo rechazaba | El texto pide «Actualizar» si hay señal; sin señal se puede iniciar igual (WR-03). El botón sigue activo | `MiHoja.test.tsx` |
| Consola: el selector «Cuenta» se salía de la barra y al lado de «Salir» aparecía un id | Etiqueta al lado del selector; `/yo` trae `nombre` y la barra lo muestra | `test_yo.py`, `Marco.test.tsx` y medida en 360, 412, 768, 1024 y 1440 px en local: nada se sale |
| Consola: con el rol de bodega se pide la lista de cuentas y responde 403 | Sin corregir: no se nota en la pantalla | — |

## Contraste con registros propios

2026-12-28, a la 1:35 de Bogotá, con `scripts/compuerta-4-4.sh dev contraste` sobre la jornada del 2026-12-27.

Contraste: 7 ok, 0 fallos

- Estados del día, en el historial: EN_ESPERA → POR_EXPLICAR → SIN_DIFERENCIAS.
- Sin los dos archivos, el día quedó en espera. Con los archivos cargados pero sin la entrega de A, quedó por explicar con una sola
  diferencia: `APP_SIN_ARCHIVO`, la de A. Al llegar A en el archivo de entregas quedó sin diferencias.
- El registro de bodega coincidió: B, clasificado y sin entregar, no salió como diferencia.
- La entrega de F, sin hoja de ruta, se contó aparte (1).

VISTO_SIN_ARCHIVO: no se ensayó en dev; solo en test_medicion.py, porque en una cuenta de IMILE todo envío nace de un archivo.

## Trazabilidad

«Preparado; falta ejecutarlo» quiere decir que la fase dejó la herramienta o el runbook, pero que el paso lo hacen personas.

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 preparación y ensayo; el arranque queda en un runbook | 25, 29 | `scripts/compuerta-4-4.sh dev todo` | «Ensayo completo»; `docs/runbooks/arranque-mvp.md`. El arranque real, sin fecha |
| D-02 solo IMILE | 10, 11, 25 | `sembrar-practica.test.sh`; compuerta: los envíos nacen de los archivos | «Ensayo completo», fila «Arranque» |
| D-03 mes en curso y anterior | 06, 17, 25 | `medir_volumen.py`; compuerta con archivos de dos meses | «Volumen» y «Ensayo completo»; runbook, sección 5 |
| D-04 conteo total el día del arranque | 07, 24, 25 | compuerta, paso de conteo | «Ensayo completo», fila «Conteo inicial»; runbook, sección 5 |
| D-05 lo de la calle vuelve la noche antes | 25 | ninguna automática: es un paso de personas | runbook, sección 4: preparado; falta ejecutarlo |
| D-06 cruce contra los archivos, más el reconteo | 04, 06, 07, 11, 13 | `test_no_circular.py`, `test_independencia.py`, `test_reconteo_sin_correo.py`; contraste en dev | «Comprobaciones en dev» y «Contraste con registros propios» |
| D-07 un día explicado no se daña | 08, 11, 15, 18 | `test_avance.py`, `test_api.py` | «Ensayo completo», fila «Avance» |
| D-08 días seguidos y error de la plataforma | 08, 15 | `test_avance.py`, `test_un_error_corregido_vuelve_a_empezar_el_dia_siguiente` | «Ensayo completo», fila «Error de la plataforma» |
| D-09 pantalla en la consola | 02, 14, 16, 18 a 21 | `e2e/cruce.spec.ts` | «Ciclo 1» y «Comprobaciones en dev» |
| D-10 los diez días cuentan con todos en la app | 15, 19, 25 | `test_api.py`, `test_cambiar_el_inicio_exige_motivo_y_quedan_las_dos_filas` | runbook, secciones 7 y 8: preparado; falta ejecutarlo |
| D-11 una guía en PDF por rol | 22, 23, 29 | `scripts/guias-pdf.sh --comprobar` | «Guías seguidas en dev» |
| D-12 práctica en dev, repetible | 10, 29 | `sembrar-practica.test.sh`; dos siembras seguidas en dev | «Ensayo completo»: 48 envíos y 48 envíos |
| D-13 piloto y luego el resto | 25 | ninguna automática: es un paso de personas | runbook, secciones 6 y 7: preparado; falta ejecutarlo |
| D-14 entregas de quien no usa la app, aparte | 07, 14, 19, 20 | `test_la_entrega_sin_hoja_se_cuenta_aparte_y_no_es_diferencia` | «Revisión final», S-10 |
| D-15 las 11 pruebas con teléfonos reales | 25 | ninguna: exigen teléfonos reales | requisito del piloto, `03.5-HUMAN-UAT.md`: preparado; falta ejecutarlo |
| D-16 copias propias, un interruptor para cada una | 05, 09, 28 | `respaldo.test.sh`; corridas en dev | «Copias en dev». En prod: preparado; falta ejecutarlo |
| D-17 copias cifradas fuera de Supabase | 05, 09, 12, 28 | `respaldo.test.sh`; descifrado con cada llave | «Restauración de dev». La cuenta externa de LUCG y las llaves de prod: preparado; falta ejecutarlo |
| D-18 plan de pago antes de sumar a todos | 05, 25 | `respaldo.test.sh` (aviso al 60 %) | runbook, secciones 1 y 7: preparado; falta ejecutarlo |
| D-19 restauración ensayada con una copia de dev | 12, 28 | `restaurar-ensayo.test.sh`; ensayo real | «Restauración de dev»: 32 s, conteos iguales. En un proyecto alojado no se ensayó |
| D-20 ensayo completo en dev y promoción | 24, 27, 29, 30 | `scripts/compuerta-4-4.sh` | «Ensayo completo» y «Contraste con registros propios»; la promoción, en «Cierre». H4 sigue pendiente de diez días reales |
| D-21 el coordinador carga los datos de arranque | 25 | ninguna automática: es un paso de personas | runbook, sección 2: preparado; falta ejecutarlo |

| Criterio | Prueba | Evidencia |
|---|---|---|
| SC1 el cruce compara por otra vía; quitar una entrega la hace aparecer | `test_no_circular.py`, `test_independencia.py` | «Revisión final», R1; «Contraste con registros propios» |
| SC2 el coordinador ve los días, anota y corrige causas | `e2e/cruce.spec.ts`, `test_api.py` | «Ciclo 1» y «Ensayo completo» |
| SC3 los diez días cuentan desde el inicio registrado | `test_avance.py`; compuerta | «Ensayo completo», con días simulados |
| SC4 entregas sin hoja aparte y reconteo sin correos | `test_comparacion.py`, `test_reconteo_sin_correo.py` | «Comprobaciones en dev», punto 6: 0 notificaciones |
| SC5 copias diarias cifradas, con interruptor y aviso | `respaldo.test.sh`; corridas en dev | «Copias en dev». En prod: preparado; falta ejecutarlo |
| SC6 una copia de dev restaurada aparte | `scripts/restaurar-ensayo.sh` | «Restauración de dev» |
| SC7 guía por rol y práctica repetible; cada guía seguida | `guias-pdf.sh --comprobar`, `sembrar-practica.test.sh` | «Guías seguidas en dev», con lo que solo se vio en local y lo que no se comprobó |
| SC8 ensayo completo, runbook con responsables y promoción | `scripts/compuerta-4-4.sh dev todo` | «Ensayo completo», `arranque-mvp.md` y «Cierre» |

## Cierre

PR del ciclo 2: #135, fusionado por el bot (`cad69706`). Despliegue a dev 52252060296: todos los trabajos en `success`, también el
paso «Desplegar copias (Railway)» y las pruebas de Playwright contra dev.

Ensayo completo repetido en dev el 2026-12-28 con ese código: `scripts/compuerta-4-4.sh dev todo`, 44 ok, 0 fallos.

Antes de promover se leyeron los runs «Despliegue a prod»: ninguno en espera. El de la 4.3 (52015081757) lo aprobó jaras97 y terminó
en `success`. No había PR abiertos hacia `main`.

PR de promoción: #136, fusionado en `main` por `scripts/promover-prod.sh` (`eb70e80`). Lleva las migraciones 0032 (cruce) y 0033 (rol
de copias). Run 52258765671: en espera de la aprobación de jaras97 al escribir esto; lo aprueba jaras97 en el entorno `prod`.

H4 sigue sin marcar: pide diez días reales de operación.
