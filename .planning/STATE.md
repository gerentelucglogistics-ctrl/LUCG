---
gsd_state_version: "1.0"
milestone: v1.0
current_phase: "5.1"
current_phase_name: Tarifas con historial
current_plan: 25
status: executing
stopped_at: "Fase 5.1, ola 16: plan 25 con las tareas 1 y 2 hechas; falta promover (espera el run de prod 52258765671). Retomar: /gsd:execute-phase 5.1 --wave 16"
last_updated: "2027-01-01T10:30:00.000Z"
last_activity: 2027-01-01
last_activity_desc: "Fase 5.1: comprobada en dev y verificada (30 de 30); falta la promoción"
state_head: 6f35f04623d3b2f92903a9de89f6e7944f971b77
progress:
  total_phases: 40
  completed_phases: 28
  total_plans: 477
  completed_plans: 476
  percent: 70
milestone_name: milestone
---

# STATE.md — leer al inicio de cada sesión

## Dónde vamos

**Fase 5.1 (Tarifas con historial) cerrada en dev el 2027-01-01; falta promoverla** (ADR-040): 26 planes en 16 olas, con la migración
0034; ciclo 1 en el PR #139 y ciclo 2 en el #140. El plan 25 queda abierto hasta la promoción, que espera a que jaras97 resuelva el run de prod
52258765671 de la 4.4. Siguiente fase: 5.2.

- R60 completo para última milla. H5 sigue sin marcar: pide un mes de un cliente directo sin ayuda.
- `05.1-VERIFICATION.md`: 30 de 30, sin huecos, en `human_needed` por la decisión de cobro de abajo. `05.1-SECURITY.md`: 63 de 65
  amenazas cerradas; las otras dos se cierran al promover.
- Trazabilidad en `verificacion.md` de la fase y revisión en `05.1-REVIEW.md`; lo aplazado, en su `deferred-items.md`.

Pendientes de personas (no bloquean):

- **jaras97:** confirmar que la API de prod responde; la «Salud diaria» falló en prod del 28 al 31 de diciembre.
- **jaras97, con LUCG:** qué precio paga un envío cuya zona se corrige a otro municipio, y si se cobra uno con un bulto entregado y
  otro siniestrado. Antes de confirmar en prod un mes con una tarifa que tenga excepciones por municipio.
- **LUCG:** cargar las tarifas reales de cada cuenta y la general, y asignarlas en «Precios por resolver», **antes** de confirmar un
  mes: lo confirmado sin precio queda sin valor para siempre.
- **LUCG:** decir si la tarifa de IMILE cobra kilo adicional: su archivo trae peso 0 y todos saldrían «sin peso».
- **jaras97:** aprobar el run de prod de la 5.1 fuera de una importación o del cierre de rutas; la 0034 bloquea los envíos mientras corre.

**Fase 4.4 (Inventario inicial, capacitación y operación en paralelo) completada en dev y promovida el 2026-12-28**
(ADR-038 y ADR-039): 30 planes en 17 olas, con las migraciones 0032 (cruce) y 0033 (rol de copias); ciclos en los PR #134 y #135;
promoción en el #136 (merge `eb70e80`). Prod: run 52258765671, en espera de la aprobación de jaras97 (leído el
2026-12-28). Siguió la 5.1 (arriba).

- **H4 no está cumplido.** Pide diez días reales sin diferencias por explicar, y LUCG no tiene fecha de arranque (D-01, D-20).
- N03 y N07 parciales; N01 sigue pendiente, con el cruce medido en local.
- `04.4-VERIFICATION.md` sin huecos (29 de 29) y `04.4-SECURITY.md` con las 75 amenazas cerradas.
- Trazabilidad en `verificacion.md` de la fase y revisión en `04.4-REVIEW.md`; lo aplazado, en su `deferred-items.md`.

Pendientes de personas (no bloquean):

- **jaras97:** aprobar el run de prod 52258765671.
- **jaras97:** antes de marcar H4, revisar los días que quedaron antes del inicio (sección 11 de `arranque-mvp.md`).
- **LUCG:** cuenta de Backblaze B2 y las dos llaves `age` de prod, las dos del mismo tipo (`copias.md`).
- **LUCG:** fecha de arranque, teléfono de coordinación, hora de carga del archivo de entregas, y si los repartidores registran
  en las dos apps y en cuál primero.
- **LUCG:** confirmar las tres propuestas del runbook: soporte la primera semana, vuelta atrás y reporte diario de IMILE apagado
  hasta completar los diez días.
- **jaras97:** credenciales de las copias en prod, plan de pago de prod y el destinatario del aviso de Sentry.
- **jaras97:** aceptar o no los dos tiempos del cruce por encima de los 20 s (N01 en `REQUIREMENTS.md`).
- **Pilotos y coordinador:** las 11 pruebas con teléfonos reales (`03.5-HUMAN-UAT.md`), antes del piloto.
- **Abogado:** retención de las copias y transmisión de datos al servicio externo.

**Fase 4.3 (PQR mínimo, tablero Operación, indicadores y semáforo) completada en dev y promovida el 2026-12-26** (ADR-037):
33 planes en 16 olas, con la migración 0031; ciclos en los PR #130 y #131; promoción en el #132 (merge `b9d6ede3`). Prod: run
52015081757, success (2026-12-28, con la 0031).

- R53 completo. R51 parcial (sin indemnización hasta tener servicio propio habilitado, D-19 de 5.1) y R54 parcial (falta el teléfono de coordinación en prod).
- `04.3-VERIFICATION.md` sin huecos (24 de 24) y `04.3-SECURITY.md` con las 69 amenazas cerradas.
- Trazabilidad en `verificacion.md` de la fase y revisión en `04.3-REVIEW.md`; lo aplazado, en su `deferred-items.md`.

Pendientes de jaras97 (no bloquean):

- Poner el número de `TELEFONO_COORDINACION` en prod.
- Consultar con abogado el sábado como día no hábil, el festivo del 9 de julio y los demás puntos de
  `docs/dominio/riesgos-abiertos.md` de la fase.

**Fase 4.2 (Reporte diario a cuentas; exportación de facturables) completada en dev y promovida el 2026-12-26** (ADR-036): 23
planes en 13 olas, con la migración 0030; ciclos en los PR #126 y #127; promoción en el #128 (merge `2eca953`). Prod: run
51951136428, success (2026-12-26, con la 0030). El reporte real de las 7:00 del 2026-12-26 salió solo, una vez y con el
reconteo en COINCIDE.

- R52 queda parcial: solo correo, sin WhatsApp (D-18). R54 siguió en la 4.3 (arriba). Apagar una cuenta rige desde el día
  siguiente (D-19).
- El reporte está apagado en todas las cuentas reales: no sale ningún correo hasta que alguien lo encienda en el contrato (D-07).
- Los diez días de conciliación de la compuerta H4 se cuentan en la 4.4 (D-17).
- Trazabilidad en `verificacion.md` de la fase; `04.2-VERIFICATION.md` sin fallos de código.

Pendientes de jaras97 (no bloquean):

- Poner el número de `TELEFONO_COORDINACION` en la API y el worker de prod. Mientras falte, el reporte sale sin teléfono.
- Decidir el nombre visible del remitente del correo.
- Preguntar a LUCG a qué hora carga el archivo de entregas de IMILE antes de encender esa cuenta: si es después de las 7:00,
  las entregas salen un día tarde.
- Encender cada cuenta cuando LUCG lo decida.

**Fase nueva propuesta, la decide el desarrollador (no creada):** WhatsApp por enlace del reporte diario (`deferred-items.md`
de 4.2).

**Fase 4.1 (Devoluciones a aliado y a IMILE con acta) completada en dev y promovida el 2026-12-25** (ADR-035): 22 planes
en 17 olas, con la migración 0029; ciclos en los PR #122 y #123; promoción en el #124 (merge `a22271d`). Prod: run
51733038850, success (2026-12-25, con la 0029).

De la 4.1: trazabilidad en `verificacion.md` de la fase; `04.1-VERIFICATION.md` en `human_needed`.

- Pendientes de una persona (no bloquean, ninguno hecho): la regla del bulto que no aparece en bodega (ADR-035, límites),
  leer un acta firmada en papel (A5), un correo real de lote, revisar Sentry de dev y usar el lector en bodega.

- Por confirmar (`riesgos-abiertos.md`): multa hasta el recibo (D-16), motivo CRC (A2), devolución desde diferencia,
  recaudo pendiente y corrección de un lote cerrado.

- **Fase nueva propuesta, la decide el desarrollador (no creada):** bulto que no aparece en bodega: cerrar el lote sin él
  o declararlo perdido en bodega (`deferred-items.md` de 4.1).

**Fase 3.5.2 (Contrato de API en e2e-dev, INSERTADA) completada en dev el 2026-12-24**: 7 planes en 6 olas, sin
migraciones; ciclos en los PR #116, #117 y #118; promoción en el #119. Prod: run 51606956114, success (2026-12-25).
La 4.1 ya se ejecutó (arriba).

- El paso «Contrato de API (Schemathesis)» de e2e-dev prueba 127 operaciones (15 excluidas) con sesión y falla ante un 5xx:
  2743 casos y 0 respuestas 5xx en el ciclo 2.

- La sección IMILE exige `usa_conector: true` (D-17 de 3.5.1 retirada, con la API de 3.5.1 ya en prod: run 51471847231).
- Evidencia y trazabilidad en `verificacion.md` de la fase.

Notas para 4.1 (de 3.5.2):

- **El contrato puede poner en rojo un despliegue a dev.** Se repite con la semilla del log: `CONTRATO_SEMILLA` y
  `scripts/contrato-api.sh local` (`docs/runbooks/despliegue.md`). Un endpoint nuevo entra solo; excluirlo exige motivo.

- **Límite:** sin ids reales, casi todas las rutas con id se quedan en 404; un 500 detrás de un id real no lo ve este paso.
- **Fase nueva propuesta, la decide el desarrollador:** en `/sync/eventos`, un ítem con texto u hora inválidos hace fallar el
  lote entero y el teléfono reintenta sin fin; habría que rechazar solo ese ítem (`deferred-items.md` de 3.5.2).

- **También en `deferred-items.md`:** dos pruebas que solo pasan con la base local recién creada, y las horas extremas que
  pudieron guardarse antes del arreglo (en dev no hay ninguna; prod no se revisó).

**Fase 3.5.1 (Selector de cuenta para cualquier aliado activo; sección IMILE según el conector) completada en dev el
2026-12-23**: 9 planes en 5 olas, sin migraciones; ciclos en los PR #112 (`797c4c1`) y #113; promoción en el
#114. Prod: run 51471847231 en success.

- El encabezado lista las cuentas ALIADO activas. La sección IMILE solo sale con una cuenta que usa el conector; un enlace
  directo muestra «Esta cuenta no usa el conector IMILE».

- La API responde 409 `CUENTA_SIN_CONECTOR` en lecturas, carga, detalle de importación y equivalencias por id. El cierre
  global (verificar y cerrar) no lleva la guarda (D-13).

- De la revisión: Liquidación espera la cuenta, «Buscar envío» funciona sin cuentas activas, la carga descarta el archivo si
  la cuenta cambia y el cierre enlaza a la cuenta de cada bloqueo o pide reactivarla.

- Evidencia en `verificacion.md` de la fase.

Notas para 3.5.2 y 4.1 (de 3.5.1):

- **D-17:** 3.5.2 retira la tolerancia a `usa_conector` ausente, solo con la API de 3.5.1 ya en prod.
- **Siembra de dev:** crea la cuenta «ZZ E2E Aliada sin conector». La Cuenta B e2e ya no importa archivos IMILE.
- **Supuesto A1 comprobado en prod** (desarrollador, 2026-12-23): 0 DA sin confirmar en cuentas que no son ALIADO.
- **Ensayo local:** `compuerta-ensayo.sh` falla con la máquina muy cargada, porque Storage no arranca tras el reinicio.

**Fase 3.5 (Sincronización idempotente, conflictos, bandeja del coordinador) completada en dev el 2026-12-23**
(ADR-034). Son 23 planes en 14 olas, con el ejecutor en opus mientras duró la fase crítica:

- Migración 0028 (`app.conflictos_sync` y evidencias ligadas al conflicto), en dev por el ciclo 1 (PR #109, `dc1e74e`).
- Los rechazos de negocio de `POST /sync/eventos` quedan como conflicto por ítem, idempotente, con el documento protegido.
  Los técnicos van a Sentry.

- Bandeja «Conflictos» en la consola, con contador, «N conflictos» en la hoja y el envío, y Aplicar (solo ENTREGA, por
  CORRECCION, con recaudo en poder en la hoja CERRADA) o Descartar, con motivo.

- Las fotos del rechazado suben ligadas al conflicto y el teléfono dice «El coordinador lo revisa».
- `reprogramar_hasta` (D-15). IN-05 corregido. WR-05 (plan 22) corregido.
- **Compuerta H3 APROBADA con teléfonos emulados** (decisión del desarrollador del 2026-12-22: Pixel 7 en Chromium e iPhone
  15 en WebKit contra dev): 0 pérdidas, 0 duplicados, 18/18 evidencias, los 2 conflictos HOJA_CERRADA aplicados desde la
  bandeja y `comparar` por cuenta 8/8.

- Lo que solo prueba un teléfono real queda en `03.5-HUMAN-UAT.md` (11 puntos, pending). `03.2-HUMAN-UAT` 1–3 y
  `03.3-HUMAN-UAT` 1–4 siguen pending con referencia a ese archivo.

- R43 Complete. R34, R40, R41, R42, R44 y R45 llevan la nota «probado con teléfonos emulados en la compuerta H3 de 3.5;
  teléfono real pendiente».

- Evidencia en `.planning/phases/03.5-sincronizaci-n-idempotente-conflictos-bandeja-del-coordinado/verificacion.md`.

**3.5 ya está en prod** (PR #111, run 51383691807 en success el 2026-12-23). Queda de los pasos humanos:

- Cuando haya un Android y un iPhone reales, se recorre `03.5-HUMAN-UAT.md` con una corrida nueva de
  `scripts/compuerta-3-5.sh`. No bloquea.

Notas para 3.5.1, 3.5.2 y 4.1 (de 3.5):

- **Schemathesis de e2e-dev roto** desde antes de 3.5 (versión sin fijar, `|| true`, token vacío): es la fase 3.5.2.
- **`previo` sin evidencias** (`deferred-items.md` de 3.5): al reenviar en un lote nuevo un ítem cuyo conflicto quedó sin
  evidencias, `previo` responde `conflicto = true`. Es raro y se vigila.

- **Repartidores e2e:** el conflicto usa 12..14 y el cierre 15..17. La regla de WR-09 sigue: en dev falla en vez de saltar.
- **Datos locales sobrantes:** los usuarios de e2e que quedan en la base local rompen `tests/test_migracion_0011.py`.
  `just db-reset` lo arregla (comprobado el 2026-12-23).

**Prod (2026-12-23):** al día hasta la fase 3.5 (#111). El run 48188188487, que bloqueaba el grupo `deploy-prod`, ya está
resuelto.

Notas que 3.4 dejó para 3.5 (atendidas en 3.5):

- **Conflictos que 3.4 deja como rechazo:** lo que sube contra una hoja CERRADA (`HOJA_CERRADA`) o un bulto ya
  retornado (`YA_EN_BODEGA`, Pitfall 1: el intento hecho sin señal que sube después del retorno no cuenta para la
  política) va a la bandeja del coordinador.

- **IN-05 de `03.4-REVIEW.md`:** RUTA_INICIADA aceptada y la NOVEDAD siguiente rechazada; se corrige sola con la
  siguiente descarga, el revisor lo deja para 3.5. IN-01, IN-04, IN-06 e IN-08 quedan informativos.

- **e2e-dev del cierre:** los repartidores 9, 10 y 11 cierran una hoja por día de Bogotá cada uno; desde el cuarto
  despliegue del día a dev la compuerta del cierre queda en rojo con su motivo (WR-09). Si 3.5 despliega más veces al
  día, ampliar el grupo.

- **Inestable conocido de 3.2:** `driver-sin-red.spec.ts` prueba 2 en `local-driver` con 6 workers
  (`deferred-items.md` de 3.4); en el plan 03.4-20 pasó.

- **`ventana_vence` en la ruta descargada (decidido por el desarrollador el 2026-12-18, `03.4-HUMAN-UAT.md` punto 1):**
  el teléfono deja reprogramar hasta hoy + 7 sin conocer la ventana; fuera de ella la API rechaza el REPROGRAMADO con
  `FECHA_FUERA_DE_VENTANA` (la novedad sí queda). 3.5 lleva `ventana_vence` (o la fecha máxima permitida) a la ruta
  descargada y a la lista «Novedades» y limita los selectores de fecha.

- **Compuerta H3 con teléfonos reales:** cámara y GPS de la novedad y de la entrega, firma con el dedo y ruta completa
  sin señal (puntos 1–4 de `03.3-HUMAN-UAT.md` y «Verificaciones solo manuales» de 3.4).

Fase 3.4 (Novedades, política de intentos, cierre de ruta, FALTANTE) cerrada el 2026-12-18: 20/20 planes en 10 olas
(ejecutor en opus durante la fase crítica, de vuelta en sonnet); migraciones 0025 (`exige_foto` / `exige_nota` y las
causas RECEPTOR_NO_AUTORIZADO y RECAUDO_INCOMPLETO), 0026 (regreso del vehículo, CERRADA si y solo si hay regreso) y
0027 (`pendientes_reportados` del teléfono) llevadas a dev por el ciclo 1: novedad sin red del envío entero con causa,
evidencia según la causa y GPS que nunca bloquea; reintento el mismo día; política de intentos derivada (un intento por
día de Bogotá, ventana desde el primero, intento extra con motivo; INTENTOS_AGOTADOS bloquea asignar); cierre de ruta en
la consola (retorno por escaneo con reintentar automático, FALTANTE confirmado, legalización del recaudo y regreso con km
→ CERRADA); lista «Novedades» con las decisiones que da la API (ADR-033). Revisión: 2 críticos, 9 advertencias y 8
informativos; CR-01, CR-02 y WR-01..09 corregidos antes del ciclo 1. Suite local: API 6026 passed, global 99 %;
`novedades`, `entregas` y `sync` 100 %, `envios` y `hojas_ruta` 99 %; web 721, driver 523, ui 84; `custodia-dev
comparar` 1978/1978 iguales con el código de la fase. R34 y R44 Complete; R43 Pending (NOVEDAD y REPROGRAMADO en la
cola; resto en 3.5). Evidencia, ciclo 1, ciclo 2 y promoción en
`.planning/phases/03.4-novedades-pol-tica-de-intentos-cierre-de-ruta-faltante/verificacion.md`.
Pasos humanos de 3.4: jaras97 aprueba prod (el run de deploy-prod de la promoción aplica 0025, 0026 y 0027; antes decide
si confirma que prod no tiene hojas CERRADA sin `regreso_en`, porque la 0026 deja el check NOT VALID con un WARNING si
las hay); después de aprobar, los repartidores actualizan la app (cola con NOVEDAD y REPROGRAMADO) y el cierre de ruta
queda en la consola.

Fase 3.3 (Entrega: receptor, firma, fotos, coordenadas, recaudo básico y parcial) cerrada el 2026-12-17: 20/20 planes en
14 olas (ejecutor en opus durante la fase crítica, de vuelta en sonnet); migraciones 0023 (`app.hora_efectiva`) y 0024
(`app.evidencias_entrega` con RLS y trigger) en dev por el ciclo 1 (PR #101, `e79970e`): «Iniciar ruta» con la salida
registrada, entrega atómica por envío y por bulto (ENTREGADO_PARCIAL → ENTREGADO) con receptor del contrato, documento
digitado enmascarado, 1–3 fotos con marca de agua, firma, coordenadas que nunca bloquean y recaudo en efectivo igual al
monto; evidencias sin red que suben a Storage privado verificadas por sha256 después de su evento; recaudo en poder por
hoja en la consola; IMILE confirma la entrega propia sin conflicto (ADR-031, ADR-032). Revisión: 1 crítico, 7
advertencias y 6 informativos; CR-01 y WR-01..07 corregidos antes del ciclo 1. Suite local: API 5619 passed, global
99 %; `entregas` y `sync` 100 %, `envios` 99 %; web 628, ui 84, driver 437. Dev: e2e-dev 134 passed / 4 skipped
conocidos, compuerta `driver-entrega-sin-red` 3/3 en Chromium y WebKit, `custodia-dev comparar` 1978/1978 iguales.
gsd-verifier `human_needed` (5/5, 25/25 decisiones). R42 y R45 Complete. Evidencia en
`.planning/phases/03.3-entrega/verificacion.md`. Ciclo 2 (PR #102, `b5fa38c`) y promoción (PR #103, dev → main por
`promover-prod.sh`, `ccb514d`); run de prod 50145219700 esperando a jaras97.
Pasos humanos de 3.3: jaras97 aprueba prod (el run de deploy-prod de la promoción aplica la 0023 y la 0024); después de
aprobar, los repartidores actualizan la app (Dexie v4) y la primera entrega pide el permiso de ubicación; cámara sin
galería, GPS real en zona rural y firma con el dedo en teléfonos reales (puntos 1–4 de `03.3-HUMAN-UAT.md`) en la
compuerta H3 de 3.5 (no bloquean). Confirmados por el desarrollador el 2026-12-17 (ADR-031): retención de las
coordenadas de entrega de 3 años (COORDENADAS_ENTREGA), WR-03, WR-02 y WR-06.

Fase 3.2 (PWA base: instalación, sesión por dispositivo, ruta descargada y cola local) cerrada el 2026-12-16: 21/21
planes en 15 olas (ejecutor en opus durante la fase crítica, de vuelta en sonnet); migración 0022 en dev por el ciclo 1
(PR #93, `1c9c10a`): un teléfono activo por repartidor ligado al `session_id` (registro con autorización, revocación por
el coordinador desde la consola), ruta del día descargada con «Cómo llegar», «Llamar» y «WhatsApp», cola Dexie v3 con
recepción sin red que sube por `POST /sync/eventos` en lotes idempotentes, «No se pudo subir», instalación obligatoria
en iPhone, prototipo de 0.3 y `prueba_campo` retirados (ADR-030). Revisión: 11 hallazgos; CR-01 y WR-01..05
corregidos antes del ciclo 1, WR-06 e IN-01..04 diferidos. Suite local: API 5285 passed, global 99,16 %; `dispositivos`
y `sync` 100 %; web 613, ui 84, driver 243. Dev: e2e-dev 128 passed / 4 skipped conocidos, compuerta sin red en
Chromium y WebKit, `custodia-dev comparar` 1949/1949 iguales. gsd-verifier `human_needed` (5/5, 21/21 decisiones),
aprobado por el usuario. R41 Complete; R43 Pending hasta 3.5. Evidencia, ciclo 2 y promoción en
`.planning/phases/03.2-pwa-base/verificacion.md`. Ciclo 2 (PR #94, `5a6073f`) y promoción (PR #95, dev → main por
`promover-prod.sh`, merge `ebd5ed1`); el run de prod 49933244443 espera a jaras97 (el 48997554803 de la 3.1 lo canceló
GitHub al encolarlo).
Pasos humanos de 3.2: jaras97 aprueba prod, run 49933244443 (la 0022 la aplica deploy-prod); después de aprobar, el driver en prod pide
instalar en iPhone y registrar el teléfono: los repartidores deben actualizar la app y registrar su teléfono una vez;
las tres verificaciones manuales de `03.2-HUMAN-UAT.md` (Android real sin señal, iPhone real con instalación obligatoria,
lista guiada en dev; no bloquean, D-19); antes de publicar la autorización y el aviso: validación del abogado
(`docs/legal/impacto-por-fase.md`), incluida **una sola casilla «Autorizo el tratamiento de mis datos» o una por
finalidad** (`docs/legal` pide casillas separadas; el plan fijó una). Decisiones de la revisión registradas: WR-01 **sin
tolerancia de 10 min** en el corte de revocación (ampliaría la ventana para forjar horas); WR-05 **reintenta sin límite**
cualquier error de lote que no sea de teléfono ni de idempotencia (vigilar en Sentry que no haya lotes atascados).

Fase 3.1 (Hojas de ruta, vehículos, asignación por escaneo, recepción y transferencias) cerrada el 2026-12-12: 20/20
planes en 14 olas (ejecutor en opus durante la fase crítica, de vuelta en sonnet); migración 0021 en dev por el ciclo 1
(PR #88): vehículos con propietario, SOAT y RTM, conductores autorizados y por defecto; una hoja por repartidor y fecha
(ABIERTA → EN_CURSO → CERRADA) con aptitud legal (SOAT, RTM, licencia y categoría) al crearla, cambiar el vehículo y
dar la salida; hoja vigente del bulto en la proyección protegida; asignación por escaneo con avisos que no bloquean,
desasignar y mover; driver en línea con recepción bulto por bulto y transferencias; relación de vehículos en XLSX; sin
estados ni tipos de evento nuevos (ADR-029). Revisión: 31 hallazgos (2 críticos, 16 advertencias, 13 informativos);
críticos y advertencias corregidos antes del ciclo 1. Suite local: API 5083 passed, global 99,10 %; `vehiculos` y
`hojas_ruta` 99 %; web 591, ui 84, driver 104. Dev: e2e-dev 155 passed / 3 skipped conocidos, `custodia-dev comparar`
1922/1922 iguales, compuerta 3.1 exit 0 (corrida `E2E-RUT-MXK8C0BF7763`), «Rutas sin hoja (legado)» = 2 bultos (A5).
gsd-verifier `human_needed`: 6/6 criterios; zona en la tarjeta de escaneo aceptada tal cual; cámara real pendiente
(manual, no bloquea). R40 Complete; R34 Pending hasta el regreso del vehículo (3.4). Evidencia, ciclo 2 y promoción en
`.planning/phases/03.1-hojas-de-ruta-veh-culos-r34-asignaci-n-por-escaneo-confirmac/verificacion.md`. Ciclo 2 (PR #90,
`ae6eb40`) y promoción (PR #91, dev → main por `promover-prod.sh`, merge `8229452`); el run de prod 48997554803 espera
a jaras97 (el 48879720393 de la 2.5 lo canceló GitHub al encolarlo).
Pasos humanos de 3.1: jaras97 aprueba prod (la 0021 la aplica deploy-prod); antes de la primera hoja real, runbook
`docs/runbooks/primera-hoja-ruta.md` (categorías de licencia de los repartidores, municipios, vehículos con SOAT y RTM,
y CORS del driver en prod); prueba con cámara real en Android e iPhone (`03.1-HUMAN-UAT.md`); jerarquía de licencias B/C
con el abogado (A1, PR-13).

Nota para 3.1 (de 2.5, ADR-028): se asigna desde DISPONIBLE_ASIGNACION con zona (`envios.zona_id`, protegida en la
proyección; la cambia solo `registrar_evento`). DISPONIBLE_ASIGNACION sin zona (legado): **0 bultos y 0 envíos en dev**
(medido en el plan 16 tras la 0020, e2e-dev y la compuerta); si en prod aparece alguno anterior a la 0020, se corrige con
la CORRECCION de zona (D-06, coordinador) antes de asignarlo, y 3.1 tolera `zona_id` nulo en ellos mientras tanto.
Agregación A3/A4 por bulto (ADR-023): un envío puede tener bultos clasificados y otros no; la asignación lee el estado
del bulto. AMBIGUO (rótulo genérico repetido entre envíos vigentes de una cuenta) → la salida es la etiqueta LUCG
(`identificar_bulto` de 2.5 la reconoce; nunca para cuentas con conector); la plataforma nunca adivina. Los bultos
BLOQUEADO_BODEGA (incluidos los NO_UBICADO de un conteo) no se asignan hasta que el coordinador los libere con zona.

Fase 2.5 (Clasificación, inventario físico vs lógico, bloqueos) cerrada el 2026-12-11: 17/17 planes en 12 olas
(ejecutor en opus durante la fase crítica, de vuelta en sonnet); migración 0020 en dev por el ciclo 1 (PR #84):
NO_UBICADO en `motivos_bloqueo`, `envios.zona_id` protegida, conteo de inventario con RLS; clasificación por zona
confirmando la propuesta por municipio (IMILE por su guía, sin reetiquetar), retener y liberar con motivo y zona,
conteo por escaneo sin eventos congelado con huella y PDF; sin estados ni tipos de evento nuevos (ADR-028). Revisión:
18 hallazgos (0 críticos, 1 alto, 3 medios, 7 bajos, 7 informativos); HI-01, ME-01, ME-02, ME-03, LO-05 y LO-07
corregidos antes del ciclo 1 (LO-01..04, LO-06 e IN-01..07 diferidos). Suite local: API 4673 passed, global 99,0 %;
`envios` 99 %, `bodega` 100 %, `inventario` 99 %; web 451, ui 84, driver 64. Dev: e2e-dev 150 passed / 3 skipped
conocidos, `custodia-dev comparar` 1889/1889 iguales, compuerta D-19 exit 0 (corrida `FG4R950`). gsd-verifier
`human_needed`: 5/5 criterios, sin brechas; 2 puntos humanos en `02.5-HUMAN-UAT.md`. R32 Complete. Evidencia en
`.planning/phases/02.5-clasificaci-n-inventario-f-sico-vs-l-gico-bloqueos/verificacion.md`. Ciclo 2 (PR #85, `a67946e`;
e2e-dev 150 passed) y promoción (PR #86, dev → main por `promover-prod.sh`, merge `d7ead97`); el run de prod
48879720393 espera a jaras97.
Pasos humanos de 2.5: jaras97 aprueba prod (la 0020 la aplica deploy-prod); compuerta real del hito H2: primera
recepción real con diferencias en prod seguida de clasificar, retener/liberar y un conteo (runbook
`docs/runbooks/primera-recepcion.md` §10, sin bloquear la fase, D-19); lectura con lector HID y cámara reales en
«Clasificar» y «Conteo» (`02.5-HUMAN-UAT.md`); confirmar los cambios de regla de HI-01 (en el conteo la guía de un
envío de varios bultos pide el rótulo o la etiqueta) y ME-01 («Desbloquear» del envío no libera los NO_UBICADO).

Fase 2.4 (Captura rápida, etiqueta LUCG e impresión) cerrada el 2026-12-11: ciclo 2 (PR #81, con el código revisado;
compuerta D-10 repetida en dev en verde) y promoción (PR #82, dev → main por `promover-prod.sh`, merge `54c7fce`); el
run de prod 48763543710 espera a jaras97; 13/13 planes en 10 olas; migración 0019 en dev
por el ciclo 1 (PR #80); captura con un solo servicio desde «Nuevo envío» (relación de captura) y desde un sobrante de
la recepción (sigue sobrante en el acta, con su guía); etiqueta LUCG `guía-posición` derivada (Code128 + QR, PDF
100×50 mm, auditada, nunca IMILE); ADR-027; compuerta D-10 en dev con los PDF leídos por zxing. Revisión: 16 hallazgos
(0 críticos, 1 alto, 3 medios, 6 bajos, 6 informativos); HI-01, ME-01, ME-02 y ME-03 corregidos después del ciclo 1
(LO-01..06 e IN-01..06 diferidos). Suite local tras las correcciones: API 4304 passed, global 98,9 %; web 348, ui 84,
driver 64. gsd-verifier `human_needed`: 6/6 criterios y 80 verdades. R30 sigue Pending (partes 2.3 y 2.4 cumplidas;
API y portal en 5.2). Evidencia en `.planning/phases/02.4-captura-r-pida-etiqueta-lucg-e-impresi-n/verificacion.md`.
Pasos humanos de 2.4: jaras97 aprueba prod (la 0019 la aplica deploy-prod); los puntos de `02.4-HUMAN-UAT.md` (Safari y
Chrome reales para ME-01; impresión física); runbook `primera-recepcion.md` §9 en la primera recepción real; confirmar
la regla de HI-01 (la lectura de un sobrante con envío no se deshace).

Fase 2.3.1 (Identificación de bultos en la recepción, INSERTADA) cerrada el 2026-12-11: 7/7 planes en 6 olas; migración
0018 (códigos de bulto únicos por envío) en dev por el ciclo 1 (PR #76); identificación por relación con la sesión
primero, `CODIGO_EN_OTRA_FILA`, `LEER_CODIGO_BULTO` y `fecha_limite` con la hora del servidor; ADR-026; revisión con 5
advertencias corregidas antes del ciclo 1 (IN-04 e IN-05 diferidos); R31 sigue Complete, endurecido. Evidencia en
`.planning/phases/02.3.1-identificaci-n-de-bultos-en-la-recepci-n-c-digos-repetidos-p/verificacion.md`. gsd-verifier
passed 43/43. Ciclo 2 (PR #77) y promoción (PR #78, dev → main por `promover-prod.sh`) hechos. Único paso humano, antes
de la primera recepción real: jaras97 rechaza el run de prod 48188188487 (SHA antiguo) y aprueba el 48698481288 de la
2.3.1 (la 0018 la aplica deploy-prod). Pendiente del agente tras la aprobación: leer su log con `gh run view --log`.

Fase 2.3 (Relación de llegada, recepción por escaneo, acta, aceptación tácita, notificación) cerrada el 2026-12-10: 21/21
planes en 12 olas; R31 Complete (endurecido en 2.3.1), R30 «por archivo» cumplido (sigue Pending por 2.4 y 5.2);
migraciones 0015 (ciclo 1, PR #65), 0016 y 0017 (correcciones de la revisión); compuerta del hito H2 cumplida con un
simulacro físico en dev (acta con faltante, sobrante y dañado, correo `delivered`, aceptación tácita); REVIEW 18
hallazgos (HI-01..03 y ME-02/04/05/07 corregidos; ME-01/03/06 a 2.3.1; LO-* diferidos); SECURITY 89/89 cerradas.
Evidencia en `.planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md`. Ciclo 2 (completo, no de solo documentación) y `just promover-prod "Fase 2.3: Relación de llegada,
recepción y acta"`: orquestador; único paso humano: jaras97 aprueba prod y carga las variables `CORREO_*` del worker.

Fase 2.2 (Máquina de estados completa y custodia por bulto) cerrada en dev el
2026-12-09: 15/15 planes en 9 olas, API 3451 pruebas con cobertura de envíos e IMILE 99 %; ciclo 1 PR #61 (`7f5b589`) con
0014 (bodegas, principal APARTADO) en dev; D-20 en dev (comparar 1819/0 distintos, siembra idempotente, cadena por API =
detalle, Playwright `consola-custodia` passed), repetida en el ciclo 2 con las correcciones de la revisión; R12–R14
endurecidos, ningún R30–R33 cerrado. Evidencia, ciclo 2 y promoción en
`.planning/phases/02.2-m-quina-de-estados-completa-y-custodia-pruebas-de-toda-trans/verificacion.md`. Único paso humano:
jaras97 aprueba el run de `deploy-prod.yml` de la promoción (0014 la aplica el pipeline).

Fase 2.1 (Cuentas, contratos y reglas; usuarios y roles; RLS completa) cerrada en dev el
2026-12-08: 23/23 planes, API 2479 pruebas con cobertura global 99 % (envíos, conector IMILE y liquidación 99 %; auth y
permisos 98,8 %), web 203, ui 84, driver 64; ciclo 1 PR #56 (`8da2d87`) con 0011-0013 en dev, ciclo intermedio PR #57
(`343891b`); compuerta D-22 en la consola de dev (huella de `fecha_limite` igual, baja con 403 y `user_banned`); R01–R03
Complete. Evidencia en `.planning/phases/02.1-cuentas-contratos-y-reglas-usuarios-y-roles-rls-completa/verificacion.md`.
Ciclo 2, `just promover-prod "Fase 2.1: Cuentas, contratos, usuarios y RLS"` y gsd-verifier: sesión principal.

Historial: Hito: H1 · Fase 1.4 Equivalencias, cargos y liquidación por paquete: cerrada en dev el 2026-12-06 (12/12 planes, 1543 pruebas, cobertura global 99 %, envíos, conector IMILE y liquidación 99 %), a la espera de gsd-verifier. Carga real en dev: 22 repartidores y 22 equivalencias confirmadas (1599 entregas, 0 pendientes), cuadre del mes (2026-10 y 2026-11) contra SQL independiente con diferencia 0; `app.cargos` = 0 porque aún no hay tarifas reales (D-06). Fases 1.2 y 1.3 cerradas en dev, aún sin promover a prod. Fase 01.4.1 (CI rápido para PR de documentación, ADR-017): cerrada en dev el 2026-12-07 (3/3 planes; ciclos PR #45 código, #46 y #47 documentación en 47 y 49 s); gsd-verifier passed 4/4 (`01.4.1-VERIFICATION.md`). Siguiente: `just promover-prod "H1 / 1.4 y 1.4.1 Liquidación y CI rápido"` (lleva 1.2, 1.3, 1.4 y 01.4.1 en el mismo PR dev → main; único paso humano: aprobación de jaras97); luego `/clear` y `/gsd:discuss-phase 1.5`.

## Decisiones vigentes

- Stack fijado (ver CLAUDE.md). ADR-1..8 en docs/adr.
- Un solo repo: el del sitio público, convertido en monorepo; el sitio vive en `apps/site` (ADR-007).
- Ambientes: `dev` (rama `dev`, automático) y `prod` (rama `main`, PR fusionado a mano) (ADR-008).
- Fase 1.2: importación IMILE por endpoint 202 + worker (procrastinate) o CLI con el mismo servicio; original en Storage privado; Idempotency-Key = sha256(sha256 + cuenta); reporte por fila reanudable (ADR-014).
- Fase 1.1: modelo por eventos con proyección protegida por triggers (ADR-011), catálogos por migración idempotente (ADR-010), `registrar_evento` único escritor, API de lectura `/api/v1/envios`.
- ADR-013 (enmienda ADR-009): el bot lleva dev a main con `scripts/promover-prod.sh` al cerrar cada fase; el único paso humano es aprobar prod con jaras97.
- ADR-012: `app.tarifas_repartidor` sin cuenta_id (tabla interna, L-03), excepción acotada a la regla 1.
- ADR-009 (enmienda ADR-008): el bot `lucglogisticsbot` fusiona a dev solo con `scripts/fusionar-dev.sh`; prod con una sola aprobación de jaras97 en el entorno `prod`. Las credenciales de jaras97 siguen en la máquina (riesgo aceptado AR-09, R7).
- GSD: modo yolo, perfil balanced con Opus para decidir/analizar y Sonnet para ejecutar (`.planning/config.json`).
- Identidad visual única en `packages/ui/src/tokens.css`; el sitio público se ajusta a ella.
- IMILE: conciliación por archivos; repartidores siguen en la app de IMILE para esos paquetes.
- App del repartidor: PWA; Capacitor como contingencia si la prueba de 0.3 falla en iPhone. ADR-003 sigue en «Propuesta» porque la prueba de campo de 0.3 quedó parcial.
- `repartidor-dev` sin protección de Vercel (excepción de ADR-008, desactivada por el desarrollador en el panel).
- Se retiran en 3.5 el módulo `prueba_campo` de la API, las tablas `app.prueba_campo_*`, el bucket `prueba-campo` y el usuario `e2e-repartidor`.
- Plazo IMILE: 2 días calendario, corte 23:59 (default adoptado G-02, por confirmar con LUCG).
- Aprobaciones de LUCG (2026-12-02, D-05 enmendada): las da el desarrollador en su nombre; no crear pausas para firmas de gerencia.
- Legal (fase 0.4): LUCG opera como subcontratista de operadores postales habilitados; el servicio propio con guía LUCG queda bloqueado hasta obtener la habilitación postal (bloquea la salida a prod de H5). Marco en `docs/legal/`; impacto por fase en `docs/legal/impacto-por-fase.md`.

- Fase 1.3: seguimiento calculado al momento con `ahora` inyectado (D-01, D-18); hallazgos de calidad en tabla derivada recalculable con huella y marca de agua, periódico `revisar_calidad` cada 15 min (ADR-015); multa y flete en null hasta que gerencia confirme (D-09).

- Fase 1.4: ADR-016 (con Enmienda 1): cada cargo es un evento `CARGO_GENERADO` más una fila inmutable de `app.cargos`; reverso por `CORRECCION` hecho por una persona; `app.periodos_liquidacion` global (segunda excepción acotada a la regla 1, como ADR-012); cierre de periodo en orden y con huella, sin reapertura; orden global de candados y un solo pago por envío (última entrega). Equivalencias solo por confirmación humana, nunca por similitud (D-13).

- Fase 2.1: ADR-020 (enmienda ADR-019): roles, organización y estado salen de `app.usuarios` en cada petición; el JWT solo
  aporta `sub`; matriz de permisos en código (`app/core/permisos.py`, `docs/dominio/permisos.md`); `t_sincronizar_usuario`
  solo crea filas faltantes; usuarios desde la consola y `usuarios.yml` solo para el arranque (D-18).

- Fase 2.1: ADR-021: cambiar una regla = contrato nuevo; sin traslapes, sin huecos, inmutables una vez vigentes, nada
  retroactivo (un contrato nuevo empieza como pronto mañana); `fecha_limite` con el contrato de la fecha de llegada;
  `ReglasContrato` única validación; contratos en vigor se corrigen por versionado, nunca con `UPDATE` de reglas.

- Fase 2.1: ADR-022: `app.textos_legales` vacío hasta que un abogado publique; aceptaciones inmutables con hash del
  catálogo; `cuenta_id` nulo solo para usuarios internos.

- Fase 2.1: `tests/test_rls_completa.py` obliga a toda tabla de `app` (actual y futura) a tener RLS y políticas, con
  excepciones justificadas.

- Fase 2.2: ADR-023: estado y custodia por bulto; el envío se agrega por la tabla de `transiciones.md` (nunca se escribe
  aparte); cada tipo de evento USUARIO exige un permiso (`PERMISO_EVENTO`, `permisos.md`) revisado en `registrar_evento`
  con el actor de `app.usuario_sesion`; custodio verificado contra `app.bodegas` (0014, principal APARTADO) y repartidores
  activos; el actor es quien recibe (regla en `servicio._verificar_custodios`, la derivación tolera lo guardado, WR-02);
  responsable del FALTANTE en `_servidor`; CORRECCION sin `estado_destino` = auditoría; sin endpoints de escritura de
  eventos hasta 2.3–2.5; cadena de custodia derivada por `GET /envios/{id}/custodia`.

- Fase 2.3: ADR-024 y ADR-025: relación de llegada solo por archivo desde la consola (202 + worker, ADR-014), rechazada
  para cuentas con conector IMILE; recepción por escaneo en la consola, un `RECEPCION_ESCANEO` por bulto al instante e
  idempotente; sobrantes como renglón del acta sin crear envío; bultos no escaneados siguen por recibir (sin FALTANTE);
  acta principal y complementarias congeladas con huella (patrón ADR-018), con PDF en Storage privado; aceptación tácita
  a 24 h corridas desde la notificación enviada (periódico `aceptar_actas` con `ahora` inyectable), objeción registrada
  por el coordinador; correo transaccional por la API HTTP de Resend con httpx, desactivado por omisión y en memoria en
  pruebas; la primera recepción fija `fecha_limite` (D-14); R33 pasa a 5.4.

- Fase 2.3.1: ADR-026: códigos de bulto únicos por envío (0018), no por cuenta; la plantilla rechaza un código o una
  referencia repetidos en otra fila (`CODIGO_EN_OTRA_FILA`); la recepción identifica con la relación de la sesión
  primero (aunque el bulto ya esté recibido), luego el único por recibir en otras relaciones que reciben, y AMBIGUO con
  `relacion_id` si hay varios; la decisión de sobrante sigue la misma regla; leer la referencia o la guía LUCG de un
  envío con códigos propios responde `LEER_CODIGO_BULTO` sin registrar; `RECEPCION_ESCANEO` fija `fecha_limite` y el
  contrato con la hora del servidor (enmienda el punto 11 de ADR-024); IMILE_LLEGADA sigue con el Scan Time.

- Fase 2.4: ADR-027: captura rápida con un solo servicio y dos puertas («Nuevo envío» del coordinador y sobrante con
  envío en la sesión de recepción), con ENVIO_CREADO + RECEPCION_ESCANEO de la matriz (sin tipo de evento nuevo);
  relación de captura (origen CAPTURA, una no CERRADA por cuenta, `CAPTURA_CON_PENDIENTES`, la CERRADA no recibe:
  `RELACION_NO_ABIERTA`); el sobrante con envío sigue siendo sobrante en el acta, con su guía, y lo anunciado no cambia;
  bodega en `envios.crear`, `envios.capturar` y `etiquetas.imprimir`; validación única con la plantilla
  (`validar_datos`, referencia opcional, remitente de OCASIONAL, `CODIGO_RESERVADO`); etiqueta LUCG
  `{guía}-{posición:02d}` derivada, paso 0 de la identificación de ADR-026 y nivel `etiqueta` del resolvedor, nunca para
  cuentas con conector; impresión como auditoría (`app.impresiones_etiqueta`), PDF fpdf2 100×50 mm con Code128 y QR,
  plantilla CRC de SERVICIO_PROPIO diseñada e inactiva. HI-01 de la revisión (2026-12-11): la lectura de un bulto de
  sobrante con envío no se deshace (409 `LECTURA_NO_ANULABLE` antes del acta, `LECTURA_EN_ACTA` después); **por
  confirmar por el desarrollador**.

- Fase 2.5: ADR-028: zona por envío en la proyección (`envios.zona_id`, solo por `registrar_evento`; CLASIFICADO y
  DESBLOQUEADO la fijan, CORRECCION con `zona_id` y sin `estado_destino` la corrige, solo coordinador); payloads de
  bodega validados en `registrar_evento` (CLASIFICADO con zona activa y `confirma_diferencia` con el bulto en
  CON_DIFERENCIA_RECEPCION; BLOQUEADO con motivo del catálogo y observación con OTRO; DESBLOQUEADO con observación);
  invariante: todo DISPONIBLE_ASIGNACION tiene zona; retener por envío = un BLOQUEADO por bulto admitido (NO_UBICADO
  solo por bulto, desde un conteo cerrado); conteo de inventario como documento sin eventos (`conteos_inventario`,
  `conteo_lecturas`), lógico al cierre con MOVIDO y FUERA_DEL_FILTRO, congelado con huella y PDF; `NO_UBICADO` es un
  código de `motivos_bloqueo`, no un estado; permisos `inventario.contar` {S, C, B} e `inventario.cerrar` {S, C}. Sin
  estados ni tipos de evento nuevos. Revisión (2026-12-11): en el conteo la guía de un envío de varios bultos responde
  `LEER_CODIGO_BULTO` (HI-01) y «Desbloquear» del envío omite los NO_UBICADO (ME-01); **por confirmar por el
  desarrollador**.

- Fase 3.1: ADR-029: vehículos, conductores y hojas sin `cuenta_id` (internos, excepción acotada a la regla 1); hoja
  vigente del bulto (`bultos.hoja_ruta_id`) derivada y protegida en la proyección; payloads de ruta (hoja, vehículo,
  repartidor, `entrega_repartidor_id`) validados en `registrar_evento` por origen, con «hoja de hoy, no CERRADA» para
  recibir y transferir; aptitud pura (SOAT, RTM, conductor, licencia y categoría) en la fecha de la hoja al crear,
  cambiar el vehículo y dar la salida; una hoja por repartidor y fecha (hoy a hoy + 7), sin cambio de repartidor ni
  anulación; `envios.asignar` y `hojas_ruta.asignar` con bodega, `hojas_ruta.salida` {S, C, B}; avisos de asignación que
  no bloquean; driver en línea (recepción en una llamada, transferencia en dos pasos); sin estados ni tipos de evento
  nuevos. Pendiente para 3.4: decidir si DEVUELTO_BODEGA (RETORNO_BODEGA) limpia la hoja vigente.

- Fase 3.2: ADR-030: teléfono registrado ligado al `session_id` del JWT (A1 verificado), uno ACTIVO por repartidor
  (`app.dispositivos_repartidor`, 0022), el nuevo reemplaza y el coordinador revoca con motivo; `/hojas-ruta/mia*` exige
  el teléfono activo (`X-Dispositivo-Id`); `POST /sync/eventos` genérico por lotes (≤ 50, `Idempotency-Key` = lote por
  usuario, id de evento `uuid5`, SAVEPOINT por ítem, aceptado/duplicado/rechazado); hora del teléfono conservada y
  anotada en `_servidor` (lista cerrada `ANOTACIONES_SERVIDOR`; los filtros de conflicto leen `_servidor -> 'conflicto'`);
  revocado: se acepta lo anterior a la revocación y se rechaza la custodia de un bulto asignado después (WR-01, sin
  tolerancia); ruta descargada con datos mínimos solo al teléfono activo; autorización obligatoria al publicarse (409
  `AUTORIZACION_REQUERIDA`); sin estados ni tipos de evento nuevos.

- Fase 3.3: ADR-031: «Iniciar ruta» registra RUTA_INICIADA por bulto solo con la hoja EN_CURSO; entrega atómica por envío
  con INTENTO_EXITOSO por bulto (A2 deriva ENTREGADO_PARCIAL / ENTREGADO; INTENTO_PARCIAL de USUARIO sin bulto se
  rechaza); se valida contra la hoja vigente del bulto, no «la de hoy» (D-22); receptor del contrato, documento digitado
  solo en el payload y enmascarado en `GET /envios/{id}/entregas` (`entregas.ver` {S, C}), sin TI; 1–3 fotos y firma
  como `app.evidencias_entrega` (0024) que suben a Storage privado verificadas por sha256 después de su evento;
  coordenadas solo en el punto de la entrega, nunca bloquean (`SIN_COORDENADAS`, `PRECISION_BAJA` > 100 m), con
  retención de 3 años como COORDENADAS_ENTREGA (confirmada por el desarrollador el 2026-12-17); recaudo solo en
  efectivo e igual al monto, todo en la primera entrega parcial, en poder derivado por hoja (`recaudo.ver` {S, C});
  consumidores con `app.hora_efectiva` (0023, WR-06 de 3.2); sin cargos por entregas propias (D-25).
  Correcciones de la revisión confirmadas por el desarrollador (2026-12-17): **WR-03** aceptado (D-02: con la copia
  ABIERTA el botón avisa y no bloquea; el servidor exige la salida con `HOJA_SIN_SALIDA`); **WR-02** el contrato que
  juzga la entrega es el de su fecha (Bogotá, hora del teléfono si es creíble); **WR-06** la prueba de entrega solo sale
  por `/entregas`.

- Fase 3.3: ADR-032: un IMILE_ENTREGA sobre un bulto ya entregado por un INTENTO_EXITOSO de USUARIO confirma sin conflicto
  (marca `entregado_por_lucg`); cargos y cierre de mes la cuentan una vez; 0 INTENTO_EXITOSO en dev antes del ciclo 1 y
  `custodia-dev comparar` 1978/1978 iguales.

- Fase 3.4: ADR-033: novedad del envío entero (un INTENTO_FALLIDO por bulto, atómica) con evidencia según la causa
  (`exige_foto`, `exige_nota` en `app.causas_novedad`, 0025) y GPS que nunca bloquea; reintento el mismo día; política
  de intentos derivada en lectura (un intento por día de Bogotá con la hora efectiva, ventana inclusiva desde el primer
  intento, contrato del día del primer intento, intento extra con motivo); INTENTOS_AGOTADOS bloquea el ASIGNADO;
  RETORNO_BODEGA limpia la hoja vigente (`_LIMPIAN_HOJA`) con reintentar automático si quedan intentos (salvo DANO);
  FALTANTE confirmado por el coordinador con observación; legalización por envío (`recaudo.legalizar`) que no bloquea
  el cierre; regreso del vehículo que deja la hoja CERRADA (0026) y desasigna lo no recogido; `X-Cola-Restante` (0027);
  la prueba de la novedad solo con `entregas.ver`. Enmiendas de ADR-029 §2 (RETORNO_BODEGA limpia la hoja vigente; el
  regreso, marca espejo de la salida, escribe CERRADA) y ADR-030 §3 (ítems NOVEDAD y REPROGRAMADO). Enmienda de la revisión (2026-12-18): un bulto en poder del repartidor no se reasigna hasta
  su retorno (409 `EN_PODER_REPARTIDOR`, CR-02); la política se evalúa en el día de la hoja destino (CR-01); la
  `fecha_acordada` cabe en la ventana (422 `FECHA_FUERA_DE_VENTANA`, WR-03); el intento extra solo sobre un agotado
  (`NO_AGOTADO`, WR-02); las decisiones de la consola se fechan con el reloj del servidor (WR-04).

- Fase 01.4.1: ADR-017: CI por clasificación de cambios. Lista blanca (`.planning/**`, `docs/**` salvo `docs/dominio/**`, `*.md` de la raíz); solo PR hacia `dev` clasifica, con el clasificador de la base; compuertas explícitas `!cancelled() && needs.<padre>.result == 'success'` (actions/runner#491); el despliegue a dev clasifica desde el último run iniciado y despliega todo si no terminó en éxito.

## Bloqueos y pendientes externos

- GitHub: no se pudo crear la organización de LUCG (2026-11-27). El repo sigue en `gerentelucglogistics-ctrl/LUCG`; esa cuenta hace los ajustes de admin. Transferir cuando exista la organización (D-19 enmendada). Revisar el 2027-02-28 (AR-08).
- Token classic del bot vence el 2027-02-26: lo renueva el desarrollador (`gh auth login` en el GH_CONFIG_DIR del bot desde su terminal).
- IMILE: ¿exportaciones de salida a ruta, fallidos y devoluciones? ¿correo automático o API?
- Contrato IMILE: fórmula de multas y valor por perdido.
- Repartidores: resuelto en dev (2026-12-06): los 22 DA confirmados en 0.2 corresponden a 22 repartidores, cargados en la cuenta IMILE de dev. Pendiente de gerencia: tarifas reales por repartidor (sin ellas todo sale «sin tarifa»).
- Para 3.1 (de 2.3.1, actualizado en 2.4 y 2.5): escaneos que usen `resolver_referencia` o `identificar_bulto`
  (asignación a ruta) verán AMBIGUO con rótulos genéricos repetidos; la salida es la etiqueta LUCG de 2.4, que el
  resolvedor ya reconoce. Diferidos de la revisión de 2.3.1: IN-04 (único por recibir a nivel envío) e IN-05 (`LEER_CODIGO_BULTO` con
  el envío ya recibido entero); Pitfall 8 (orden de sintéticos con 10 o más bultos).

- Fase 2.4, pasos humanos: jaras97 rechaza el run de prod 48188188487 (SHA antiguo `3702905`, en `waiting`) y aprueba
  el 48763543710 de la 2.4 (punta de `main`; aplica 0018 y 0019; el 48698481288 de la 2.3.1 ya lo canceló GitHub al
  encolar este). Pendiente del agente tras la aprobación: leer el log del run aprobado. Observación abierta de la
  compuerta repetida: una de tres lecturas seguidas no se registró en una corrida (ver `verificacion.md` de 2.4);
  investigar con `/gsd:debug` antes de la primera recepción real con lector HID; `02.4-HUMAN-UAT.md` («Imprimir etiquetas» en Safari y Chrome reales por
  ME-01; impresión física y lectura con lector HID y cámara); runbook `docs/runbooks/primera-recepcion.md` §9 en la
  primera recepción real; confirmar la regla de HI-01 (lectura de sobrante con envío no anulable).

- Fase 2.5, pasos humanos: jaras97 rechaza el run de prod 48188188487 (SHA antiguo `3702905`, en `waiting`) y aprueba
  el 48879720393 de la 2.5 (punta de `main`; aplica 0018, 0019 y 0020; el 48763543710 de la 2.4 ya lo canceló GitHub al
  encolar este); compuerta
  real del hito H2 (runbook `primera-recepcion.md` §10); `02.5-HUMAN-UAT.md` (lector HID y cámara en «Clasificar» y
  «Conteo»); confirmar HI-01 y ME-01 de `02.5-REVIEW-FIX.md`. Pendiente del agente tras la aprobación: leer el log del
  run aprobado con `gh run view --log` (solo lectura).

- Fase 3.1, pasos humanos: jaras97 rechaza el run de prod 48188188487 (SHA antiguo `3702905`, en `waiting`) y aprueba
  el 48997554803 de la 3.1 (punta de `main`; aplica las migraciones pendientes hasta la 0021; el 48879720393 de la 2.5
  ya lo canceló GitHub al encolar este); antes de la primera hoja real en prod, `docs/runbooks/primera-hoja-ruta.md`
  (categorías de licencia, municipios, vehículos y CORS del driver en prod); prueba con cámara real en Android e iPhone
  (`03.1-HUMAN-UAT.md`, manual, no bloquea); jerarquía de licencias B/C con el abogado (A1, PR-13). Pendiente del
  agente tras la aprobación: leer el log del run aprobado con `gh run view --log` (solo lectura).

- Fase 3.2, pasos humanos: jaras97 rechaza el run de prod 48188188487 (SHA antiguo `3702905`, en `waiting`) y aprueba
  el 49933244443 de la 3.2 (punta de `main`; aplica las migraciones pendientes hasta la 0022; el 48997554803 de la 3.1
  ya lo canceló GitHub al encolar este);
  después, los repartidores actualizan la app y registran su teléfono una vez (en iPhone, instalar primero);
  `03.2-HUMAN-UAT.md` (3 pruebas manuales: Android real, iPhone real, lista guiada en dev; no bloquean); validación del
  abogado de la autorización y el aviso antes de publicarlos (casilla única o una por finalidad). Pendiente del agente
  tras la aprobación: leer el log del run aprobado con `gh run view --log` (solo lectura).

- Fase 3.3, pasos humanos: jaras97 aprueba prod (el run de deploy-prod del merge commit de la promoción de 3.3 aplica la
  0023 y la 0024; el número del run y la recomendación sobre runs anteriores los anota el plan 20, tarea 2, en
  `.planning/phases/03.3-entrega/verificacion.md`); después, los repartidores actualizan la app (Dexie v4) y la primera
  entrega pide el permiso de ubicación al iniciar la ruta; prueba de cámara sin galería, GPS real en zona rural y firma
  con el dedo en teléfonos reales (`03.3-HUMAN-UAT.md`, puntos 1–4) en la compuerta H3 de 3.5 (no bloquean). Pendiente
  del agente tras la aprobación: leer el log del run aprobado con `gh run view --log` (solo lectura).

- Backlog de 3.2: WR-06, IN-03, IN-04 y el `seq` de `borrarDatosLocales` resueltos en 3.3 (D-17, D-18); siguen IN-01 e
  IN-02 de `03.2-REVIEW.md`; en 3.5: retiro de `GET /hojas-ruta/mia`, de las tablas `app.prueba_campo_*`, del bucket y
  del usuario `e2e-repartidor`; PIN por inactividad solo si se pide.

- Backlog de 3.3: IN-01..IN-06 de `03.3-REVIEW.md` (informativos; IN-02 e IN-04 anotados para 3.4).

- Backlog de 3.1: IN-02 e IN-03 del front (`deferred-items.md`: vehículo por defecto y límite de fecha desde la API);
  IN-01 (clave de idempotencia por usuario), IN-03..IN-06 de `03.1-REVIEW-api.md` e IN-04 de `03.1-REVIEW-front.md`;
  «Rutas sin hoja (legado)» = 2 bultos en dev (se desasignan sin hoja desde la consola, WR-03); bitácora de vehículos,
  varias salidas por día y PESV (PR-15) solo si se piden.

- Backlog de 2.5: LO-01..LO-04, LO-06 e IN-01..IN-07 de `02.5-REVIEW.md` (IN-03 requiere migración; LO-02: la foto del
  bloqueo no se ve en pantalla); subzonas reales (catálogo, LUCG); ubicación física en bodega (fase nueva si se pide);
  retenidos e inventario para la cuenta en el portal (5.2); conteo desde la PWA (H3 si hace falta).

- Backlog de 2.4: LO-01..LO-06 e IN-01..IN-06 de `02.4-REVIEW.md` (IN-06 requiere migración); captura por la propia
  cuenta (API y portal) en 5.2; plantilla CRC de SERVICIO_PROPIO inactiva hasta la habilitación postal; sin ZPL.

- Legal: respuestas de gerencia (GL-01..GL-09) y contador (CT-01..CT-07) y validación de un abogado; ver docs/legal/riesgos.md.
- Railway: Config as Code (`apps/api/railway.*.json`) es obsoleto en proyectos nuevos; la configuración vive en cada servicio. Migrar a `.railway/railway.ts` como fase nueva (2026-11-27).
- Cuentas de terceros (plan 00.1-10) listas el 2026-11-27; nombres de tokens del llavero en `00.1-10-SUMMARY.md`.
- Confirmar con LUCG: IMILE primero; portal (H5) y finanzas (H6) después del MVP.
- `scripts/auditar-github.sh` falla en `main_ruleset` (exige Restrict updates, regla que el ruleset de `main` ya no tiene desde ADR-013): hallazgo previo, diferido a una fase de mantenimiento (visto en 01.4.1).
- Prueba de campo de la PWA dada por hecha por el desarrollador (2026-12-03) con evidencia parcial: solo escaneo sin red en un iPhone. ADR-003 sigue en «Propuesta» (detalle en `00.3-identidad/verificacion.md`).

- ~~Aprobar prod de 1.5~~: aprobado y desplegado (run 47947681506, success, `3428fcf`).
- Tras aprobar prod (D-16, jaras97): usuarios.yml en prod, cuenta-imile y luego usuarios (jaras97 superadministrador, uno o dos coordinadores); antes, SMTP propio y `/clave` en Redirect URLs de Auth de prod y secretos del entorno prod; ver verificacion.md de 1.5 («Después de aprobar prod»).
- VERCEL_BYPASS_WEB: rotar al cierre del proyecto (C-1 de 00.1-SECURITY.md más la exposición del plan 16 de 1.5).
- Prod de 2.1 (jaras97, pasos humanos; detalle en «Después de aprobar prod» del `verificacion.md` de 2.1): aprobar el
  run de `deploy-prod.yml` de la promoción de 2.1; fijar `URL_CLAVE=<web prod>/clave` en el servicio `api` de Railway prod
  (sin ella, invitar responde 503 `INVITACION_NO_CONFIGURADA`); SMTP propio y `<web prod>/clave` en Redirect URLs de Auth
  de prod si siguen pendientes de 1.5 (la entrega real del correo de invitación no se comprobó en dev: confirmarla antes
  de invitar personas reales); después, el superadministrador de prod crea los usuarios en la consola (D-18). Si el
  contrato IMILE de prod es anterior a la 0012, el primer contrato nuevo de IMILE pedirá plantilla y operador responsable
  reales (no es defecto).

- Pendiente del agente tras aprobar prod de 2.1: leer los avisos 0011/0012 (y 0013) del run de deploy-prod
  (`gh run list --workflow deploy-prod.yml`, `gh run view <id> --log`): migraciones 0011-0013 aplicadas y líneas
  `0011:`/`0012:`/`0013:` con sus conteos, comparadas con las de dev del plan 19 (en dev `supabase db push` no imprimió los
  WARNING; si tampoco salen en prod, anotarlo). Un conteo mayor que 0 se corrige con una migración de datos en 2.2 por
  versionado (ADR-021 decisión 9), nunca a mano en prod.

- Backlog de 2.1: `POST/PATCH /repartidores` sin `Idempotency-Key` (`deferred-items.md` de 2.1); `rls-externos` debe tomar
  cualquier envío IMILE para la prueba 404; IN-01 a IN-05 e IN-07 a IN-09 de `02.1-REVIEW.md`; supuestos A1, A3, A4, A5,
  A9 y preguntas 2-7 de RESEARCH por confirmar con LUCG (tabla en `verificacion.md`).

- Prod de 2.2 (jaras97): aprobar el run de `deploy-prod.yml` de la promoción de 2.2 (PR #63, `75feda5`, run
  48341083630); sin pasos humanos adicionales. Está en cola detrás del run de 2.1 (48188188487), que sigue esperando:
  aprobar ese primero, o rechazarlo y aprobar solo el de 2.2, que contiene 2.1. Pendiente del agente tras la aprobación: `gh run view <id> --log` y confirmar «Applying
  migration 20261210000000_0014_bodegas.sql».

- Confirmaciones de 2.2 por área (tabla «Supuestos adoptados» de `verificacion.md` de 2.2): coordinación (orden de flujo
  y regla A3 amplia, custodia del envío por representante, custodio REPARTIDOR por `usuarios.id`, CORRECCION sin
  `estado_destino`, INTENTO_PARCIAL para 3.3); gerencia (reparto de permisos fuera de D-07); bodega (responsable en
  `_servidor`, faltante que aparece); liquidación (terminales mixtos y facturación; **WR-06 ENTREGADO + SINIESTRADO →
  SINIESTRADO, por confirmar: liquidación**). Técnico: escritura de externos con la sesión de la cuenta en 5.2 (WR-03).

- Backlog de 2.2: WR-05 (contexto de sistema actúa como cualquier `actor_id`; documentado en `db.py`), IN-01 a IN-04 e
  IN-06 de `02.2-REVIEW.md`. Sentry de la org de LUCG: se consulta por la API con el token del agente `sentry-lucg` del
  llavero (el CLI local está en otra organización); respaldo de vista previa por rama cuando Vercel omite un commit.

- Prod de 2.3 (jaras97): aprobar el run de `deploy-prod.yml` de la promoción de 2.3 (0015, 0016 y 0017 las aplica el
  pipeline) y cargar en el worker de Railway prod `CORREO_PROVEEDOR`, `RESEND_API_KEY` (clave nueva de prod, Sending
  access), `CORREO_REMITENTE` y `CORREO_RESPONDER_A` (`docs/runbooks/despliegue.md`). Sin ellas las actas quedan EMITIDA
  sin plazo. Pendiente del agente tras la aprobación: leer el log del run aprobado y confirmar las tres migraciones.

- Fase 2.3.1 antes de la primera recepción real en prod (`docs/runbooks/primera-recepcion.md`).
- Confirmaciones de 2.3 por área (tabla «Supuestos adoptados» de su `verificacion.md`): A1 (24 h corridas) y A2
  («enviada» = aceptada por el proveedor), gerencia; A3 (buzón de respuesta), A5 (custodia ALIADO en cuentas directas) y
  A7 (CSV es-CO), coordinación; A6 (deshacer por coordinador), A8 (lector HID) y A11 (código sintético `ref#i`), bodega.

- Backlog de 2.3: webhooks de rebote de Resend (fase futura; hoy el plazo corre sobre la aceptación del proveedor, A2);
  LO-01..LO-08 de `02.3-REVIEW.md`; el mismo defecto de StrictMode en `apagar()` de `apps/driver/src/cola/escaner.ts`
  (corregido en la consola en `c761b66`, no en la PWA); los bultos sin código propio se reciben en orden de texto del
  código (`REF#1`, `REF#10`, `REF#2`); el catálogo de causas de daño está fijo en la consola (LO-07); dos errores
  preexistentes de mypy en archivos de prueba (fuera de `mypy app`; ver los SUMMARY 02.3-02 y 02.3-10).

- Rotar la contraseña de `lucg_api` de dev, expuesta en una transcripción de sesión: ya en la lista de rotación al
  cierre del proyecto (AR-07).

- Decisiones de 1.5 (2026-12-07): textos de eventos de `etiquetas.ts` aprobados; `imile_reconteo.py` se iguala a la API (última entrega por guía hasta el corte) en una fase rápida propia con prueba de guía con dos entregas. Pendiente del usuario: ¿borrar el superadministrador dedicado de dev de la compuerta del plan 15 (`compuerta-15@lucg-e2e.test`)?

## Última verificación en dev

2026-11-29, fase 0.1.1 (guardia normalizada): dev (`6a4820e`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/46292620089, PR #14 fusionado por el bot) verificado; evidencia en `.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md`. Prod sigue en `8e0b133` (2026-11-28).
2026-12-03, fase 0.3 (PR 1): dev (`6626d1d`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47161338029, PR #26 fusionado por el bot, e2e-dev 96 pruebas) verificado; evidencia en `.planning/phases/00.3-identidad/verificacion.md`.
2026-12-04, fase 1.1: dev (`b5a6022`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47299143773, PR #31 fusionado por el bot, e2e-dev 100 pruebas con las 4 de envios-api) verificado; catálogos y migraciones 0004/0005 consultados en la base de dev. Evidencia en `.planning/phases/01.1-modelo/verificacion.md`.
2026-12-04, fase 1.2 (ciclo 1): dev (`10cbe0b`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47422057689, PR #36 fusionado por el bot, e2e-dev con `importaciones-api`) verificado.
2026-12-05, fase 1.2 (mes real): llegada 219, día 13 y mes 1 586 filas cargados en la cuenta IMILE de dev, todos COMPLETADA con 0 errores y 0 conflictos (sin guías compartidas, Pitfall 4 sin medir). Evidencia en `.planning/phases/01.2-importador-de-llegada-y-de-entregas/verificacion.md`.
2026-12-06, fase 1.3 (ciclo 1): dev (`75666f7`, despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47603935890, PR #39 fusionado por el bot, e2e-dev 108 pruebas con las 5 de `seguimiento-api`) verificado; migración 0007 en dev; cuadre del mes y hallazgos en `.planning/phases/01.3-pendientes-vencimientos-multa-y-calidad/verificacion.md`.
2026-12-04, prod: PR #33 (0.1.1–1.1) fusionado por la cuenta LUCG y aprobado por jaras97; deploy-prod https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47385183636 en verde (migraciones, API y worker, humo, Sentry). Prod en `1f0cff0`.

## Próximo paso

2026-12-02: fase 0.2 cerrada en dev con el acta aprobada por el desarrollador (solo hash en `.planning/phases/00.2-dominio/verificacion.md`). Los 25 riesgos abiertos pasan, como defaults adoptados, a la especificación de 1.1.
2026-12-03: fase 0.3 planeada (19 planes, 8 oleadas; 17 y 18 con pasos humanos: prueba en teléfonos reales y aprobación del acta de pantallas). Siguiente: `/clear` y `/gsd:execute-phase 0.3`. Pendiente humano previo: fusionar dev → main de 0.2 (ADR-009). Backlog: respaldo de preview por rama en CI (Vercel omite commits que no tocan sus proyectos y e2e-preview falla; fase nueva), Schemathesis en e2e-dev, Railway a `.railway/railway.ts`; menores de /code-review de 0.1.1; automatizar el PR dev→main; guardia de conflicto en el insert del contrato IMILE del seed (preexistente).
2026-12-03: planes 01-16 de 0.3 ejecutados; PR 1 en dev. Siguiente: plan 17 (prueba de campo en teléfonos, humano) y plan 18 (aprobar acta de pantallas desde dev, humano); luego plan 19 (cierre final).
2026-12-03: fase 0.3 cerrada en dev. Acta de pantallas aprobada (SHA-256 en `verificacion.md`); prueba de campo parcial por decisión del desarrollador. Siguiente paso humano: fusionar dev → main con la cuenta LUCG y la aprobación de jaras97. La migración 0003 llega a prod con tablas y bucket vacíos, y el router de prueba no se monta en prod. Luego `/clear` y `/gsd:discuss-phase 0.4`.
2026-12-03: fase 0.4 cerrada en dev (8 planes, 5 oleadas). Acta legal aprobada (SHA-256 en `verificacion.md`); `legal_check.py` en CI. Siguiente paso humano: el desarrollador fusiona dev → main con la cuenta LUCG y jaras97 aprueba prod (ADR-009). Luego `/clear` y `/gsd:discuss-phase 1.1`, que lee `docs/legal/impacto-por-fase.md`. Backlog de la revisión: conectar `legal_check.py --cierre` a `cierre-fase.sh`, ampliar C8 (celulares y montos con formato), decidir si las preguntas GL/CT entran al PDF del acta.

2026-12-04: fase 1.1 cerrada en dev (10 planes, 7 olas; gsd-verifier passed). Siguiente paso humano: el desarrollador fusiona dev → main con la cuenta LUCG y jaras97 aprueba prod (ADR-009); 0004 y 0005 llegan a prod con catálogos y contrato real pendiente (1.4/1.5). Luego `/clear` y `/gsd:discuss-phase 1.2`, con las preguntas de dominio de este archivo (IMILE_LLEGADA sobre GUIA_CREADA o tras IMILE_ENTREGA). Backlog de 1.1: mover `HoraUTC` a `app/core` cuando lo use otro módulo; el nivel `referencia` del resolvedor no filtra por tipo; generalizar `fecha_limite` con el conector.

2026-12-04: prod al día con 1.1. Fase 1.1.1 (ADR-013): `promover-prod.sh`; pendiente humano único y de una vez: la cuenta LUCG cambia la regla de `main` a PR obligatorio con checks (ver ADR-013). Luego `/clear` y `/gsd:discuss-phase 1.2`.

2026-12-05: fase 1.2 cerrada en dev (10 planes, 7 olas; gsd-verifier passed con override del criterio 5). Siguiente: `just promover-prod "H1 / 1.2 Importador IMILE"` con los pasos humanos de `verificacion.md` (cargar `SUPABASE_SERVICE_KEY` en el worker de prod; jaras97 aprueba prod). Luego `/clear` y `/gsd:discuss-phase 1.3`. Backlog de 1.2: los omitidos de /simplify y /code-review en `01.2-09-SUMMARY.md`; medir Pitfall 4 con la primera carga diaria solapada; confirmar con LUCG los 12 envíos fuera de cobertura. `scripts/railway-dev.sh` da acceso de solo dev al entorno de Railway.

2026-12-05: contexto de la fase 1.3 capturado (D-01..D-18) en la rama `fase/01.3-pendientes-y-calidad`: vencimiento contra la hora actual con aviso de la última entrega importada; entregados tarde aparte; sin llegada = «sin plazo»; multa sobre vencidos y tarde (FIJO_POR_DIA con día iniciado; `flete_por_envio` null); hallazgos de calidad en una tabla derivada recalculable con umbrales en `contratos.reglas.controles_calidad`; API de lectura + .xlsx para coordinador. Siguiente: `/clear` y `/gsd:plan-phase 1.3`. Sigue pendiente `just promover-prod` de 1.2.

2026-12-06: fase 1.3 cerrada en dev (10 planes, 6 olas; ciclo 1 PR #39, ciclo 2 de documentos). Resumen del mes en dev cuadrado con SQL independiente (D-17) y hallazgos de calidad de los 14 días por el periódico; multa en null con «por confirmar: gerencia» (D-09). Siguiente: gsd-verifier (sesión principal) y, con passed, marcar 1.3 en la lista del hito; luego `just promover-prod "H1 / 1.3 Pendientes, vencimientos y calidad"` (1.2 aún no está en prod: va en el mismo PR dev → main; siguen sus pasos de prod del worker) con la aprobación de jaras97; luego `/clear` y `/gsd:discuss-phase 1.4`. Backlog de 1.3 (`verificacion.md` § Deuda): code-review 5 (`_HECHOS` sin filtros en SQL), 6 (`_AVISO` lee `app.importaciones`, ADR-006), 7 (`rango=6+` sin codificar; nombre `FalloImportacion`); solape del worker al desplegar (TaskNotFound, se repite al promover); `just gen-client` frágil con el puerto 8000 ocupado; límite residual de la marca de agua (ADR-015); preguntas A1–A3 para gerencia (fórmula PORCENTAJE_FLETE, redondeo, contrato vigente hoy); borde 23:59 del vencimiento estricto; Pitfall 4 de 1.2 aún sin medir.

2026-12-06: gsd-verifier de 1.3 passed (5/5 criterios, R24 y R25 cubiertos; `01.3-VERIFICATION.md`); 1.3 marcada en la lista del hito. Siguiente: `just promover-prod "H1 / 1.2 y 1.3 Importador, pendientes y calidad"` con la aprobación de jaras97 (lleva 1.2 y 1.3; pasos de prod del worker de 1.2); luego `/clear` y `/gsd:discuss-phase 1.4`.

2026-12-06: fase 1.4 cerrada en dev (12 planes, 11 olas; ciclo 1 PR #43, ciclo 2 de documentos), a la espera de gsd-verifier (sesión principal; con passed se marca 1.4 en la lista del hito). Siguiente: `just promover-prod "H1 / 1.4 Equivalencias, cargos y liquidación"` (lleva 1.2, 1.3 y 1.4 en el mismo PR dev → main; la migración 0008 llega a prod con tablas vacías; único paso humano: aprobación de jaras97); luego `/clear` y `/gsd:discuss-phase 1.5`.

2026-12-06: gsd-verifier de 1.4 passed (5/5 criterios; `01.4-VERIFICATION.md`); ciclo 2 de documentos PR #44 fusionado por el bot (11e9732). Fase 1.4.1 INSERTADA tras 1.4 a pedido del desarrollador: CI rápido para PR de documentación (el ciclo 2, solo docs, corrió api, web y e2e como un PR de código). Siguiente: `just promover-prod "H1 / 1.4 Equivalencias, cargos y liquidación"` (lleva 1.2, 1.3 y 1.4), luego `/clear` y `/gsd:plan-phase 1.4.1` (rama `fase/01.4.1-ci-rapido-docs`); después `/gsd:discuss-phase 1.5`.

Backlog de 1.4: (1) preguntas al contador A1 (tipos de documento) y A6 (CSV con BOM y coma, CT-02); (2) tarifas reales de repartidores, de gerencia; (3) sembrar `app.usuarios` para los usuarios e2e (o esperar a 2.1) para que el actor de los CLI funcione en dev sin fila manual; en prod los CLI no tendrán actor hasta que 2.1/1.5 cree usuarios; (4) omitidos de /simplify y /code-review: `dentro_del_repo` duplicado con `scripts/imile_comun.py` (se mantiene con prueba de paridad), relectura por lote de ADR-016, `auditar` en envios, índices nuevos y ajustes menores de worker/router (detalle en `01.4-11-SUMMARY.md`).

2026-12-07: fase 01.4.1 ejecutada (3 olas, 3 planes; /simplify y /code-review hechos, 1 hallazgo importante corregido). Ciclo 1 PR #45 (código) fusionado por el bot; despliegue https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47724497880 en verde con `desplegar-api`. Ciclos 2 y 3 (solo `.planning/`) demuestran el camino rápido; evidencia en `.planning/phases/01.4.1-ci-r-pido-para-pr-de-documentaci-n/verificacion.md`. gsd-verifier passed 4/4; 1.4.1 marcada en la lista del hito. Siguiente: `just promover-prod` (1.2, 1.3, 1.4 y 01.4.1) y `/clear` + `/gsd:discuss-phase 1.5`. Backlog de /simplify: workflow reutilizable para la cadena de deploy-dev; reusar la lista de `cambios` en "Detectar cambios en el sitio"; `fetch-depth` menor si el repo crece.

2026-12-06: contexto de 1.5 (Consola) capturado en `.planning/phases/01.5-consola/01.5-CONTEXT.md` (rama `fase/01.5-consola`). Nueve pantallas reales sobre las API de 1.2–1.4; los prototipos reemplazados se borran; «Cerrar mes» congela en una transacción la liquidación y el reporte IMILE (entregas; vencidos, tarde y multa con corte a fin de mes en Bogotá), bloqueado por DA pendientes o importación en curso; compuerta H1 en dev por la consola con reconteo independiente desde los Excel originales (conteos reales, montos sintéticos); usuarios de prod por workflow en el entorno `prod` aprobado por jaras97 (ADR nuevo); carga real en prod fuera de la compuerta, con runbook. Siguiente: `/clear` y `/gsd:plan-phase 1.5`.

2026-12-07: fase 1.5 cerrada en dev (16 planes, 11 olas): compuerta H1 con diferencias=0 en 2026-10 y 2026-11, ambos meses cerrados con reporte IMILE congelado, Lighthouse autenticado de /consola/imile, usuarios.yml probado en dev. Evidencia en `.planning/phases/01.5-consola/verificacion.md`. Hicieron falta los ciclos 2-4 (PR #51, #52, #54; correcciones 8f6bb79, 204c3fc, d640758, af344d6). Promoción: PR #53 (lleva también 1.4 y 01.4.1; 1.2 y 1.3 ya estaban en main por el PR #42) fusionado por el bot en `3428fcf`; `deploy-prod.yml` https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47947681506 esperando la aprobación de jaras97; después, los pasos de D-16 (comentario en el PR #53). `visual-sitio` del PR #53 necesitó una vista previa del sitio creada a mano por la API de Vercel (build ignorada): sube la prioridad del backlog «respaldo de preview por rama en CI». gsd-verifier: passed 5/5 (verificación humana resuelta). Siguiente: `/clear` y `/gsd:discuss-phase 2.1`.

2026-12-08: fase 2.1 cerrada en dev (23 planes, 15 olas): compuerta D-22 en la consola de dev, R01–R03 Complete, ADR-020,
ADR-021 y ADR-022. Evidencia en `.planning/phases/02.1-cuentas-contratos-y-reglas-usuarios-y-roles-rls-completa/verificacion.md`.
Siguiente: ciclo 2 (`just cierre-fase`) y `just promover-prod "Fase 2.1: Cuentas, contratos, usuarios y RLS"` (sesión
principal; único paso humano: aprobación de jaras97), luego `/clear` y `/gsd:discuss-phase 2.2`.

2026-12-09: fase 2.2 cerrada en dev (15 planes, 9 olas): estado y custodia por bulto, permisos por tipo de evento,
catálogo de bodegas (0014), cadena de custodia en API y consola, exhaustiva de toda transición; ADR-023. Ciclo 2 con las
correcciones de la revisión y D-20 repetida; `just promover-prod "Fase 2.2: Máquina de estados por bulto y custodia"`
deja el run de `deploy-prod.yml` esperando a jaras97. Siguiente: `/clear` y `/gsd:discuss-phase 2.3`.

2026-12-10: fase 2.3 cerrada (21 planes, 12 olas): relación por archivo, recepción por escaneo en la consola, acta
congelada con huella y PDF, correo por Resend y aceptación tácita; compuerta H2 cumplida con un simulacro físico en dev;
ADR-024 y ADR-025; R31 Complete. Evidencia en `.planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md`. Fase 2.3.1 INSERTADA por las decisiones de ME-01, ME-03 y ME-06.
Siguiente: ciclo 2 completo (`just cierre-fase`, lleva código y 0016/0017; aceptación tácita sobre un acta creada después
de 0016) y `just promover-prod "Fase 2.3: Relación de llegada, recepción y acta"` (orquestador; aprobación de jaras97);
luego `/clear` y `/gsd:discuss-phase 2.3.1`.

2026-12-11: fase 2.3.1 cerrada (7 planes, 6 olas): 0018 en dev (PR #76), identificación por relación, LEER_CODIGO_BULTO,
CODIGO_EN_OTRA_FILA y hora del servidor en la fecha límite; ADR-026; ciclo 2 (PR #77) y promoción (PR #78), run de prod
48698481288 esperando a jaras97. Siguiente: `/clear` y `/gsd:discuss-phase 2.4`.

2026-12-11: contexto de 2.4 capturado (D-01..D-10) en la rama `fase/02.4-captura-etiqueta`: captura rápida con un solo
servicio desde un sobrante de la recepción (sigue sobrante en el acta, con guía) y desde «Nuevo envío» (casilla «la caja
está aquí»); etiqueta LUCG `guía-posición` derivada que el escáner resuelve siempre (Code128 + QR, nunca IMILE); PDF
fpdf2 100×50 mm; compuerta: simulacro en dev con el PDF leído por zxing. Siguiente: `/clear` y `/gsd:plan-phase 2.4`.

2026-12-11: fase 2.4 cerrada en dev (13 planes, 10 olas): 0019 en dev (PR #80), compuerta D-10 cumplida, ADR-027,
revisión con HI-01 y ME-01..03 corregidos, gsd-verifier `human_needed` (6/6). Cobertura D-01..D-10 en su
`verificacion.md`. Ciclo 2 y `just promover-prod "Fase 2.4: Captura rápida, etiqueta LUCG e impresión"`: plan 13,
Tarea 2 (orquestador); único paso humano de prod: aprobación de jaras97. Siguiente: `/clear` y `/gsd:discuss-phase 2.5`.

2026-12-11: fase 2.5 cerrada en dev (17 planes, 12 olas): 0020 en dev (PR #84), compuerta D-19 cumplida, ADR-028,
revisión con HI-01, ME-01..03, LO-05 y LO-07 corregidos antes del ciclo 1, gsd-verifier `human_needed` (5/5), R32
Complete. Cobertura D-01..D-19 en su `verificacion.md`. Ciclo 2 (PR #85) y promoción (PR #86, merge `d7ead97`); único
paso humano de prod: jaras97 aprueba el run 48879720393 (y rechaza el 48188188487). Siguiente: `/clear` y
`/gsd:discuss-phase 3.1`.

2026-12-12: fase 3.1 cerrada en dev (20 planes, 14 olas): 0021 en dev (PR #88), compuerta 3.1 cumplida, ADR-029,
revisión con críticos y advertencias corregidos antes del ciclo 1, gsd-verifier `human_needed` (6/6), R40 Complete, R34
Pending hasta 3.4. Cobertura D-01..D-18 en su `verificacion.md`. Ciclo 2 (PR #90, `ae6eb40`) y promoción (PR #91, dev → main
por `promover-prod.sh`, merge `8229452`); único paso humano de prod: jaras97 aprueba el run 48997554803 (y rechaza el
48188188487). Siguiente: `/clear` y `/gsd:discuss-phase 3.2`.

2026-12-16: fase 3.2 cerrada en dev (21 planes, 15 olas): 0022 en dev (PR #93), compuerta sin red (D-19) en Chromium y
WebKit en local y dev, ADR-030, revisión con CR-01 y WR-01..05 corregidos antes del ciclo 1, gsd-verifier `human_needed`
(5/5) aprobado, R41 Complete, R43 Pending hasta 3.5. Cobertura D-01..D-21 en su `verificacion.md`. Ciclo 2 (PR #94,
`5a6073f`) y promoción (PR #95, dev → main por `promover-prod.sh`, merge `ebd5ed1`); único paso humano de prod: jaras97
aprueba el run 49933244443 (y rechaza el 48188188487). Siguiente: `/clear` y `/gsd:discuss-phase 3.3`.

2026-12-18: fase 3.4 cerrada en dev (20 planes, 10 olas): 0025, 0026 y 0027 en dev por el ciclo 1, compuertas de
novedad sin red (Chromium y WebKit) y de cierre de ruta, ADR-033, revisión con CR-01, CR-02 y WR-01..09 corregidos
antes del ciclo 1, R34 y R44 Complete, R43 Pending hasta 3.5. Cobertura D-01..D-20, ciclo 2 y promoción en su
`verificacion.md`; único paso humano de prod: jaras97 aprueba el run de deploy-prod de la promoción. Siguiente:
`/clear` y `/gsd:discuss-phase 3.5`.

2026-12-23: fase 3.5 completada en dev (23 planes, 14 olas): la 0028 en dev por el ciclo 1 (PR #109), ADR-034, conflictos
de sincronización y bandeja del coordinador, y la compuerta H3 aprobada con teléfonos emulados (decisión del 2026-12-22;
lo de teléfono real en `03.5-HUMAN-UAT.md`, pending). R43 Complete. La trazabilidad D-01..D-15 está en su
`verificacion.md`. Falta el plan 21 Task 2 (ciclo 2 y `just promover-prod`). Después, `/clear` y `/gsd:discuss-phase 3.5.1`,
luego 3.5.2 y luego 4.1.

## Project Reference

See: .planning/PROJECT.md (updated 2026-11-26)

**Core value:** Nadie en LUCG necesita el chat ni el sistema del aliado para saber dónde está un bulto, quién lo tiene y qué pasó.
**Current focus:** Phase 5.1 — Tarifas con historial

## Current Position

Phase: 5.1 (Tarifas con historial) — EXECUTING
Plan: 25 of 26 completos (01 a 24 y 26); sigue el 25, solo en la ola 16
**Current Phase:** 5.1
**Current Phase Name:** Tarifas con historial
**Current Plan:** 25
**Total Plans in Phase:** 26
**Status:** Executing Phase 5.1
**Last Activity:** 2026-12-31 — Fase 5.1, plan 24 completo
**Last Activity Description:** Fase 5.1: ciclo 1 en dev; 25 de 26 planes

Progress: [███████░░░] 70% (28 de 40 fases completas)

## Session Continuity

**Last session:** 2026-12-31T20:50:00.000Z
**Stopped at:** Fase 5.1, ola 15 completa: plan 24 cerrado, ciclo 1 en dev (PR #139). Sigue la ola 16: /gsd:execute-phase 5.1 --wave 16
**Resume File:** .planning/phases/05.1-tarifas-con-historial/05.1-25-PLAN.md

## Performance Metrics

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 01.5 P03 | 78min | 3 tasks | 13 files |
| Phase 01.5 P04 | 35min | 3 tasks | 24 files |
| Phase 01.5 P05 | 21m | 3 tasks | 21 files |
| Phase 01.5 P07 | 25min | 3 tasks | 12 files |
| Phase 01.5 P08 | 25min | 2 tasks | 12 files |
| Phase 01.5 P09 | 20 min | 2 tasks | 7 files |
| Phase 01.5 P10 | 35min | 3 tasks | 11 files |
| Phase 01.5 P12 | 75 min | 3 tasks | 22 files |
| Phase 01.5 P14 | ~2h 30m | 2 tasks | 5 files |
| Phase 01.5 P15 | ~2h | 3 tasks | 6 files |
| Phase 01.5 P16 | ~3h 20m | 3 tasks | 13 files |

## Decisions

- [Phase 01.5]: 1.5-03: la huella del reporte IMILE excluye aviso.congelado_en y aviso.ultima_importacion_entregas; el aviso se mide hasta el corte (ADR-018)
- [Phase 01.5]: 1.5-03: cerrar_mes es la única vía de cierre; la ruta HTTP de 1.4 y el reconteo (claves anidadas de ReporteCierreImileOut) se ajustan en el plan 05
- [Phase 01.5]: 1.5-04: rutas.ts es la fuente única de navegación y rutas de la consola; el estado sin conexión se evalúa antes que isPending (Pitfall 8) — Evita esqueletos eternos con consultas pausadas y duplicar listas de rutas
- [Phase 01.5]: 01.5-05: cerrar_mes valida actor y D-09 bajo el candado con la misma verificar() del GET; la ruta de 1.4 delega en cerrar_mes; imile_reconteo comparar exige la forma real de ReporteCierreImileOut
- [Phase 01.5]: Fase 1.5 plan 08: el trigger t_sincronizar_usuario (auth.users a app.usuarios) es el servicio único de dev y prod; en conflicto solo cambia roles (ADR-019)
- [Phase 01.5]: 01.5-10: guardia opción A (jaras97, 2026-12-07): el agente lanza usuarios.yml solo con entorno=dev explícito, nunca prod
- [Phase 01.5]: 01.5-10: usuarios.yml es la única excepción a un solo job con environment: prod (ADR-019); prod solo desde main
- [Phase 01.5]: 01.5-14: login.spec (solo local) lee el contexto en /consola/diagnostico; compuerta.test.sh hermetica frente a E2E_* heredadas; .planning/state.json en .gitignore
- [Phase 01.5]: 01.5-15: la compuerta valida el CSV privado solo para los DA pendientes (opción 2)
- [Phase 01.5]: 01.5-15: huella de liquidación igual en 2026-10 y 2026-11 (sha256 de []) porque dev no tiene tarifas ni cargos; esperado
- [Phase 01.5]: 01.5-16: Lighthouse autenticado por CDP (Chromium persistente, sesión en localStorage, bypass solo como cookie) con lighthouse@13.7.0 por pnpm dlx; A6 confirmado
- [Phase 01.5]: 01.5-16: promover-prod.sh fusiona el PR dev → main por sí mismo (ADR-013); la evidencia es el PR fusionado por el bot y deploy-prod en waiting, no un PR abierto
- [Phase 03.5]: 03.5-01: ADR-034 rige la fase; el conflicto se escribe en su propio savepoint tras el rollback del ítem; conflictos.ver/resolver solo superadministrador y coordinador
- [Phase 03.5]: 03.5-02: migración 0028 app.conflictos_sync solo interna (D-04); la API exige motivo_resolucion y limpia el documento del receptor al resolver
- [Phase 03.5]: 03.5-03: código desconocido o NO_ALCANZABLE se trata como NEGOCIO y se avisa a Sentry; REGLAS_CONTRATO_INVALIDAS es NEGOCIO + Sentry
- [Phase 03.5]: 03.5-04: reprogramar_hasta lo calcula la API con la misma regla que valida el REPROGRAMADO (D-15); null = decide el coordinador
- [Phase 03.5]: 03.5-05: entrega aplicada desde la bandeja = CORRECCION con conflicto_id no nulo y estado_destino ENTREGADO (Python y SQL); conflicto_id es clave interna
- [Phase 03.5]: 03.5-06: el conflicto solo guarda bultos del envío resuelto; las evidencias se declaran en su propio savepoint
- [Phase 03.5]: 03.5-07: la búsqueda del conflicto previo va antes de cualquier otra validación; un fallo al registrar el conflicto deshace solo su savepoint, avisa a Sentry y responde conflicto=false
- [Phase 03.5]: 03.5-08: OTRA_HOJA cubre ASIGNADO, EN_PODER_REPARTIDOR y EN_RUTA en otra hoja; lista de conflictos tope 500; el detalle solo muestra el documento enmascarado
- [Phase 03.5]: 03.5-09: Aplicar = una CORRECCION por bulto vía registrar_evento (+RECAUDO_COBRADO si sigue PENDIENTE, sin reabrir la hoja); Descartar no escribe eventos; payload inválido → 409 NO_APLICABLE; esquemas ResolucionConflictoIn/Out
- [Phase 03.5]: 03.5-10: hooks de la bandeja en la consola (useConflictos, useConflicto, useResumenConflictos, useResolverConflicto); los botones salen solo de acciones_permitidas de la API
- [Phase 03.5]: 03.5-11: los botones de la bandeja exigen acciones_permitidas de la API y el permiso conflictos.resolver; el contador del menú solo se pide con conflictos.ver
- [Phase 03.5]: 03.5-12: «N conflictos» en hoja y envío enlaza a rutas/conflictos?hoja|envio (conserva ?cuenta=); Reprogramar usa reprogramar_hasta y sin fecha posible deshabilita
- [Phase 03.5]: 03.5-13: las fotos de un rechazo con conflicto suben y nunca se borran localmente (bloquean el cierre de sesión); IN-05 corregido: solo REPROGRAMADO→EN_RUTA retrocede
- [Phase 03.5]: 03.5-14: el repartidor ve «El coordinador lo revisa» en un rechazo con conflicto; «Entendido» solo marca visto; la fecha acordada usa reprogramar_hasta y sin ella se guarda reprogramar: true sin fecha
- [Phase 03.5]: 03.5-15: e2e del conflicto sin red en Chromium y WebKit; grupo de conflicto _12/_13/_14 (orden inverso en WebKit), cierre de ruta amplía a _15/_16/_17; secretos E2E 12-17 solo en el entorno dev de GitHub
- [Phase 03.5]: 03.5-16: compuerta-3-5.sh (preparar|salida|cerrar|verificar|aplicar) solo contra dev; la hora GPS y la de subida se leen de dev en solo lectura por railway-dev.sh porque la API oculta la prueba de entrega en /envios
- [Phase 03.5]: 03.5-17: fase en dev (PR #109) con la 0028; e2e-dev 151 passed con driver-conflicto-sin-red 3/3; comparar 2048/0 distintos; el paso schemathesis de e2e-dev.yml está roto desde antes de la fase (pendiente aparte)
- [Phase 03.5]: 03.5-22 (WR-05, opción 1+2): avisos SIN_RELACION (sin ASIGNADO, CUSTODIA_REPARTIDOR ni TRANSFERENCIA del repartidor) y TELEFONO_REVOCADO en la bandeja sin bloquear Aplicar; TELEFONO_DESACTIVADO no declara evidencias (conflicto=false si traía fotos)
- [Phase 03.5]: 03.5-20: compuerta H3 APROBADA con teléfonos emulados (ADR-034): 0 pérdidas, 0 duplicados, 2 conflictos HOJA_CERRADA aplicados desde la bandeja, comparar por cuenta 8/8; las filas de teléfono real quedan «sustituido (emulado) — pendiente en 03.5-HUMAN-UAT.md»
- [Phase 03.5]: 03.5-21: R43 Complete; 03.2-HUMAN-UAT 1–3 y 03.3-HUMAN-UAT 1–4 siguen pending (referencia a 03.5-HUMAN-UAT.md); siguiente fase 3.5.1 por el orden del ROADMAP (3.5.1 y 3.5.2 insertadas antes de 4.1); gsd-executor de vuelta en sonnet
- [Phase 03.5]: 2026-12-22: sin teléfonos disponibles, el desarrollador (por LUCG) sustituye los teléfonos reales de la compuerta H3 por emulados (Pixel 7 Chromium, iPhone 15 WebKit) contra dev; D-13 sustituida; lo de teléfono real queda en 03.5-HUMAN-UAT.md (pending)

### Blockers

- **Prod caído (visto la tarde del 2026-12-31):** la API responde «Application not found». «Salud diaria» falla desde el 2026-12-28
  21:31 UTC. El desarrollador renovó el plan de Railway el 2026-12-31 y dev ya funciona, compilado de nuevo. A prod lo levantaría el run
  52258765671 (4.4), que compila desde cero y espera la aprobación de jaras97. También frena la promoción de la 5.1.
