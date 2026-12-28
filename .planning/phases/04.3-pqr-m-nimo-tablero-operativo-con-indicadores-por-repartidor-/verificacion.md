# Verificación de la fase 4.3: PQR, tablero Operación, indicadores y semáforo

Solo ids técnicos, conteos, semillas, tiempos y estados.

## Revisión final

2026-12-26. La revisión del diff contra `origin/dev` la hicieron **tres revisores independientes de solo lectura** (backend de
PQR, backend de operación y frontend), no las skills `/simplify` y `/code-review`. Una **segunda revisión independiente**
miró las correcciones (`b80f432e..24775d1f`). Los commits de este plan tuvieron revisión propia del diff.

### Primera revisión: 0 críticos, 5 importantes, 13 menores

| Hallazgo | Nivel | Resolución |
|---|---|---|
| PQR M-01: un bulto siniestrado desaparecía del cierre de la hoja | Menor | `d2fa929c` |
| PQR M-02: responder consultaba Storage con la transacción abierta | Menor | `c181c2b5` |
| PQR M-03: un siniestro deshecho no se podía volver a declarar | Menor | `48c9a8f4` |
| PQR M-04: ninguna prueba con dos sesiones | Menor | `f2458de6`, para la respuesta. El candado del envío al declarar un siniestro sigue sin prueba de dos sesiones |
| Operación 1: la entrega de un conflicto sin hoja se atribuía a otro o a nadie | Importante | `9075e13c` |
| Operación 2: la entrega de IMILE tardía salía «sin hoja de ruta» | Importante | `89653d39` |
| Operación 3: «Pendientes al cierre» contaba un día sin terminar | Menor | `c1f81d8a` |
| Operación 4: detalle e indicadores discrepaban en la hora de entrega | Menor | `7de7c623` |
| Operación 5: la entrega por transportador tercero cuenta como tarde | Menor | Sin corregir: ningún módulo emite ese evento. ADR-037 «Límites conocidos» (`c1f81d8a`) y `deferred-items.md` |
| Web I-1: un reintento tras perder la respuesta llevaba otra clave y otra versión | Importante | `6afbf5ab` |
| Web I-2: volver a la pestaña cambiaba la versión en silencio | Importante | `6afbf5ab` |
| Web I-3: un refresco fallido desmontaba la hoja y el envío | Importante | `1ab03c13`, `a21c889c` |
| Web M-1: devolver no refrescaba el tablero ni el contador | Menor | `cb2f2190` |
| Web M-2: la nota que se escribía desaparecía | Menor | `cdad94e5` |
| Web M-3: el foco se perdía al elegir o quitar el envío | Menor | `dd035562` |
| Web M-4: la guarda de la regla 5 quedó más floja | Menor | `f6a4cb6d`. Pasar `new Date()` sin argumentos como hora de cálculo en `HojaRuta.tsx` sigue sin detectarse |
| Web M-5: `operacion.spec` dejaba vencidos para siempre en dev | Menor | `29868057` |
| Web M-6: la primera pantalla no se comprobaba en `preview` sin el permiso | Menor | `67a8df9b` |

Simplificaciones propuestas: consulta de eventos común, `exigir_existente` y serializador común (`24775d1f`); «hoy en
Bogotá», rechazo por campo y textos sin uso (`857eb1eb`); el total de PQR que se comparaba consigo mismo (`fdf61f4f`);
`leer()` sin corregir (`deferred-items.md`).

### Segunda revisión, sobre las correcciones: 0 críticos, 0 importantes, 3 menores

| Hallazgo | Resolución |
|---|---|
| Con `SINIESTRO_NO_ADMITIDO` el diálogo seguía ofreciendo el bulto | `cab8ead4` |
| El foco saltaba al envío aunque ya se escribiera en otro campo | `38ab02c7` |
| Deshacer una entrega no devolvía los tramos a como estaban | `807f711b` |

### Encontrado en este plan

- `pnpm --filter web build` fallaba por un tipo en `DialogosPqr.test.tsx` (lo trajo `6afbf5ab`; `pnpm typecheck` no mira las
  pruebas). Corregido en `f2ce10f0`.
- A `CIERRE_VACIO` de `HojaRuta.test.tsx` le faltaba `siniestrados` (`fdf61f4f`).

### Puntos revisados a mano

