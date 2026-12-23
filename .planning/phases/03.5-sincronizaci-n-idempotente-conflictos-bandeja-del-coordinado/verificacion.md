# Verificación — Fase 3.5 Sincronización idempotente, conflictos, bandeja del coordinador

**Fecha:** 2026-12-18 (UTC) · **Rama:** `fase/03.5-sincronizacion` · **Requisitos:** R43 (cierra: conflictos de
sincronización y bandeja del coordinador); compuerta H3 en teléfonos reales (planes 18–20) para R34, R40, R41, R42, R44 y
R45

Nada contra prod ni `main` desde el agente: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main` fuera de
`scripts/promover-prod.sh`, sin `cli_custodia sembrar` / `custodia-dev sembrar` en dev. El MCP de Supabase (solo
`select`) y `scripts/railway-dev.sh` apuntan solo a dev. En este archivo solo hay ids técnicos, conteos, estados y
enlaces: ningún correo, token, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`: variables de la pila local y usuarios de e2e desechables solo
locales en un archivo del scratchpad de la sesión. Planes 01–16 más las correcciones de la revisión (`03.5-REVIEW.md`:
`f00053fc`, `35a54b2e`, `b771a248`, `5282d4c8`, `927fc9a6`, `746944bf`) en la rama, HEAD `8ed20219`. Sin correcciones
nuevas durante la suite.

| Comando | Resultado |
|---|---|
| `just db-reset` | exit 0; cadena 0001..0028 sobre base limpia, la última `20261220000000_0028_conflictos_sync.sql` |
| `just sembrar-local`, `just sembrar-local-repartidor`, `-2` .. `-17` | exit 0 los dieciocho (administrador y repartidores '', 2..17) |
| `just test` (API) | **6275 passed**, 0 fallidas; cobertura global 99 % (14258 sentencias, 107 sin cubrir; umbral 70 %). Las 5 pruebas que fallaban en local por usuarios de e2e sobrantes (`tests/liquidacion/test_generacion.py::test_pendientes_sin_repartidores` y 4 de `tests/test_migracion_0011.py`) pasan tras el reinicio |
| cobertura `app/modules/conflictos` (umbral de CI 100 %, plan 09) | 435 / 0: **100 %**, sin desviación |
| cobertura `app/modules/sync` | 233 / 0: **100 %** |
| cobertura `app/modules/entregas` | 489 / 0: **100 %** |
| cobertura `app/modules/novedades` | 359 / 0: **100 %** |
| cobertura `app/modules/envios` | 2463 / 8: 99 % (umbral 90 %) |
| cobertura `app/modules/hojas_ruta` | 1337 / 10: 99 % (umbral 90 %) |
| cobertura `app/modules/conectores/imile` | 1456 / 4: 99 % |
| cobertura `app/modules/liquidacion` | 1531 / 13: 99 % |
| cobertura `app/modules/recepcion` | 1997 / 45: 98 % |
| cobertura `app/modules/etiquetas` | 273 / 2: 99 % |
| cobertura `app/modules/bodega` | 482 / 0: 100 % |
| cobertura `app/modules/inventario` | 580 / 1: 99 % |
| cobertura `app/modules/vehiculos` | 397 / 1: 99 % |
| cobertura `app/modules/dispositivos` | 258 / 0: 100 % |
| cobertura `app/core/auth.py`, `app/core/permisos.py` | 81 / 1: 99 % |
| `pnpm test` | exit 0; web 787 (53 archivos), driver 552 (36 archivos), ui 84 (8 archivos). Nota: dentro de la primera corrida de `just test`, con `just lint` corriendo a la vez en la misma máquina, 1 prueba de web (`Vehiculos.test.tsx`, «el alta reintenta con la misma Idempotency-Key…») se pasó del límite de 5 s por carga de CPU; `pnpm test` solo, sin carga concurrente, quedó 787/787 |
| `just lint` (ruff, ruff format, mypy, `pnpm lint && pnpm typecheck`) | exit 0 (ruff sin hallazgos, 459 archivos formateados, mypy sin errores en 197 archivos) |
| `python3 -I scripts/tests/dominio_check.py` | OK (21 estados, 55 transiciones, 32 eventos) |
| `python3 -I scripts/glosario.py --check` | OK |

### e2e locales

Pila local: API en :8010, worker, web en :5173 y driver en :5174 (build + preview), levantada con un script del
scratchpad que no lee ningún `.env`; detenida al terminar.

