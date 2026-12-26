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