Rutas relativas a `apps/api/app/` salvo que digan otra cosa.

1. **Una sola definición.**
   - «Sin asignar»: solo en `modules/operacion/consulta.py` (`SITUACION`); el resumen, la lista y el contador la reusan.
   - Nivel del semáforo: una regla, escrita tres veces: `modules/envios/vencimientos.py` (`nivel`), el SQL de
     `modules/operacion/consulta.py` (`SITUACION`, mismos bordes, `test_pendientes.py::test_bordes`) y
     `packages/ui/src/lib/plazo.ts` (excepción de ADR-037 §8). La primera y la última comparten `plazo.casos.json`.
   - Plazo de PQR: `modules/pqr/plazos.py` (`plazo_de`, `tope_por_vencer`); `filtros.py` usa el mismo tope y el
     vencimiento sale siempre de `envios/festivos.sumar_habiles`. La consola no calcula plazos.
2. **PR-11.** Fuera de `modules/operacion` solo `api/v1/router.py` la importa, para registrar las rutas. En la consola solo
   `Indicadores.tsx` pide los indicadores.
3. **Sin DELETE en `pqr`.** No hay ruta ni sentencia de borrado; la migración 0031 revoca `update, delete` a `lucg_api`,
   concede `update` solo por columnas en `pqr` y un disparador hace inmutable `pqr_movimientos`.
4. **Datos personales.** La auditoría (`modules/pqr/servicio.py`, `movimientos.py`) lleva códigos, fechas e ids, sin nombre,
   contacto, descripción, notas, motivos ni valor declarado. `app.idempotencia` guarda el id y el hash del cuerpo
   (`core/idempotency.py`). `modules/pqr` no escribe registros y Sentry no recoge cuerpos ni variables
   (`core/observabilidad.py`). **Salvedad:** el motivo del siniestro es texto libre y va al evento como
   `soporte`; el diálogo avisa que no lleve nombres ni contactos, y la API no lo filtra (`deferred-items.md`).
5. **C1 a C11.**

| C | Resuelto en |
|---|---|
| C1 | `apps/web/src/consola/pantallas/DialogosPqr.tsx` (un valor por bulto marcado) y `modules/pqr/siniestro.py` |
| C2 | `supabase/migrations/20261227000000_0031_pqr.sql` (`pqr_movimientos`), `docs/legal/datos-personales.md` (DP-06) e `impacto-por-fase.md` |
| C3 | `docs/legal/impacto-por-fase.md` y `docs/legal/polizas-y-siniestros.md`: indemnización desde 5.1 |
| C4 | La migración 0031 no tiene columna CUN; anotado en `docs/legal/impacto-por-fase.md` |
| C5 | `docs/adr/ADR-015-derivados-recalculables-con-huella.md` (enmienda) y ADR-037 §8 |
| C6 | `modules/operacion/indicadores.py` (`ORIGENES`, los cinco) |
| C7 | `apps/web/src/consola/lib/textosIndicadores.ts` y `modules/operacion/exportacion.py`: «por bulto, no por envío» |
| C8 | `modules/operacion/indicadores.py` y el texto de «Cumplimiento» en `textosIndicadores.ts` |
| C9 | `packages/ui/src/componentes/consola/semaforo-plazo.tsx` y su prueba: «Por vencer» |
| C10 | `apps/api/tests/envios/test_plazos.py`: con el 8 de diciembre festivo, vence el 9 |
| C11 | `.planning/ROADMAP.md`, fase 4.3: criterios y requisitos R51, R53 y R54 |

6. **Nada de lo aplazado quedó construido.** Sin portal, seguimiento ni formulario público, montos, tarifas o indemnización,
   avisos por WhatsApp ni correos (WhatsApp es solo un canal por el que llega una PQR), rol de gerencia ni indicadores de
   costos. `envios/estados.py` y `jobs/` no cambian: sin estados, tipos de evento ni tareas nuevas. `core/permisos.py` suma
   los cuatro permisos de ADR-037 §13.

## Suite local

2026-12-26, base local recreada con `just db-reset` (cadena 0001 a 0031, 31 migraciones). Migraciones de la fase frente a
`origin/dev`: solo `20261227000000_0031_pqr.sql`. Los pasos del `<verify>` se corrieron por partes, no en una sola cadena.