| Comando | Resultado |
|---|---|
| `playwright test --project=local e2e/bodega.spec.ts e2e/rutas.spec.ts e2e/cierre-ruta.spec.ts` | **17 passed** (cierre-ruta 8/8) |
| `playwright test --project=local-driver` | **17 passed, 1 skipped** (escenario 6 de `driver-sin-red`, solo WebKit, por diseño); `driver-conflicto-sin-red` **3/3** (entrega sin red con la hoja cerrada → un conflicto en la bandeja, fotos suben; el coordinador lo aplica: ENTREGADO, reenviar no duplica), `driver-entrega-sin-red` 3/3, `driver-novedad-sin-red` 3/3, `driver-sin-red` 6, `driver-hoja` 1, `driver-offline` 1 |
| `playwright test --project=local-driver-webkit` | **16 passed**, 0 saltadas; `driver-conflicto-sin-red` **3/3**, `driver-entrega-sin-red` 3/3, `driver-novedad-sin-red` 3/3, `driver-sin-red` 7 |

## Ciclo 1 en dev (2026-12-18)

| Paso | Evidencia |
|---|---|
| Revisión de código previa | `03.5-REVIEW.md`: 1 crítico y 6 advertencias; CR-01, WR-01..04 y WR-06 corregidos con prueba de regresión antes del ciclo; WR-05 diferido (requiere decisión) |
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/109, fusionado por `lucglogisticsbot` con `scripts/fusionar-dev.sh`; SHA de fusión `dc1e74e55530c83e863da9396dab83f7960cc8dd` (release de Sentry) |
| CI de la rama (incluye cobertura de conflictos al 100 %) | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50373045394 success |
| Run de deploy-dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/50378130619. Intento 1: cambios, migraciones / migrar, apps y desplegar-api success; `sentry` y `sembrar-e2e` fallaron en `actions/checkout` por GitHub (503 / sin conexión a github.com:443), e2e saltado. Intento 2 (`gh run rerun --failed`, run de dev): todos los jobs success, incluido `e2e / verificar` |
| sembrar-e2e | repartidores e2e 12..17 sembrados (pasos «Repartidor e2e 12 (conflicto sin red)» .. «17 (cierre de ruta)» ejecutados, no saltados) |
| e2e-dev | **151 passed, 4 skipped** (5.9 min). `driver-conflicto-sin-red` en `dev-driver`: 3/3 (1. sin red entrega y el coordinador cierra la hoja con el FALTANTE; 2. la ENTREGA va a la bandeja, «El coordinador lo revisa», las fotos suben; 3. el coordinador la aplica: ENTREGADO con prueba y fotos, reenviar no duplica). `cierre-ruta` en `dev`: 8/8 |

## Esquema en dev (MCP de Supabase, solo lectura)

| Comprobación | Resultado |
|---|---|
| `list_migrations` | incluye `20261220000000` `0028_conflictos_sync` (última) |
| `app.conflictos_sync` | existe, `relrowsecurity = true`, 0 filas antes de la compuerta |
| `app.evidencias_entrega.evento_id` | nullable (`YES`) |
| `app.evidencias_entrega.conflicto_id` y check `evidencias_entrega_origen` | presentes |

## Schemathesis

El paso de `e2e-dev.yml` no aporta evidencia: `uvx schemathesis` sin versión fijada instaló la 4.36.3, que rechaza
`--hypothesis-max-examples` («No such option»), y el paso termina en `|| true`; además `E2E_TOKEN_ADMIN` llega vacío. Es
un defecto anterior a la fase (el paso ya tenía `|| true` y token vacío en 3.4); queda anotado para corregir aparte
(fijar versión, `--max-examples`, autenticación y fallar ante 5xx).
Sustituto ejecutado a mano contra dev: `uvx schemathesis run https://api-dev.lucglogistics.com/openapi.json
--include-path-regex conflictos --checks not_a_server_error -n 30` → 4/142 operaciones, **439 casos, 439 pasados, 0
respuestas 5xx**; sin autenticación (todas 401/403), así que prueba la barrera de acceso y no la lógica autenticada, que
cubren las pruebas de la API (100 % de `conflictos`) y el e2e de dev.

## Sentry de dev

Release `dc1e74e` registrado por el job `sentry` (success en el intento 2). Como en fases anteriores, la organización de
Sentry no es consultable desde la sesión; sustituto: logs de Railway dev tras el despliegue, e2e-dev y schemathesis:
`api` 500 líneas (59×200, 1×202, 2×400, 408×401 —la corrida de schemathesis sin token—, 1×404, 28×405, 1×422) y `worker`
215 líneas: **0 trazas, 0 excepciones, 0 respuestas 5xx**.

## Comparar (A1, ADR-034 §8)

`just custodia-dev comparar` (solo lectura): **revisados 2048, iguales 2048, distintos 0**. La marca de entrega propia de
la CORRECCION de conflicto no cambia la re-derivación de lo existente.