Orden: `db-reset`, `just test` sin sembrar nada antes, los arreglos de la segunda revisión, comprobaciones sobre el código
final, otro `db-reset`, servicios, siembra, e2e y contrato.

### Sobre el código final (`807f711b`)

| Comprobación | Resultado |
|---|---|
| `pnpm test` | web 1.601, repartidor 580, ui 135; 0 fallos |
| `just lint` (ruff, formato, mypy, eslint, typecheck) | 0 |
| `pnpm --filter web build` y `pnpm --filter driver build` | 0 y 0 |
| `tests/operacion` (con `ruff` y `mypy app`) | 175 en verde; cobertura de `operacion` con solo estas pruebas 99 % (681, 2 sin cubrir) |
| `just test-scripts` | 0 |
| `pnpm e2e` (`local` y `consola-imile`) | 111 en verde, 0 saltadas; incluye `pqr` y `operacion`; `cierre_ms=1091` |
| `scripts/contrato-api.sh local` | VERDE (abajo) |

Los e2e no se habían corrido en este plan antes de los arreglos: no hubo nada que repetir.

### API completa (antes de `807f711b`)

`just test` corrió con `apps/api` en `fdf61f4f`. Después solo cambiaron en `apps/api` `operacion/tramos.py` y
`test_tramos.py` (tres pruebas más), cubiertos por la fila de `tests/operacion`; **la suite completa de la API no se repitió**.

| Comprobación | Resultado |
|---|---|
| `pytest --cov` | 8.539 en verde, 3 saltadas, 0 fallos, sin deselecciones; incluye `test_pendientes_sin_repartidores` |
| Cobertura global | 99,34 % (19.531 sentencias, 129 sin cubrir) |
| Cobertura `envios` | 99 % (2.813, 8 sin cubrir) |
| Cobertura `pqr` | 99 % (740, 3 sin cubrir) |
| Cobertura `operacion` | 100 % (670, 0 sin cubrir) |
| Cobertura `reportes` | 99 % (1.610, 4 sin cubrir) |
| Cobertura `conectores/imile` | 99 % (1.466, 4 sin cubrir) |
| Demás umbrales del `justfile` | todos cumplidos |

### Contrato de API en local

181 operaciones probadas (16 excluidas), 3.997 casos, **0 respuestas 5xx**, 0 respuestas 401, 16 s, semilla `9533892902`.
31 escrituras con 2xx: `/devoluciones/consulta` 13, `/bodega/clasificacion/lecturas` 10, `/devoluciones/marcas` 7 y
`/diagnostico/ping` 1. Filas nuevas: solo 7 en `app.idempotencia`. 191 incumplimientos informativos.

### Cliente de la API

Regenerado como en `ci.yml`: `packages/api-client/src/schema.ts` sin cambios. `openapi.json` es igual en contenido y distinto
solo en el formato del texto; se dejó el del repositorio.

### Fallos vistos

- `pnpm --filter web build`: error de tipos en una prueba de la fase. Corregido en `f2ce10f0`.
- `rutas.spec` (vehículos), que había fallado en el plan 30 por datos viejos: sus pruebas pasan sobre la base nueva.

### Después del plan 31, antes del ciclo 1 (código en `e9ee3980`)

Sobre la base ya sembrada y usada por los e2e, no recién creada.

| Comprobación | Resultado |
|---|---|
| API completa en `2e39fa16`, con `tramos.py` definitivo | 8.537 en verde, 3 saltadas, **5 fallos por los datos de la base** (abajo) |
| `pnpm --filter web test`, `typecheck`, `lint`, build de web | 1.602 en verde; 0, 0 y 0 |
| Playwright `local-driver` y `local-driver-webkit`, app compilada | 33 en verde, 1 saltada (escenario solo de WebKit) |

Los cinco fallos: `test_pendientes_sin_repartidores`, que pide una base sin repartidores y pasa sobre la recién creada; y
cuatro de `test_migracion_0011.py`, cuyo auxiliar borraba a los superadministradores y chocaba con la llave foránea de
`pqr`. El auxiliar ahora les quita el rol (`e9ee3980`): las 43 del archivo pasan. La suite completa no se repitió después;
la corre CI sobre una base vacía.

### No comprobado aquí

- Proyectos `preview` y `dev` de Playwright; el semáforo de la app a la vista, en un navegador o un teléfono.
- Lighthouse, lector de pantalla y el aspecto a 412, 1024 y 1440 px después de los arreglos. El foco del envío solo se
  probó en jsdom.

## Ciclo 1

`just cierre-fase` el 2026-12-26, de 14:10 a 15:13 de Bogotá. Se corrió el script de la receta,
`scripts/cierre-fase.sh`, para poner el título; la receta no lo admite.

PR del ciclo 1: #130 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/130), fusionado por `lucglogisticsbot`; SHA de
fusión y release `7dd1424d0c34057737dee04c4e8a094bdacf1e48`. Cabeza del PR: `a4585daa`.

| Paso | Run | Resultado |
|---|---|---|
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/51994961238 | `cambios`, `guardia`, `api`, `web` y `visual-sitio` en success; `e2e-preview` falló y pasó al relanzar solo ese job |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/52001082955 | `cambios`, `migraciones / migrar`, `desplegar-api`, `apps`, `sentry`, `sembrar-e2e` y `e2e / verificar` en success |
| e2e-dev (job del mismo run) | mismo run | 168 en verde y 6 saltadas; `cierre_ms=1660` |

### El fallo de `e2e-preview`

- `consola-sesion.spec`, «entra al diagnóstico», falló tres veces: a los 5 s la pantalla seguía en «Cargando…» y sin la
  respuesta de `/health` ni de `/yo`. La otra prueba del archivo, la primera pantalla sin `operacion.ver`, pasó.
- La vista previa habla con la API de dev, que aún corría el código de la 4.2. Medida desde esta máquina después del fallo,
  `/health` tardó hasta 8,4 s en una primera tanda y, en otra de 30 llamadas, 6 pasaron de 2,9 s (de 3,0 a 5,8 s).
- Se trató como fallo de infraestructura y se relanzó una vez el job (5 en verde, 1 saltada). No se cambió la prueba.
- La causa de la lentitud no se averiguó. Después del despliegue, 30 llamadas dieron de 0,20 a 0,84 s.

### Specs nuevos y primera pantalla

- `operacion.spec`: sus tres pruebas pasaron en dev. No salió `HORA_SALIDA_INVALIDA`.
- `pqr.spec`: pasaron dos; la del siniestro se saltó por ser solo local.
- `consola-sesion.spec`: en dev, `/consola` abrió «Operación»; en `preview`, sin `operacion.ver`, abrió lo anterior.
- Las otras 5 saltadas: una de `driver-sin-red`, una de `reportes`, una de `login`, una de `rls-externos` y una de
  `consola-imile`.

### Contrato de API en dev

**VERDE**: 181 operaciones probadas (16 excluidas), 3.997 casos, **0 respuestas 5xx**, 0 respuestas 401, **92 s de los 360**,
semilla `6051309151`. 28 escrituras con 2xx: `/devoluciones/marcas` 11, `/bodega/clasificacion/lecturas` 8,
`/devoluciones/consulta` 8 y `/diagnostico/ping` 1, todas de la lista admitida. 185 incumplimientos informativos.

### Migración 0031 en dev

El job aplicó `20261227000000_0031_pqr.sql` («Apply 1 migration», `db push` terminado, y la lista de migraciones la muestra en
local y remoto). Por el MCP de Supabase (dev, solo lectura):
`list_migrations` incluye `20261227000000` (`0031_pqr`) y `list_tables` muestra `app.pqr` y `app.pqr_movimientos` con RLS
activa.

## Comprobaciones en dev

2026-12-26, después del ciclo 1, con las cuentas del simulacro (solo existen en dev). El primer intento lo bloqueó el hook
porque el nombre de la entrada del llavero iba en una variable; con los nombres literales, que es lo que la guardia admite
para entradas que no son de GitHub, pasó. Las medidas se hicieron con un spec temporal que no se versionó.

1. Tiempos en dev: resumen 1,09 s, 0,53 s y 0,74 s (tope 2 s); contador 0,23 s, 0,24 s y 0,24 s; indicadores de 31 días, el
   rango máximo, 2,96 s, 2,20 s y 2,37 s (tope 5 s). Una segunda tanda dio como máximo 1,08 s, 0,23 s y 2,42 s.