## Compuerta H3

### Preparación (2026-12-18)

`bash scripts/compuerta-3-5.sh preparar "$HOME/lucg-compuerta-3-5"` → exit 0 (Playwright `compuerta-dev-3-5`: setup y
`preparar` pasados; los pasos siguientes se saltan hasta su turno). Salida fuera del repo con permisos 700: `corrida.json`
y `codigos.html`.

| Dato | Valor |
|---|---|
| Cuenta de simulacro (sin conector) | `30cdfd85-9537-4a6f-bb2f-5d732234f82a`, prefijo `SIM-H3-MXTHMKPT7861` |
| Teléfono A (Android) | hoja 32 `f0574b90-d079-4319-8153-2c8b1b728d82`: 4 envíos (E1..E4), 5 bultos; recaudo en E3 y E4 |
| Teléfono B (iPhone) | hoja 33 `60c529b9-269b-4523-a824-2d071a7a6517`: 4 envíos (E1..E4), 5 bultos; recaudo en E3 y E4 |

La corrida de esta preparación (cuenta `30cdfd85-…`, hojas 32 y 33) no siguió al tramo A: no había teléfonos. El
2026-12-22 el desarrollador decidió, en nombre de LUCG, correr la compuerta con **teléfonos emulados** (plan 23). Todo lo
que sigue es de la corrida nueva del 2026-12-23.

### Corrida con teléfonos emulados (2026-12-23, decisión del desarrollador del 2026-12-22)

El agente corrió la cadena completa contra dev con `bash scripts/compuerta-3-5.sh <paso> <salida>`. La salida es una carpeta
privada fuera del repo (permisos 700). Orden: preparar → tramo-a → salida → tramo-b → cerrar → tramo-c → verificar →
aplicar. **Los ocho pasos salieron con 0.** Los checkpoints humanos de los planes 18 y 19 (tramos A, B y C) se sustituyeron
por los teléfonos emulados del plan 23, por decisión del desarrollador. Lo que solo prueba un teléfono real queda en
`03.5-HUMAN-UAT.md` con status pending (11 puntos).

| Teléfono | Qué es | Navegador emulado |
|---|---|---|
| A (Android) | Pixel 7 de Playwright 1.65 (no es un teléfono real; D-13 sustituida) | Chromium, perfil persistente, cámara falsa y GPS emulado en Apartadó |
| B (iPhone) | iPhone 15 de Playwright 1.65 (no es un teléfono real; D-13 sustituida) | WebKit, perfil persistente, `navigator.standalone` emulado y GPS emulado |

Nota: en dev corrió el código del ciclo 1 (`dc1e74e`). WR-05 (plan 22) llega a dev en el ciclo 2 y no cambia nada de
este guion: ningún teléfono estaba revocado y todos los bultos eran del repartidor.

### Preparación (corrida emulada)

`preparar` → exit 0 a las 05:26:16Z (00:26 en Bogotá): cuenta de simulacro sin conector
`0518efb4-d5bc-42cf-9d53-9e8668aa075e`, prefijo `SIM-H3-MXZOW2QG17DA`, 8 envíos y 10 bultos.

| Hoja | Teléfono | Envíos | Bultos | Recaudo |
|---|---|---|---|---|
| N.º 34 `5c72ab3d-6337-4b08-b0a7-a8e58fc44963` | A | 4 (E1..E4, guías LUCG000002057..060) | 5 (E2 con 2) | E3 y E4 |
| N.º 35 `04728bf4-ff30-4a3c-bc01-46249756881b` | B | 4 (E1..E4, guías LUCG000002061..064) | 5 (E2 con 2) | E3 y E4 |

### Tramo A

`tramo-a` → exit 0. Cada teléfono emulado entró con red, registró el teléfono y descargó la ruta. Luego, sin red, recibió
sus 5 bultos y cerró la página. Al reabrirla sin red, las recepciones seguían «por subir». Con la red de vuelta, la
cabecera llegó a «Todo subido», y el reenvío dio las 5 como duplicadas.

| Paso | A (Chromium) | B (WebKit) |
|---|---|---|
| Hora | 05:26:34Z | 05:26:50Z |
| Recepciones sin red | 5 | 5 |
| Reapertura sin red («cierre forzado» emulado: cerrar la página y abrir otra sin red) | sí | sí |
| «Todo subido» | sí | sí |
| Reenvío | 5 duplicadas, 0 nuevas | 5 duplicadas, 0 nuevas |
| persist() (del navegador emulado, no de un teléfono real) | `false` | `false` |
| Safari sin instalar bloquea (`iphone_sin_instalar_bloquea`) | — | emulado: WebKit sin `navigator.standalone` solo muestra «Instala la app para trabajar» |
| «Cómo llegar», «Llamar», «WhatsApp» (`como_llegar_llamar_whatsapp`) | los tres enlaces existen en la parada E1 (`tel:`, `https://wa.me/`, «Cómo llegar»); no se abrieron | igual |