2. Lighthouse /consola/operacion: móvil performance=94 accessibility=100 best-practices=100; escritorio performance=99
   accessibility=100 best-practices=100. Los JSON quedaron fuera del repositorio.
3. Anchos, sin desplazamiento horizontal de la página: consola a 412, 1024 y 1440 px en Operación, Pendientes, Indicadores,
   PQR, Registrar PQR y la ficha de una PQR; app a 360 y 412 px en «Mi hoja» y en la parada.
4. Descarga de la ruta: en una ruta de prueba con una parada, trae `amarillo_desde` y `fecha_limite`, y la versión es la misma
   en dos descargas. Los bultos se desasignaron al terminar.
5. Sentry y registros: la organización de Sentry de LUCG no se puede consultar desde la sesión, como en 4.2; el job `sentry`
   registró la release. Registros de Railway dev (`api`, últimas 5.000 líneas; `worker`, 376), leídos antes de estas medidas:
   0 trazas, 0 errores, 0 respuestas 5xx y 0 correos. No se buscaron nombres y los registros no llevan hora. `web` y `driver`:
   0 errores de consola, 0 excepciones y 0 respuestas 5xx al recorrer las pantallas del punto 3.
6. «Por vencer sin asignar»: 46 de 54 por vencer, y **0 son de las dos cuentas IMILE**. Los 206 envíos IMILE con plazo
   pendiente ya están vencidos y sin asignar, y pesan en «Vencidos» (390, 365 sin asignar). Son datos de prueba de dev. Es el
   límite conocido de ADR-037; no se corrige aquí.

## Ciclo 2

`scripts/cierre-fase.sh` el 2026-12-26, de 15:34 a 16:35 de Bogotá. Lleva la verificación, la auditoría de seguridad, la
trazabilidad y un cambio en `e2e/pqr.spec.ts` (T-4.3-61), por el que volvieron a correr los e2e.

PR del ciclo 2: #131 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/131), fusionado por `lucglogisticsbot`; SHA de fusión
`f44d840ec45aef45608feef897481f5983d8b5d2`. Cabeza del PR: `dae2f252`.

| Paso | Run | Resultado |
|---|---|---|
| CI del PR | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/52005019242 | success |
| Despliegue a dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/52009152395 | todos los jobs en success |
| e2e-dev (job del mismo run) | mismo run | 167 en verde, 6 saltadas y **1 inestable**: falló una vez y pasó al reintentar |
| Contrato de API (mismo job) | mismo run | VERDE: 181 operaciones, 3.997 casos, 0 respuestas 5xx, 200 s de los 360, semilla `1922617583` |

### La prueba inestable

- `driver-sin-red.spec`, «2. lo recibido sin red sobrevive al cierre de la app y sube una vez», solo en WebKit: al volver la
  señal, «Todo subido» no apareció en 45 s. El reintento pasó en 10,7 s, y en Chromium pasó a la primera.
- La fase no cambió `apps/driver/src/cola/sync.ts`, que sube la cola. Sí cambió la descarga de la ruta (`cola/ruta.ts`), que
  corre después de subir.
- En los nueve despliegues anteriores con conteo de e2e en el registro no hay ninguna prueba inestable.
- **Hipótesis sin comprobar:** el intento que dispara `online` no llegó a subir, y el siguiente es a los 2 minutos
  (`INTERVALO_MS`), más que la espera de la prueba. La cola solo borra lo que el servidor aceptó, así que sería una demora y
  no una pérdida. Queda en `deferred-items.md`.

## Promoción

Lectura previa (T-4.3-68), a las 16:35 y otra vez a las 17:01 de Bogotá, justo antes de fusionar: de los diez últimos runs
de «Despliegue a prod», seis en success, cuatro en cancelled y **ninguno en `waiting`**. No había otro PR `dev` → `main`
abierto.

PR de promoción: #132 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/132), «Fase 4.3: PQR, tablero Operación, indicadores y semáforo».

- Fusionado en `main` por el bot con `just promover-prod`; merge commit `b9d6ede3f031da7b89bdcf2b6bc35a902d0689c8`.
- **Fueron dos corridas del script.** La primera abrió el PR y salió sin fusionar, porque leyó `guardia` en pending: la espera
  de los checks terminó antes de tiempo. El script descarta ese error y no se sabe la causa. La segunda se lanzó con el CI
  terminado (run 52012117412, success).