Diferencias con el plan 18: los códigos se escribieron y no se escanearon con la cámara. La lista guiada no se marca desde
un teléfono emulado, porque marcarla sería afirmar algo que hace una persona.

`salida` → exit 0 a las 05:26:59Z: **recepción 10/10** (un CUSTODIA_REPARTIDOR por bulto, 0 duplicados) y las dos hojas
EN_CURSO, con la salida registrada por la API.

### Tramo B y cierre

`tramo-b` → exit 0 en los dos teléfonos (A a las 05:27:21Z, B a las 05:27:42Z). Todo fue sin red: iniciar ruta, E1 entrega
completa con foto y firma, E2 entrega parcial de 1 de 2 bultos, y E3 con novedad AUSENTE con foto y «Acordé otra fecha».
El calendario tenía como fecha máxima el 2026-12-25 (`reprogramar_hasta`, D-15) y se eligió el 2026-12-24. Después vino la
segunda visita a E3 con entrega y cobro. Con la red de vuelta, «Todo subido». Otra vez sin red, E4 se entregó con cobro,
foto y firma, y quedó «1 por subir» sin sincronizar.

- Antes de la cámara se vio la guía «Fotografía el bulto y la puerta. Sin rostros ni documentos.» y, en la novedad, «Toma
  la fachada o la puerta, sin rostros ni documentos.». El campo de la foto lleva `capture` (pide la cámara). La foto es
  sintética.
- Firma: se trazó, «Borrar firma» dejó el lienzo sin tinta y la segunda firma dejó tinta, en los dos teléfonos.

`cerrar` → exit 0 a las 05:27:53Z: **las dos hojas CERRADA**. En cada hoja se retornó 1 bulto (el que quedaba de E2), se
confirmó el FALTANTE de E4, se legalizó 1 recaudo (el de E3) y se registró el regreso con km. El cierre no dejó ningún
aviso del teléfono.

| Envío | A (hoja 34) | B (hoja 35) |
|---|---|---|
| E1 | ENTREGADO | ENTREGADO |
| E2 | ENTREGADO_PARCIAL antes del retorno; después, un bulto ENTREGADO y el otro DISPONIBLE_ASIGNACION | igual |
| E3 | ENTREGADO, con INTENTO_FALLIDO y REPROGRAMADO previos y su RECAUDO_COBRADO (legalizado en el cierre) | igual |
| E4 | FALTANTE; la entrega espera en la cola del teléfono | igual |

### Tramo C

`tramo-c` → exit 0 (A a las 05:28:02Z, B a las 05:28:09Z). Con la red de vuelta, la ENTREGA de E4 fue rechazada con
**HOJA_CERRADA** y llegó a la bandeja: conflicto A `7d043ab4-c626-5c95-a0e1-b41b74ff7027` y B
`08f4115a-82b6-5077-af8a-257b07200a29`. «No se pudo subir» dijo «El coordinador lo revisa», las fotos de E4 subieron (0
pendientes) y «Entendido» quitó el aviso de la cola.

### Verificación

`verificar` → exit 0 a las 05:28:46Z. Lo comprobó por la API y con una lectura de solo lectura de la base de dev de la
cuenta de la corrida.

- **0 pérdidas:** cada paso del guion de los dos teléfonos tiene su evento, y `pendientes_reportados = 0` en los dos
  teléfonos.
- **0 duplicados:** hay un INTENTO_EXITOSO por bulto entregado (6 en la lectura de la base: E1, el bulto entregado de E2 y
  E3 de cada hoja), un INTENTO_FALLIDO por día y envío (2: E3 de cada hoja), un RECAUDO_COBRADO por envío y un conflicto
  por ítem (2).
- **Evidencias:** 9 por teléfono, todas con `subida_en`: 18 en total, 14 de entregas y novedades (8 fotos y 6 firmas) y 4
  del conflicto (2 fotos y 2 firmas). De cada una se probó la URL firmada: **18/18 respondieron 200 con `image/jpeg`**. La
  URL no se copia aquí.
- **Conflictos:** los dos E4 quedaron ABIERTO con motivo HOJA_CERRADA, el payload completo, el documento solo enmascarado en
  el detalle y 0 fotos pendientes.
- `custodia-dev comparar --cuenta 0518efb4-…`: **revisados 8, iguales 8, distintos 0**.

### Hora GPS

Datos de `verificar` (eventos INTENTO_EXITOSO e INTENTO_FALLIDO de cada teléfono, sin coordenadas):

| Teléfono | Eventos | Con gps | En el año actual y a ≤ 10 min de `hora_dispositivo` | Mayor desfase |
|---|---|---|---|---|
| A (Chromium) | 4 | 4 | 4 | 8 s |
| B (WebKit, «iPhone») | 4 | 4 | 4 | 1 s |

La posición es la geolocalización emulada de Playwright, así que no prueba un GPS real. En WebKit la app usa la hora del
teléfono cuando la del GPS no es creíble, de modo que el chequeo del iPhone pasa sin necesitar un GPS real. La hora GPS
de un iPhone real queda en `03.5-HUMAN-UAT.md` (punto 7).

### Marca de agua

Se abrieron las fotos de E1 que bajó `verificar` (están en la salida privada, no en el repo). La franja inferior lee:

- A: «LUCG000002057 · 23 dic 2026, 00:27»
- B: «LUCG000002061 · 23 dic 2026, 00:27»

Son la guía de E1 de cada hoja y la hora de Bogotá (05:27Z): **la app dibuja la marca de agua con la guía y la hora sobre
la foto que se sube** (R45). La foto de origen es sintética. Con la cámara real queda en `03.5-HUMAN-UAT.md` (punto 6).

### Aplicar desde la bandeja

`aplicar` → exit 0. En la consola de dev, como el coordinador del simulacro (Playwright): «Conflictos» → contador →
detalle con documento enmascarado y fotos → «Aplicar» con motivo, una vez por conflicto. Las comprobaciones son por la API.

| Conflicto | Estado final | Envío | Recaudo | Hoja |
|---|---|---|---|---|
| A `7d043ab4-c626-5c95-a0e1-b41b74ff7027` | APLICADO | E4 ENTREGADO con su prueba (fotos y documento enmascarado) | en poder del repartidor en la hoja CERRADA → LEGALIZADO | 34 sigue CERRADA |
| B `08f4115a-82b6-5077-af8a-257b07200a29` | APLICADO | E4 ENTREGADO con su prueba (fotos y documento enmascarado) | en poder del repartidor en la hoja CERRADA → LEGALIZADO | 35 sigue CERRADA |

`custodia-dev comparar --cuenta 0518efb4-…` después de aplicar: **revisados 8, iguales 8, distintos 0**. Esta vez no se
corrió el `comparar` general de dev: la sesión de cierre no corre nada contra dev. El último general es del ciclo 1 (2048
iguales, 0 distintos, arriba), y la CORRECCION de conflicto ya se re-deriva igual en ese corte. Queda para el ciclo 2.

### Pasos de la lista guiada (PASOS_3_5)

Con teléfonos emulados, la lista guiada no se marca (plan 23). Cada paso se cubre con la prueba equivalente de la spec
`e2e/compuerta-3-5-telefonos.spec.ts`. No hay capturas: la corrida no guarda capturas, trazas ni video.

| Paso | A (Chromium) | B (WebKit) | Qué lo prueba |
|---|---|---|---|
| `iphone_sin_instalar_bloquea` | — | ✅ emulado | tramo-a: «Instala la app para trabajar» sin `navigator.standalone` |
| `recepcion_sin_senal_cierre_forzado` | ✅ emulado | ✅ emulado | tramo-a: 5 recepciones sin red, reapertura sin red |
| `lista_3_2_completa` | ✅ emulado (persist `false`) | ✅ emulado (persist `false`) | tramo-a: los 8 pasos de 3.2 en el guion; persist() del navegador emulado |
| `como_llegar_llamar_whatsapp` | enlaces presentes; no se abrieron | enlaces presentes; no se abrieron | tramo-a, parada E1 |
| `iniciar_ruta` .. `entrega_con_recaudo` | ✅ | ✅ | tramo-b |
| `todo_subido` | ✅ (tramos A y B) | ✅ (tramos A y B) | cabecera «Todo subido» exacta |
| `conflicto_lo_revisa` | ✅ | ✅ | tramo-c |
| `camara_sin_galeria` | `capture` en el campo; foto sintética | igual | tramo-b |
| `guia_antes_de_la_camara` | ✅ (entrega y novedad) | ✅ (entrega y novedad) | tramo-b |
| `marca_de_agua_guia_hora` | ✅ en la foto descargada | ✅ en la foto descargada | verificar + lectura de la foto |
| `gps_rural_sin_bloqueo` | GPS emulado con buena precisión; la entrega no espera | igual | tramo-b; zona rural real pendiente |
| `firma_con_el_dedo` | trazo, borrar y repetir con ratón | trazo, borrar y repetir con eventos táctiles | tramo-b |