- La vista previa del sitio antiguo en Netlify falló. No es un check exigido, la fase no toca el sitio y ya había pasado en la
  3.1. En las promociones #124 y #128 pasaba; la causa no se averiguó.
- Run «Despliegue a prod»: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/52015081757, en `waiting` a la espera de la
  aprobación de jaras97 cuando se escribió esto. El agente no lo aprueba, cancela ni relanza.
- Lleva la migración 0031 (`20261227000000_0031_pqr.sql`).
- Al desplegar, cada teléfono vuelve a descargar su ruta una vez, para traer el plazo de cada parada.

## Trazabilidad

Evidencia citada en las tablas:

- **SL**: «Suite local» (`pytest`, `pnpm test` y e2e local en verde).
- **CI**: run del PR #130 (51994961238), con `api` y `web` en success.
- **DEV**: run de despliegue a dev 52001082955 (e2e-dev 168 en verde y 6 saltadas; contrato VERDE).
- **M-n**: punto n de «Comprobaciones en dev».

Rutas de las pruebas: `api:` es `apps/api/tests/`, `web:` es `apps/web/src/consola/`, `app:` es `apps/driver/src/`.

### Decisiones

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 La registra el coordinador; el plazo corre desde que se recibió | 05, 13, 23, 30 | `api:pqr/test_registro.py::test_registrar_deja_la_pqr_abierta_con_su_plazo_e_historial` y `::test_fecha_de_recepcion_fuera_de_rango`; `api:pqr/test_plazos.py::test_plazo_del_contrato_vigente_al_recibir`; `e2e/pqr.spec.ts`, «un reclamo por pérdida se registra desde el envío…» | SL, CI, DEV |
| D-02 Dos grupos, sus plazos y el envío obligatorio en el reclamo | 02, 05, 23 | `api:pqr/test_plazos.py::test_plazo_por_clase`; `api:pqr/test_registro.py::test_reclamo_sin_envio`; `api:test_migracion_0031.py::test_un_reclamo_exige_envio` | SL, CI |
| D-03 Investigar y declarar el siniestro; sin indemnización | 08, 10, 14, 24, 25 | `api:pqr/test_siniestro.py::test_cada_bulto_marcado_queda_con_su_valor` y `::test_sin_permiso_de_siniestro`; `api:envios/test_detalle_plazo.py::test_valor_declarado_para_quien_gestiona_pqr`; `e2e/pqr.spec.ts`, «un siniestro desde la PQR…» (solo local) | SL, CI |
| D-04 La respuesta cierra; reapertura con plazo nuevo; no se envía nada | 08, 25, 30 | `api:pqr/test_respuesta.py::test_responder_cierra` y `::test_reabrir_da_un_plazo_nuevo_desde_el_recurso`; `web:pantallas/DialogosPqr.test.tsx`, «dice que no se envía nada; de un aliado agrega qué registrar» | SL, CI, DEV |
| D-05 Una PQR nunca se borra | 02, 08, 13, 24 | `api:test_migracion_0031.py::test_un_movimiento_no_cambia_ni_se_borra` y `::test_lucg_api_no_borra_ni_reescribe_la_pqr`; `api:pqr/test_rutas.py::test_doce_operaciones_y_ninguna_delete` | SL, CI; 0031 en dev |
| D-06 Tablero nuevo y primera pantalla; el Tablero IMILE se conserva | 21, 29, 30 | `e2e/consola-sesion.spec.ts`, «/consola abre el tablero «Operación» (D-06 de 4.3)»; `web:rutas.test.ts`, «es la primera sección y en ese orden…» y ««Tablero IMILE» conserva su texto, permiso y conector» | SL, DEV |
| D-07 Todas las cuentas, con filtro y una tabla por cuenta | 12, 21 | `api:operacion/test_cifras_y_listas.py::test_cifras_de_cada_cuenta` y `::test_la_suma_por_cuenta_es_la_cifra_general`; `web:pantallas/Operacion.test.tsx`, «elegir una cuenta la pone en la URL y «Limpiar filtro» la quita» | SL, CI |
| D-08 Arriba lo que pide atención, con enlace; debajo el estado | 04, 09, 12, 21, 26 | `web:pantallas/Operacion.test.tsx`, «cinco tarjetas de atención y cinco de estado, en orden y con sus enlaces completos»; `api:operacion/test_cifras_y_listas.py::test_cada_cifra_es_el_total_de_su_lista`; `e2e/operacion.spec.ts`, «cada tarjeta del tablero tiene la cifra de la lista que abre» | SL, CI, DEV |
| D-09 Solo coordinador y superadministrador; bodega sigue en «Buscar envío» | 01, 13, 18, 29 | `api:test_permisos.py::test_permisos_de_tablero_indicadores_y_pqr`; `api:operacion/test_rutas.py::test_solo_coordinacion_ve_el_tablero_y_los_indicadores`; `web:rutas.test.ts`, «la sección va después de Envíos: el índice de la bodega sigue siendo «Buscar envío» (Pitfall 10)»; `web:Marco.test.tsx`, «bodega no ve «Inicio» ni pide el contador» | SL, CI, DEV |
| D-10 Cada fórmula con su fecha, y la pantalla la dice | 06, 07, 11, 15, 22 | `api:operacion/test_indicadores.py::test_el_dia_de_la_recepcion_lleva_recepcion_novedad_y_pendiente`, `::test_el_dia_del_limite_solo_lleva_el_cumplimiento` y `::test_el_dia_de_la_entrega_solo_lleva_los_entregados`; `web:pantallas/Indicadores.test.tsx`, «las diez fórmulas, el aviso de los últimos días y la nota están sin abrir nada» | SL, CI, DEV (`operacion.spec`, tercera prueba) |
| D-11 Las entregas de IMILE sin hoja van aparte | 07 | `api:operacion/test_indicadores.py::test_entrega_sin_hoja_suma_en_entregados_pero_no_en_recibidos` y `::test_sin_hoja_es_del_da_a_tiempo_y_tarde`; `api:operacion/test_tramos.py::test_fila_imile_sin_tramo_es_entrega_sin_hoja` | SL, CI |
| D-12 Bultos, atribuidos a quien los tuvo | 06, 07 | `api:operacion/test_indicadores.py::test_tres_bultos_con_dos_entregados_son_dos_de_tres`, `::test_transferido_cuenta_solo_para_quien_lo_recibe` y `::test_salir_otro_dia_es_otra_recepcion` | SL, CI |
| D-13 Sin ranking; numerador y divisor; origen; rango libre y Excel | 04, 07, 11, 15, 18, 22 | `api:operacion/test_indicadores.py::test_no_hay_total_promedio_ni_posicion`; `api:operacion/test_exportacion.py::test_cuatro_hojas_con_las_columnas_en_orden_y_sin_total`; `web:pantallas/Indicadores.test.tsx`, «respeta el orden de la API y los títulos no ordenan»; `e2e/operacion.spec.ts`, ««Indicadores» dice cómo se calcula y descarga el Excel del rango» | SL, CI, DEV. El rango es libre hasta 31 días (ADR-037 §11) |
| D-14 Semáforo en consola y app, con fecha límite y tiempo | 03, 09, 14, 17, 26, 27, 28 | `packages/ui/src/lib/plazo.test.ts` (casos de `plazo.casos.json`); `web:pantallas/Envio.test.tsx`, «bodega ve el semáforo y nada de PQR (T-4.3-55)»; `web:pantallas/Novedades.test.tsx`, ««Plazo de entrega» va después de «Causa», compacto…»; `web:pantallas/HojaRuta.test.tsx`, «vencido: el semáforo reemplaza el aviso «Envío vencido»…»; `app:hoja/Paradas.test.tsx`, «sin señal pasa de verde a amarillo y a «Vencido» cuando llega la hora» | SL, CI; M-4 (la ruta trae los dos instantes). Vista en dev, en navegador a 360 y 412 px; no en un teléfono real |
| D-15 Avisos solo en la consola: contador y «por vencer sin asignar» | 12, 20, 29 | `web:rutas.test.ts`, «solo «Pendientes» lleva el contador de plazos»; `api:operacion/test_pendientes.py::test_contador_es_el_total_por_atender`; `e2e/operacion.spec.ts`, «el contador del menú es el total de «Por atender»» | SL, CI, DEV; M-6 |
| D-16 El reporte diario basta: la novedad llega en él | 16 | `api:reportes/test_novedad_de_punta_a_punta.py::test_la_novedad_del_telefono_llega_al_excel_de_la_cuenta` (con y sin teléfono) | SL, CI |
| D-17 Festivos en PQR y envíos nuevos; nada se recalcula; IMILE no cambia | 03, 27 | `api:envios/test_festivos.py`; `api:recepcion/test_plazo.py::test_fecha_guardada_no_cambia_con_la_operacion_ni_con_un_contrato_nuevo`; `api:conectores/imile/test_servicio.py::test_plazo_de_imile_en_dias_calendario_aunque_venza_en_domingo` | SL, CI |