### Cobertura de los pendientes de teléfono

✅ = lo prueba la corrida emulada. «sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md» = solo un teléfono real lo
prueba; la corrida emulada cubre la parte de software.

| Punto | Paso de PASOS_3_5 | Teléfono | Resultado |
|---|---|---|---|
| 03.2-HUMAN-UAT 1 (Android sin señal) | `recepcion_sin_senal_cierre_forzado` + `como_llegar_llamar_whatsapp` + conteo de CUSTODIA_REPARTIDOR (10/10, 0 duplicados) | A | ✅ recepción sin red, reapertura, «Todo subido» y custodia sin duplicados. Cierre forzado desde las apps recientes y abrir Maps, el marcador y WhatsApp: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (puntos 4, 9 y 11) |
| 03.2-HUMAN-UAT 2 (iPhone: instalación obligatoria) | `iphone_sin_instalar_bloquea` + `todo_subido` del iPhone en los tramos A y B | B | ✅ en WebKit emulado (bloqueo sin instalar, «Todo subido» en A y B). Safari real: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 3) |
| 03.2-HUMAN-UAT 3 (lista guiada 3.2 con persist()) | `lista_3_2_completa` | A y B | sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (puntos 1 y 2): persist() salió `false` en los navegadores emulados y la lista no se marcó a mano |
| R41 (instalable, ruta, navegación, llamada y WhatsApp) | `como_llegar_llamar_whatsapp` | A y B | ✅ ruta descargada y enlaces `tel:`, `wa.me` y «Cómo llegar» presentes en los dos. Abrir las apps del teléfono: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 9) |
| 03.3-HUMAN-UAT 1 (cámara sin galería, Android) | `camara_sin_galeria` + `guia_antes_de_la_camara` + `marca_de_agua_guia_hora` | A | ✅ guía antes de la cámara, `capture` en el campo y marca de agua en la foto subida. Cámara real sin galería: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 6) |
| 03.3-HUMAN-UAT 2 (cámara sin galería en iPhone y hora de la posición) | los mismos pasos en B + fila «Hora GPS del iPhone» | B | ✅ en WebKit emulado (guía, `capture`, marca de agua; hora 4/4, desfase 1 s). Cámara y GPS reales del iPhone: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (puntos 6 y 7) |
| 03.3-HUMAN-UAT 3 (GPS rural que no bloquea) | `gps_rural_sin_bloqueo` | A y B | sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 7). Con GPS emulado la entrega no esperó; la captura de la consola con «Sin coordenadas» o «Precisión baja» exige un GPS rural real |
| 03.3-HUMAN-UAT 4 (firma con el dedo) | `firma_con_el_dedo` | A y B | ✅ el trazo deja tinta, «Borrar firma» limpia, la segunda firma queda y sube (6 firmas de entrega y 2 de conflicto con `subida_en`). Dedo en pantalla pequeña real: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 8) |
| 3.4 manual: cámara de la novedad | `guia_antes_de_la_camara` (novedad) + `camara_sin_galeria` | A y B | ✅ guía «Toma la fachada o la puerta, sin rostros ni documentos.» y foto subida. Cámara real: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 6) |
| 3.4 manual: GPS de la novedad en zona rural | `gps_rural_sin_bloqueo` | A y B | sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 7) |
| 3.4 manual: ruta completa sin señal con novedad, reprogramación y segunda visita | `novedad_con_foto` .. `todo_subido` | A y B | ✅ tramo-b + verificar: 0 pérdidas, 0 duplicados |
| R45 marca de agua (guía y hora) | `marca_de_agua_guia_hora` | A y B | ✅ la franja de las fotos de E1 descargadas lee la guía y la hora de Bogotá (sección «Marca de agua»). Con la cámara real: sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 6) |
| R45 guía en pantalla | `guia_antes_de_la_camara` | A y B | ✅ la guía se ve antes de la cámara en la entrega y en la novedad, en los dos teléfonos |
| Hora GPS del iPhone | conteo y mayor desfase de «Hora GPS» | B | sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 7). En WebKit emulado, 4/4 eventos con gps en el año actual y a ≤ 10 min, con un desfase máximo de 1 s. Con GPS emulado y la hora del teléfono como respaldo, esto no prueba el GPS de un iPhone real |
| D-13 modelos y versiones | primer paso de la lista guiada (userAgent) | A y B | sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md (punto 10): Pixel 7 e iPhone 15 de Playwright |
| R43 (sin pérdidas y conflicto aplicado desde la bandeja) | `todo_subido` + `conflicto_lo_revisa` | A y B | ✅ verificar y aplicar en verde; `comparar` por cuenta 8/8 iguales |

Compuerta H3: APROBADA (teléfonos emulados por decisión del desarrollador del 2026-12-22; lo de teléfono real queda en 03.5-HUMAN-UAT.md, pending)

## Trazabilidad de decisiones (plan 21)

Las pruebas salen de los SUMMARY de los planes. Las filas de pytest y vitest se volvieron a correr el 2026-12-23 sobre la
base local (ver `03.5-VALIDATION.md`).

| Decisión | Plan(es) | Prueba | Evidencia |
|---|---|---|---|
| D-01 | 03, 07 | `tests/conflictos/test_clasificacion.py` (guardia por ast: ningún código sin clasificar); `test_lote_conflicto.py -k tecnico` (técnico → sin conflicto, a Sentry) | VALIDATION D-01 ✅; ADR-034 §1 |
| D-02 | 02, 06, 07 | `test_registro.py`, `test_lote_conflicto.py`, `tests/sync/test_revocado.py -k conflicto`; migración `test_migracion_0028.py` | VALIDATION D-02 y Migración ✅; H3: 2 conflictos HOJA_CERRADA con payload completo |
| D-03 | 06, 07 | `test_lote_conflicto.py -k "reenvio or reutilizado"`, `test_registro.py -k previo`, `tests/sync/test_lote.py -k "conflicto or personales"` | VALIDATION D-03 ✅; H3: un conflicto por ítem |
| D-04 | 01, 08, 11, 12 | `tests/test_permisos.py`, `tests/test_permisos_rutas.py`; `pnpm --filter web test -- Conflictos HojaRuta Envio` | VALIDATION D-04 y D-04 UI ✅; H3 `aplicar`: «Conflictos» → contador → detalle |
| D-05 | 09, 11 | `tests/conflictos/test_resolucion.py` (409 al resolver dos veces, Idempotency-Key, motivo obligatorio) | VALIDATION D-05 ✅; H3: APLICADO una vez con motivo |
| D-06 | 05, 09 | `test_resolucion.py -k aplicar`; `tests/entregas tests/envios` (lectores ven la CORRECCION) | VALIDATION D-06 y D-06/P4 ✅; H3: E4 ENTREGADO desde FALTANTE en hoja CERRADA |
| D-07 | 02, 06, 08, 09 | `tests/conflictos/test_documento.py`, `test_resolucion.py -k documento` | VALIDATION D-07 ✅; H3: documento solo enmascarado en el detalle y en la prueba |
| D-08 | 09 | `test_resolucion.py -k recaudo`, `tests/conflictos/test_caso_guia.py` | VALIDATION D-08 ✅; H3: recaudo de E4 en poder en hoja CERRADA → LEGALIZADO, la hoja no se reabre |
| D-09 | 06, 13 | `tests/entregas/test_evidencias.py -k conflicto`; `pnpm --filter driver test -- evidencias sync NoSePudoSubir` | VALIDATION D-09 y D-09/D-10 ✅; H3: 4 evidencias del conflicto con `subida_en`, 0 fotos pendientes |
| D-10 | 13, 14 | `pnpm --filter driver test -- evidencias sync NoSePudoSubir`; e2e `driver-conflicto-sin-red` (Chromium y WebKit, local y dev) | VALIDATION D-09/D-10 y R43 e2e ✅; H3 tramo-c: «El coordinador lo revisa» y «Entendido» |
| D-11 | 16, 18, 19, 20, 23 | `scripts/compuerta-3-5.sh` (8 pasos) | «Compuerta H3: APROBADA», con teléfonos emulados por decisión del 2026-12-22; real pendiente en `03.5-HUMAN-UAT.md` |
| D-12 | 16, 18, 20 | `compuerta-3-5.sh preparar/verificar` | Cuenta de simulacro sin conector en dev; 0 pérdidas, 0 duplicados, 18/18 evidencias; comparar por cuenta 8/8 |
| D-13 | 18, 23 | — | Sustituida: Pixel 7 e iPhone 15 de Playwright; modelos reales en `03.5-HUMAN-UAT.md` punto 10 |
| D-14 | 16, 19, 23 | `e2e/compuerta-3-5-telefonos.spec.ts` (tramo-a/b/c) | Guion completo sin red + conflicto provocado y aplicado (secciones «Tramo A».. «Aplicar desde la bandeja») |
| D-15 | 04, 12, 14 | `tests/hojas_ruta tests/novedades`; `pnpm --filter driver test -- Novedad`; `pnpm --filter web test -- DialogosNovedades` | VALIDATION D-15 ✅; H3 tramo-b: fecha máxima 2026-12-25, elegida 2026-12-24 |