### Criterios de éxito (ROADMAP, fase 4.3)

| Criterio | Decisiones | Prueba | Evidencia |
|---|---|---|---|
| SC1 Registro con canal, quién y fecha; plazos; reclamo con envío | D-01, D-02 | `api:pqr/test_plazos.py::test_plazo_por_clase`; `api:pqr/test_registro.py::test_reclamo_sin_envio`; `web:pantallas/NuevaPqr.test.tsx`, «un reclamo pide qué pasó y el envío» | SL, CI, DEV |
| SC2 Notas, respuesta con adjunto, reapertura, siniestro por bulto; historial intacto | D-03 a D-05 | `api:pqr/test_rutas.py::test_el_ciclo_completo_por_http`; `api:pqr/test_respuesta.py::test_adjunto_de_la_respuesta`; `api:pqr/test_siniestro.py::test_cada_bulto_marcado_queda_con_su_valor`; `api:test_migracion_0031.py::test_un_movimiento_no_cambia_ni_se_borra` | SL, CI, DEV (sin el siniestro, que corre solo en local) |
| SC3 «Operación» primera, todas las cuentas; cifra igual a su lista; bodega sin cambios | D-06 a D-09, D-15 | `e2e/operacion.spec.ts`, primeras dos pruebas; `api:operacion/test_cifras_y_listas.py::test_cada_cifra_es_el_total_de_su_lista`; `e2e/consola-sesion.spec.ts` | SL, CI, DEV. «Entregados hoy» no abre lista (UI-SPEC) |
| SC4 Indicadores con numerador, divisor y fecha; sin total; Excel igual | D-10 a D-13 | `api:operacion/test_exportacion.py::test_cada_numero_es_el_de_la_salida`; `api:operacion/test_indicadores.py::test_no_hay_total_promedio_ni_posicion` y `::test_orden_sin_tildes_ni_mayusculas_y_los_sin_identificar_al_final` | SL, CI, DEV; M-1 |
| SC5 Semáforo en consola y en cada parada, que cambia sin señal | D-14 | `app:hoja/Paradas.test.tsx`, «sin señal pasa de verde a amarillo y a «Vencido»…» y «con el reloj atrasado manda la hora del servidor y el vencido no vuelve a verde» | SL, CI, DEV (en navegador a 360 y 412 px, la hoja y la parada muestran nivel, límite y tiempo restante). El cambio sin señal está probado en Vitest, no en un teléfono |
| SC6 Festivos no hábiles; fechas guardadas e IMILE sin cambio | D-17 | las de D-17 | SL, CI |
| SC7 La novedad del primer intento sale en el Excel del reporte diario | D-16 | la de D-16 | SL, CI |

### Límites (ADR-037)

- La entrega por un transportador tercero no cuenta en los indicadores; hoy ningún módulo la emite.
- Con IMILE sin hojas de ruta, sus envíos salen «sin asignar» al acercarse el límite y el contador puede ser alto (M-6).
- «Entregados hoy» se queda corto hasta que se carga el archivo de IMILE.
- No hay ampliaciones de plazo ni marca «reclamo en trámite».
- La retención de 3 años está documentada; no hay purga.
- Con el reloj del teléfono atrasado desde antes de descargar la ruta, no se sabe cuánto tiempo pasó.
- Por validar con abogado: sábado no hábil, festivo del 9 de julio, notas de suspensión de la Res. CRC 5050 y plazo del
  recurso en datos personales (`docs/dominio/riesgos-abiertos.md`).
- La excepción a la regla 1: `app.pqr` y `app.pqr_movimientos` admiten `cuenta_id` null, con RLS solo interna.
- R51 queda parcial (sin indemnización, desde 5.1) y R54 parcial (falta el teléfono de coordinación en prod).