### Preguntas abiertas (RESEARCH) y su resolución

| Pregunta | Resolución | Dónde |
|---|---|---|
| 1. ¿La CORRECCION aplicada pone `entregado_por_lucg`? | Sí: con `payload.conflicto_id` lleva la marca de entrega propia (enmienda de ADR-032), con prueba de re-derivación | ADR-034 §8; `comparar` 2048/2048 en el ciclo 1 y 8/8 en H3 |
| 2. ¿Qué hace «Aplicar» con el recaudo? | Con el recaudo PENDIENTE y hoja, cobra lo reportado y avisa si difiere; si no, no cobra y avisa | ADR-034 §9; `test_resolucion.py -k recaudo` |
| 3. ¿`HOJA_SIN_SALIDA` y `TRANSICION_INVALIDA` a la bandeja? | Sí, NEGOCIO | ADR-034 §1; `test_clasificacion.py` |
| 4. ¿El cierre avisa de conflictos abiertos? | Solo el contador «N conflictos» en el detalle de la hoja; el resumen del cierre no cambia | ADR-034 §12; plan 12 |

### Supuestos A1..A6

| Supuesto | Lo observado |
|---|---|
| A1 (entrega aplicada con `entregado_por_lucg`) | Adoptado; la re-derivación no cambia (comparar 2048/2048 en el ciclo 1; 8/8 por cuenta en H3 tras aplicar) |
| A2 (cobra lo reportado aunque difiera) | Adoptado con aviso; en H3 el valor coincidía y el recaudo de E4 quedó LEGALIZADO |
| A3 (`BULTO_NO_ENCONTRADO` técnico) | Adoptado; guardia de clasificación en verde |
| A4 (un ítem con conflicto no se reprocesa) | Adoptado; `test_registro.py -k previo` en verde; queda el caso raro de `previo` sin evidencias en `deferred-items.md` |
| A5 (ningún cargo depende de FALTANTE) | Sin cambio en liquidación; el FALTANTE corregido por la CORRECCION no dejó cargo |
| A6 (grupo propio de repartidores e2e) | Repartidores 12..17 (plan 15); e2e-dev del ciclo 1 corrió `driver-conflicto-sin-red` 3/3 y `cierre-ruta` 8/8 |

### IN-05 y WR-09

- **IN-05** (de 3.4): corregido en el plan 13 (`confirmarBultos` antes de `revertirBultos` y retroceso legítimo
  REPROGRAMADO → EN_RUTA). Prueba: `pnpm --filter driver test -- sync`, VALIDATION IN-05 ✅.
- **WR-09** (de 3.4): grupo propio de repartidores e2e 12..17 para el conflicto y el cierre (plan 15, A6). En dev, el
  ciclo 1 sembró los seis («sembrar-e2e») y la compuerta falla en vez de saltar si se acaban.

### Notas de esta sesión de cierre

- `03.2-HUMAN-UAT` 1–3 y `03.3-HUMAN-UAT` 1–4 **no se marcan passed**: siguen pending, con referencia a
  `03.5-HUMAN-UAT.md`, porque la compuerta corrió con teléfonos emulados (desviación del plan 21, decisión del
  2026-12-22).
- R34, R40, R41, R42, R44 y R45 llevan la nota «probado con teléfonos emulados en la compuerta H3 de 3.5; teléfono real
  pendiente (03.5-HUMAN-UAT.md)».

## Ciclo 2 en dev (2026-12-23)

- PR del ciclo 2: #110 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/110), fusionado por lucglogisticsbot con
  `scripts/fusionar-dev.sh`; merge `2ecddb8888e5ade75c46317ed53cba54ccc52b00`. Lleva a dev WR-05 (plan 22), los teléfonos
  emulados (plan 23) y el bookkeeping de la fase.
- Despliegue a dev: run 51265052687, todos los jobs en success (cambios, migraciones / migrar, desplegar-api, apps,
  sentry, sembrar-e2e, e2e / verificar).
- PRs de la fase fusionados a dev: #109 (ciclo 1) y #110 (ciclo 2).

## Promoción a prod

- PR de promoción: #111 (https://github.com/gerentelucglogistics-ctrl/LUCG/pull/111), dev → main con
  `scripts/promover-prod.sh`; merge `8a76d35`.
- Despliegue a prod: run 51383691807, en espera de la aprobación de jaras97 (aplica la 0028). El run anterior de prod
  (50313334382, PR #107) lo aprobó jaras97 antes de promover y terminó en success.
- Después de aprobar prod: los repartidores actualizan la app (rechazos con conflicto y fotos que suben) y la bandeja
  «Conflictos» queda en la consola. El agente nunca aprueba, cancela ni relanza runs de prod.
