# ROADMAP.md — LUCG Plataforma

Estado: [ ] pendiente · [~] en curso · [x] verificada en dev

## H0 Arranque y descubrimiento (sem 1–3)

- [ ] 0.1 Arranque técnico: monorepo sobre el repo del sitio (`apps/site`), ramas `dev`/`main`, Claude Code + GSD, Supabase dev y prod, API y apps base, proyectos de Vercel (site, web, driver) con dominios dev y prod, CI/CD, Sentry; el sitio importa `tokens.css`
- [ ] 0.1.1 Endurecimiento de seguridad (hallazgos de `00.1-SECURITY.md`): reportes de Playwright sin secretos (login por API con `storageState`, bypass sin URL en pasos/trazas), guardia del agente contra `gh api`/`gh secret`/`gh variable` hacia main y prod, el agente aprueba y fusiona lo de `dev` (el desarrollador solo aprueba prod al cerrar cada fase), entorno prod sin bypass de admin ni autoaprobación, evidencia de registro público desactivado en prod. La rotación de secretos queda para el cierre del proyecto (AR-07)
- [x] 0.2 Dominio: entrevistas, catálogos, estados (decidir si "En clasificación" es estado o solo evento `CLASIFICADO`), reglas IMILE (plazo, multas, perdidos), equivalencias de repartidores; contraste con `docs/requerimientos/informe-lucg.md`
- [x] 0.3 Identidad y prototipos de consola y PWA sobre `tokens.css` (el sitio público se ajusta a la misma identidad); prueba de PWA en Android e iPhone reales sin señal; ADR-3 confirmado (cerrada el 2026-12-03 por decisión del desarrollador: prueba de campo parcial, ADR-3 sigue en Propuesta y la prueba completa queda pendiente)
- [x] 0.4 Legal y contable: habilitación postal, política de datos, pólizas, modelo de pago a repartidores

Compuerta: LUCG firma estados, catálogos y pantallas.

## H1 Conector IMILE (sem 4–6) — R10–R14, R20–R26

- [x] 1.1 Modelo: cuentas, envíos, referencias, bultos, eventos, registrar_evento, derivar_estado (TDD)
- [ ] 1.1.1 Promoción a prod en un clic (ADR-013): el bot lleva dev a main con scripts/promover-prod.sh; el único paso humano por fase es aprobar prod con jaras97
- [x] 1.2 Importador de llegada y de entregas: detección, parseo, normalización, idempotencia, reporte
- [x] 1.3 Pendientes, antigüedad, vencimientos, multa estimada, controles de calidad
- [x] 1.4 Equivalencias de repartidor, cargos y liquidación por paquete entregado
- [x] 1.4.1 CI rápido para PR de documentación (INSERTADA)
- [x] 1.5 Consola: carga de archivos, tablero IMILE, reporte de cierre de mes

Compuerta: un mes real cargado; pendientes y liquidación cuadran con lo calculado a mano.

## H2 Núcleo operativo (sem 7–10) — R01–R03, R30–R32 (R33 pasa a 5.4, D-16)

- [x] 2.1 Cuentas, contratos y reglas; usuarios y roles; RLS completa (cerrada en dev el 2026-12-08; evidencia en `.planning/phases/02.1-cuentas-contratos-y-reglas-usuarios-y-roles-rls-completa/verificacion.md`)
- [x] 2.2 Máquina de estados completa y custodia; pruebas de toda transición (cerrada en dev el 2026-12-09; evidencia en `.planning/phases/02.2-m-quina-de-estados-completa-y-custodia-pruebas-de-toda-trans/verificacion.md`)
- [x] 2.3 Relación de llegada, recepción por escaneo, acta, aceptación tácita, notificación (cerrada en dev el 2026-12-10; evidencia en `.planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md`)
- [x] 2.3.1 Identificación de bultos en la recepción: códigos repetidos, lectura por referencia y fecha límite con la hora del servidor (INSERTADA; antes de la primera recepción real en prod)
- [x] 2.4 Captura rápida, etiqueta LUCG e impresión (cerrada en dev el 2026-12-11; evidencia en `.planning/phases/02.4-captura-r-pida-etiqueta-lucg-e-impresi-n/verificacion.md`)
- [x] 2.5 Clasificación, inventario físico vs lógico, bloqueos (cerrada en dev el 2026-12-11; evidencia en `.planning/phases/02.5-clasificaci-n-inventario-f-sico-vs-l-gico-bloqueos/verificacion.md`)

Compuerta: una recepción real con diferencias documentada en acta. **Cumplida en 2.3** (simulacro físico en dev del 2026-12-10: acta PRINCIPAL con recibidos, dañado con foto, faltante y sobrantes, huella y PDF, correo `delivered` y aceptación tácita; evidencia en `.planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md`, sección «Compuerta H2»).

## H3 Rutas y app del repartidor (sem 11–15) — R34, R40–R45

- [x] 3.1 Hojas de ruta, vehículos (R34), asignación por escaneo, confirmación de recepción, transferencias
- [x] 3.2 PWA base: instalación, sesión por dispositivo, descarga de ruta, cola local
- [x] 3.3 Entrega: receptor, firma, fotos, coordenadas, recaudo básico, parcial
- [x] 3.4 Novedades, política de intentos, cierre de ruta, FALTANTE
- [x] 3.5 Sincronización idempotente, conflictos, bandeja del coordinador
- [x] 3.5.1 Selector de cuenta del encabezado para cualquier aliado activo; sección IMILE solo cuando la cuenta usa el conector (INSERTADA; opción 1 del 2026-12-18)
- [x] 3.5.2 Contrato de API en e2e-dev: schemathesis con versión fijada, autenticado y que falla ante 5xx (INSERTADA; hallazgo del ciclo 1 de 3.5)

Compuerta: ruta completa sin señal sincronizada sin pérdidas en Android e iPhone.

## H4 Cierre del MVP (sem 16–18) — R50–R54

- [x] 4.1 Devoluciones a aliado y a IMILE con acta
- [x] 4.2 Reporte diario a cuentas; exportación de facturables
- [x] 4.3 PQR mínimo, tablero operativo con indicadores por repartidor (R53), semáforo de vencimientos, novedad visible a la cuenta (R54)
- [x] 4.4 Inventario inicial, capacitación, dos semanas en paralelo, primer PR `dev → main` de la plataforma a prod

Compuerta: diez días de conciliación sin diferencias; MVP en prod.

## H5 Portal y clientes directos (sem 19–24) — R60–R66, R33 (en 5.4, D-16 de 2.3)

- [ ] 5.1 Tarifas con historial
- [ ] 5.2 Portal transaccional y de aliados
- [ ] 5.3 Mostrador, envíos salientes, transportador tercero
- [ ] 5.4 Recogidas y viajes troncales con modalidad y costo
- [ ] 5.5 Seguimiento público y avisos al destinatario (WhatsApp)
- [ ] 5.6 Sitio público integrado (R65): acceso clientes, rastrear envío, cotización como solicitud

Compuerta: un cliente directo opera un mes sin ayuda.

## H6 Dinero (sem 25–30) — R70–R75

- [ ] 6.1 Recaudo completo
- [ ] 6.2 Cargos, prefacturas, integración contable
- [ ] 6.3 Cartera y cuentas por pagar
- [ ] 6.4 Liquidaciones por modalidad, documento soporte
- [ ] 6.5 Costos con prorrateo troncal (R74), gastos generales y flujo de caja (R75), rentabilidad, tablero financiero

Compuerta: cierre de mes desde el sistema validado por el contador.

---

## Phase Details

<!-- Sección agregada al adoptar GSD (2026-11-26). Las herramientas de GSD solo reconocen una fase si tiene un
     encabezado `### Phase N: Nombre`. Cada bloque repite, sin cambiarlos, el texto y la numeración de la fase de
     arriba. Los requisitos por fase y los criterios de éxito quedan en TBD: se fijan en /gsd:discuss-phase y
     /gsd:plan-phase de cada fase. Si algo de aquí no coincide con la lista de arriba, manda la lista de arriba. -->

### Phase 0.1: Arranque técnico

**Hito**: H0 Arranque y descubrimiento
**Goal**: Arranque técnico: monorepo sobre el repo del sitio (`apps/site`), ramas `dev`/`main`, Claude Code + GSD, Supabase dev y prod, API y apps base, proyectos de Vercel (site, web, driver) con dominios dev y prod, CI/CD, Sentry; el sitio importa `tokens.css`
**Depends on**: Nada (primera fase)
**Requirements**: TBD (el hito H0 no tiene requisitos asignados en este ROADMAP)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 0.1. Compuerta del hito H0: LUCG firma estados, catálogos y pantallas.

**Plans**: 12 plans (6 waves)

Plans:

- [x] 00.1-01-PLAN.md — Guardas del agente (CLI v3), GSD normalizado (D-20), CODEOWNERS, runbook de paneles H-1..H-10, plantilla de verificacion.md
- [x] 00.1-02-PLAN.md — Python 3.12 + uv.lock, ruff/mypy, Supabase CLI v3 config.toml, 0001 sin contraseña, 0002 procrastinate, pruebas negativas RLS [BLOCKING db reset]
- [x] 00.1-03-PLAN.md — /health con SHA y consulta real (503), JWT sin HS256 con iss/aud, GET /yo con set_contexto
- [x] 00.1-04-PLAN.md — Diagnóstico protegido (ping/jobs/error), Sentry 3 restrictivo, lifespan procrastinate, Dockerfile + railway.*.json, cliente regenerado
- [x] 00.1-05-PLAN.md — ESLint 9 flat en web/driver, devDeps justificadas, __APP_VERSION__ de la consola, vercel.json SPA
- [x] 00.1-06-PLAN.md — PWA instalable (íconos, manifest, precache, /diagnostico), bypass de Vercel en Playwright, e2e sin red
- [x] 00.1-07-PLAN.md — Sitio importa tokens.css sin cambio visual; comparación visual sitio-prod vs sitio-preview
- [x] 00.1-08-PLAN.md — Login real en la consola, panel /yo, botones de error Sentry; e2e de login y worker
- [x] 00.1-09-PLAN.md — CI completo (api, web, e2e-preview, visual-sitio), migrate CLI v3 --remote, deploy dev/prod a Railway, e2e encadenado, salud diaria, scripts
- [ ] 00.1-10-PLAN.md — [humano] Organizaciones de LUCG, transferencia del repo, Supabase, Sentry, Railway, Vercel, DNS y secretos
- [ ] 00.1-11-PLAN.md — Suite completa, variables, protección de dev, cierre-fase a dev y evidencia en dev
- [ ] 00.1-12-PLAN.md — [humano] Evidencia Sentry/PWA, protección de main, PR dev→main manual, prod y commit de la evidencia

### Phase 0.1.1: Endurecimiento de seguridad

**Hito**: H0 Arranque y descubrimiento
**Goal**: Cerrar las 11 amenazas abiertas de `00.1-SECURITY.md` (C-1 a C-4): reportes de Playwright sin secretos (login por API con `storageState`, bypass sin URL en pasos/trazas), guardia del agente contra `gh api`/`gh secret`/`gh variable` hacia main y prod con prueba de regresión, entorno prod sin bypass de admin ni autoaprobación, evidencia de registro público desactivado en prod, decisión sobre organización de GitHub (D-03). Aprobaciones: el agente fusiona sus PRs a `dev` sin intervención humana (vía script que exige base=`dev` y CI verde; `gh pr merge` crudo sigue bloqueado) y el desarrollador solo aprueba prod, una vez por cierre de fase (una sola aprobación en deploy-prod); requiere ADR que ajuste ADR-008 y CLAUDE.md. La rotación de secretos y el borrado de artefactos quedan para el cierre del proyecto (AR-07)
**Depends on**: Phase 0.1
**Requirements**: TBD (el hito H0 no tiene requisitos asignados en este ROADMAP)
**Success Criteria** (what must be TRUE):

  1. `/gsd:secure-phase 0.1` termina con `threats_open: 0`.
  2. Un PR del agente a `dev` llega a fusionarse y desplegarse en dev sin ninguna acción del desarrollador; un intento del agente de fusionar o aprobar hacia `main`/prod sigue bloqueado.
  3. El cierre de una fase pide al desarrollador una sola aprobación: la de prod.

**Plans**: 16 plans (13 a 16 de cierre de brechas)

Plans:

- [x] 00.1.1-01-PLAN.md — [humano] Cuenta del bot y token classic; invitación write sin admin; scripts/auditar-github.sh
- [x] 00.1.1-02-PLAN.md — [humano] Ventana D-18a/D-22 (prod revisor único, sin bypass, Production, ruleset de main), sesión aislada del bot y ADR-009 en Propuesto
- [x] 00.1.1-03-PLAN.md — Playwright sin secretos: trace/video off, bypass por cookie, login por API con storageState
- [x] 00.1.1-04-PLAN.md — Compuerta de secretos (zip base64 recursivo) con regresión sobre un reporte real
- [x] 00.1.1-05-PLAN.md — Compuerta y subida solo en fallo en CI; URL del run como evidencia; e2e-preview en verde
- [x] 00.1.1-06-PLAN.md — Guardia ampliada (gh api, secret/variable de prod, GraphQL, curl, git push) con prueba de regresión
- [x] 00.1.1-07-PLAN.md — fusionar-dev.sh, cierre-fase con fusión del bot, job guardia requerido en dev
- [x] 00.1.1-08-PLAN.md — deploy-prod con un solo job en prod (acción compuesta de migración) y humo con registro cerrado
- [x] 00.1.1-09-PLAN.md — ADR-009, CLAUDE.md, memoria; 00.1-SECURITY.md con C-1/C-2/C-4 cerradas, AR-08 y R1-R6
- [x] 00.1.1-10-PLAN.md — [humano] Cierre a dev por el bot con evidencia; el desarrollador fusiona dev→main
- [x] 00.1.1-11-PLAN.md — [humano] Bot sin poder de aprobar, aprobación única de prod, evidencia de C-3
- [x] 00.1.1-12-PLAN.md — [sesión principal] /gsd:secure-phase 0.1 → threats_open: 0; PR de evidencia fusionado por el bot (re-auditoría en el plan 14)
- [x] 00.1.1-13-PLAN.md — [brechas] Guardia normalizada en Python (shlex, flags globales, multilínea, llavero de jaras97, falla cerrada) con regresión ampliada
- [x] 00.1.1-14-PLAN.md — [brechas] SECURITY/ADR-009 con la guardia normalizada y re-auditoría /gsd:secure-phase 0.1 [sesión principal] (OPEN_THREATS por percent-encoding; Task 3 reemplazada por el 16)
- [x] 00.1.1-15-PLAN.md — [brechas] Guardia con rutas de la API decodificadas y canónicas (percent-encoding, %2F, ., ..) y sin reescrituras del cliente (globbing de curl, --request-target, {branch}), regresión con las sondas de la re-auditoría; deny de settings.json con las rutas de D-06; evidencia en SECURITY/ADR-009 (W1 estrecho; W2 en R1; W3 por D-06)
- [x] 00.1.1-16-PLAN.md — [brechas] /simplify, /code-review y /gsd:secure-phase 0.1 [sesión principal]; cierre a dev por el bot con evidencia en dev

### Phase 0.2: Dominio

**Hito**: H0 Arranque y descubrimiento
**Goal**: Dominio: entrevistas, catálogos, estados (decidir si "En clasificación" es estado o solo evento `CLASIFICADO`), reglas IMILE (plazo, multas, perdidos), equivalencias de repartidores; contraste con `docs/requerimientos/informe-lucg.md`
**Depends on**: Phase 0.1
**Requirements**: TBD (el hito H0 no tiene requisitos asignados en este ROADMAP)
**Success Criteria** (what must be TRUE):

  1. `docs/dominio/` tiene los 21 estados (nombre, hito, grupo del panel), la matriz completa con sección CONECTOR, catálogos y reglas IMILE como parámetros, coherentes con el enum, el seed y la skill (`dominio_check.py` y `glosario.py --check` en CI).
  2. Las entrevistas por área se hicieron con la guía y los cuestionarios; las respuestas están incorporadas y lo no respondido queda como riesgo abierto con valor por defecto (D-04). Enmienda 2026-12-02: sin entrevistas; el desarrollador adoptó los defaults en nombre de LUCG (D-05 enmendada).
  3. El seed tiene catálogos reales no personales (9 zonas, 3 intentos en 3 días, reglas nuevas) probado tras `db reset`, y la especificación de la migración de 1.1 está escrita (sin migración en 0.2).
  4. Las fixtures IMILE anonimizadas pasan `test_fixtures_imile.py` contra la skill (corregida si los Excel reales difieren) con verificación de fuga en cero; el cruce DA ↔ repartidores está confirmado en la carpeta privada.
  5. El desarrollador aprobó el acta PDF en lugar de gerencia de LUCG (enmienda D-05, 2026-12-02) (estados, transiciones, catálogos y reglas; las pantallas se firman en 0.3); en el repo solo queda su SHA-256 en `verificacion.md` y ningún PDF ni dato real.

**Plans**: 11/11 plans executed

Plans:

- [x] 00.2-01-PLAN.md — Borrador de estados (21, nombres del informe, hitos, panel) y matriz de transiciones con sección CONECTOR
- [x] 00.2-02-PLAN.md — Borrador de catálogos (causas con categoría y origen, zonas, receptores), reglas IMILE como parámetros y riesgos abiertos
- [x] 00.2-03-PLAN.md — Guía de entrevista y cuestionarios de gerencia (contrato IMILE primero), bodega, coordinación y liquidación
- [x] 00.2-04-PLAN.md — Seed con zonas y contrato IMILE de 3 intentos, prueba de seed y especificación de la migración de 1.1
- [x] 00.2-05-PLAN.md — Herramientas locales de anonimización y cruce de repartidores probadas con Excel sintético (seudónimos sin 3 inicial, teléfonos vaciados)
- [x] 00.2-06-PLAN.md — Plantilla del acta y generador Markdown → HTML → PDF sin dependencias nuevas
- [x] 00.2-07-PLAN.md — Verificador de coherencia del dominio en CI, skill lucg-dominio y glosario generado; borrador a dev
- [x] 00.2-08-PLAN.md — Prueba de fixtures contra la skill (skip); [humano] Excel reales y lista de repartidores; skill imile-conector contrastada y propuesta de cruce privada
- [x] 00.2-09-PLAN.md — [humano] Cruce confirmado; fixtures IMILE anonimizadas con verificación de fuga
- [x] 00.2-10-PLAN.md — [humano] Respuestas de LUCG incorporadas en dominio, seed, especificación, skill y glosario
- [x] 00.2-11-PLAN.md — Acta PDF aprobada por el desarrollador (D-05 enmendada), SHA-256 en verificacion.md y cierre de fase en dev

### Phase 0.3: Identidad y prototipos de consola y PWA sobre `tokens.css` (el sitio público se ajusta a la misma identidad); prueba de PWA en Android e iPhone reales sin señal; ADR-3 confirmado

**Hito**: H0 Arranque y descubrimiento
**Goal**: Identidad y prototipos de consola y PWA sobre `tokens.css` (el sitio público se ajusta a la misma identidad); prueba de PWA en Android e iPhone reales sin señal; ADR-3 confirmado
**Depends on**: Phase 0.2
**Requirements**: TBD (el hito H0 no tiene requisitos asignados en este ROADMAP)
**Success Criteria** (what must be TRUE):

  1. `packages/ui` tiene tokens nuevos (sin redefinir los existentes, `visual-sitio` igual) y la biblioteca de componentes sobre shadcn/ui reescrita a los tokens LUCG, con pruebas de contraste y de componentes (D-01, D-02, D-20, D-21).
  2. La consola (8 pantallas según D-06: ingreso con navegación, tablero IMILE, detalle de envío, carga IMILE con reporte de importación, equivalencias, liquidación, cierre de mes IMILE y recepción por escaneo) y la PWA (flujo de ruta completo) son prototipos navegables con datos falsos coherentes con `docs/dominio/`, con los cuatro estados por pantalla, accesibles y fuera de prod (D-03 a D-08).
  3. La PWA del prototipo usa la cola Dexie real, escáner, firma, fotos comprimidas y GPS contra un endpoint desechable de dev con `Idempotency-Key`, tablas con RLS y bucket privado (migración 0003 aplicada por `migrate.yml`) (D-10 a D-12, D-17 a D-19).
  4. La prueba de campo en un Android de gama baja y un iPhone reales sin señal llegó a dev sin pérdida ni duplicados (conteos del agente en `verificacion.md`) y ADR-003 quedó Aceptado o Rechazado-parcial con fase de Capacitor el mismo día (D-13 a D-16).
  5. El desarrollador aprobó el acta de pantallas en nombre de LUCG; solo su SHA-256 queda en `verificacion.md` (D-09). Compuerta del hito H0: estados, catálogos y pantallas firmados.

**Plans**: 19 plans

Plans:

- [x] 00.3-01-PLAN.md — Base de packages/ui: dependencias de la fase, tokens nuevos con prueba de contraste, cn, base.css y fuentes, guarda del sitio
- [x] 00.3-02-PLAN.md — Componentes base (botón, campos, avisos, estados de lista, diálogos de confirmación, banda del prototipo)
- [x] 00.3-03-PLAN.md — Componentes de consola (semáforo de plazo, tabla, pestañas, hoja lateral, línea de eventos, carga de archivo)
- [x] 00.3-04-PLAN.md — Componentes de la PWA (contador de pendientes, barra de acción, visor de escaneo, panel de firma)
- [x] 00.3-05-PLAN.md — [BLOCKING] Migración 0003 de prueba de campo (tablas con RLS, bucket privado) e idempotencia en la API
- [x] 00.3-06-PLAN.md — Módulo desechable prueba_campo en la API (ruta de prueba, eventos, URLs firmadas de fotos), solo fuera de prod
- [x] 00.3-07-PLAN.md — Infraestructura de dev: excepción de protección de la PWA (ADR-008), CORS, usuario repartidor y proyectos Playwright
- [x] 00.3-08-PLAN.md — Base offline de la PWA: Dexie v2, fotos comprimidas, escáner zxing-wasm local, GPS, fixtures y etiquetas de prueba
- [x] 00.3-09-PLAN.md — (TDD) Sincronización por lotes idempotentes, subida de fotos y disparadores
- [x] 00.3-10-PLAN.md — PWA: marco del prototipo, ingreso, registro del teléfono, ruta del día y parada
- [x] 00.3-11-PLAN.md — PWA: recepción, entrega (firma, fotos, parcial, recaudo) y novedad con borrador
- [x] 00.3-12-PLAN.md — PWA: cierre de ruta, cola, lista guiada de la prueba de campo (con escaneo sin red) y e2e sin red, de estados y de accesibilidad
- [x] 00.3-13-PLAN.md — Consola: marco del prototipo, datos falsos, login y consola migrados, guarda de prototipos fuera de prod
- [x] 00.3-14-PLAN.md — Consola: tablero IMILE, detalle de envío y carga de archivos con reporte
- [x] 00.3-15-PLAN.md — Consola: equivalencias, liquidación, cierre de mes, recepción por escaneo y e2e con accesibilidad
- [x] 00.3-16-PLAN.md — Generador del acta de pantallas y primer cierre a dev verificado
- [x] 00.3-17-PLAN.md — [humano] Prueba de campo en Android e iPhone, conteos en dev y ADR-003 decidido (parcial: solo escaneo sin red en un iPhone; ADR-003 sigue en Propuesta)
- [x] 00.3-18-PLAN.md — [humano] Acta de pantallas desde dev aprobada por el desarrollador en nombre de LUCG
- [x] 00.3-19-PLAN.md — Hash del acta, ROADMAP y STATE, cierre final de la fase en dev

### Phase 0.4: Legal y contable

**Hito**: H0 Arranque y descubrimiento
**Goal**: Legal y contable: habilitación postal, política de datos, pólizas, modelo de pago a repartidores
**Depends on**: Phase 0.3
**Requirements**: TBD (el hito H0 no tiene requisitos asignados en este ROADMAP)
**Success Criteria** (what must be TRUE):

  1. `docs/legal/` tiene los 4 temas, el README, el impacto por fase, los riesgos y los 4 textos, con fuente y fecha en cada afirmación normativa (`legal_check.py` en verde).
  2. Cada fase posterior afectada (1.1, 1.4, 2.1, 2.4, 3.1, 3.2, 3.3, 4.3, 5.2, 5.5, 5.6, 6.2, 6.4) tiene al menos una obligación asignada, y la especificación 1.1 incluye la modalidad legal y el plazo PQR.
  3. Cada punto sin respuesta tiene un default y una fila con destinatario (gerencia, contador o abogado).
  4. El acta queda aprobada, con su hash en `verificacion.md`; PR a dev fusionado por el bot con CI verde.
  5. La especificación de 1.1 incluye `modalidad_legal`, `operador_responsable` y `pqr_plazo_habiles`, y ninguna regla legal nombra a un aliado (D-07).

  Compuerta del hito H0: LUCG firma estados, catálogos y pantallas.

**Plans**: 8 plans

Plans:

- [x] 00.4-01-PLAN.md — Verificador legal_check.py (contrato C1-C10, --parcial, --cierre) con fixture y casos rotos en CI; índice y trazabilidad D-01..D-21 de docs/legal
- [x] 00.4-02-PLAN.md — Habilitación postal (LUCG subcontratista, servicio propio bloqueado, obligaciones latentes, PQR 15 días hábiles) y pólizas y siniestros
- [x] 00.4-03-PLAN.md — Datos personales: roles responsable/encargado, obligaciones, transmisión internacional, retención por tipo de dato, seguimiento mínimo
- [x] 00.4-04-PLAN.md — Pago a repartidores: vinculación, documento soporte semanal, exportable de 1.4, requisitos D-20, Ley 2466 y límites contra subordinación
- [x] 00.4-05-PLAN.md — Borradores de política, aviso, autorización del repartidor y cláusula de transmisión
- [x] 00.4-06-PLAN.md — Guía de preguntas a gerencia y contador y registro de riesgos legales enlazado desde el dominio
- [x] 00.4-07-PLAN.md — Impacto por fase y sección 4c de la especificación de 1.1 (modalidad_legal, operador_responsable, pqr_plazo_habiles)
- [x] 00.4-08-PLAN.md — Acta legal aprobada por el desarrollador (solo hash), criterios de éxito en ROADMAP y cierre de fase en dev

### Phase 1.1: Modelo

**Hito**: H1 Conector IMILE
**Goal**: Modelo: cuentas, envíos, referencias, bultos, eventos, registrar_evento, derivar_estado (TDD)
**Depends on**: Phase 0.4
**Requirements**: R10, R11, R12, R13, R14 (R20–R26 son de 1.2–1.5; 1.1 deja `registrar_evento` con actor CONECTOR, `tarifas_repartidor`, `fecha_limite` y marcas)
**Success Criteria** (what must be TRUE):

  1. `supabase db reset` aplica 0004 (especificación §1–4c: categoria, alias, `tarifas_repartidor`, `motivos_bloqueo`, `modalidad_legal` con default SUBCONTRATISTA, `operador_responsable`, `app.parametros` con `lucg_habilitacion_postal`, reglas con `pqr_plazo_habiles` y `pqr_recurso_plazo_habiles` en 15) y 0005 (catálogos idempotentes, categoria not null); el seed solo trae lo ficticio local, `dominio_check.py` sigue verde y ADR-010 está escrito (D-13, D-14).
  2. La proyección del envío y de sus bultos solo cambia con `registrar_evento`: un UPDATE directo falla en la base (trigger `evento_en_curso`) y `app.eventos` no admite UPDATE ni DELETE para ningún rol (D-02, R11).
  3. `estados.py` coincide fila a fila con `docs/dominio/transiciones.md`; `derivar_estado` es puro y una prueba de propiedades demuestra que la proyección guardada (envíos y bultos) es igual a la derivación de los eventos; un terminal solo sale por CORRECCION de coordinador o superadministrador, con motivo y fila de auditoría (D-01, D-05, D-09, D-10, R12, R14).
  4. Los casos del conector funcionan: la llegada crea el envío con un bulto igual a la guía, referencia `guia_aliado` y `fecha_limite`; la entrega sin llegada crea ENTREGADO con `sin_llegada_registrada`; los conflictos se registran con `CONFLICTO_CONECTOR` sin cambiar el estado; el reenvío del mismo evento es idempotente y `hora_servidor` es creciente (D-03, D-07, D-11, D-12, R10, R13).
  5. `GET /api/v1/envios/resolver` y `GET /api/v1/envios/{id}` responden con RLS (404 entre cuentas), el cliente `packages/api-client` está regenerado y CI exige 90 % de cobertura en `app/modules/envios` (D-08, D-16).
  6. Cambios fusionados en dev por el bot con CI verde; en dev están las migraciones 0004 y 0005 con los catálogos y e2e-dev pasa la prueba de la API de envíos; evidencia en `verificacion.md`.

  Compuerta del hito H1: un mes real cargado; pendientes y liquidación cuadran con lo calculado a mano.

**Plans**: 10 plans en 7 olas (ninguna ola comparte la base local con un plan que hace `db reset` o commits reales)

Plans:

- [x] 01.1-01-PLAN.md — (ola 2) Migración 0004: esquema §1–4c, trigger de proyección (D-02), eventos inmutables, índice de bultos, ADR-011 y reset local
- [x] 01.1-02-PLAN.md — (ola 1) estados.py declarativo contra transiciones.md, paridad de enums, calcular_fecha_limite y fixtures de tests/envios
- [x] 01.1-03-PLAN.md — (ola 1) Legitimidad de hypothesis verificada por la API de PyPI e instalación como dependencia de desarrollo
- [x] 01.1-04-PLAN.md — (ola 3) Migración 0005 de catálogos idempotente, seed ficticio, dominio_check y catalogos.md, ADR-010
- [x] 01.1-05-PLAN.md — (ola 2) (TDD) Derivación pura: aplicar y derivar_estado, errores de dominio
- [x] 01.1-06-PLAN.md — (ola 4) (TDD) registrar_evento: creación, bloqueo, idempotencia, conflictos, hora monótona, bultos y fecha_limite
- [x] 01.1-07-PLAN.md — (ola 4) (TDD) resolver_referencia por niveles con ambigüedad y RLS
- [x] 01.1-08-PLAN.md — (ola 5) CORRECCION con rol y auditoría; propiedades (hypothesis) y concurrencia
- [x] 01.1-09-PLAN.md — (ola 6) GET /envios/resolver y /envios/{id}, OpenAPI y cliente regenerados
- [x] 01.1-10-PLAN.md — (ola 7) Compuerta de cobertura 90 %, e2e de la API, /simplify y /code-review, cierre en dev con evidencia

### Phase 1.2: Importador de llegada y de entregas

**Hito**: H1 Conector IMILE
**Goal**: Importador de llegada y de entregas: detección, parseo, normalización, idempotencia, reporte
**Depends on**: Phase 1.1
**Requirements**: R20, R21, R22 (R23–R26 quedan para 1.3–1.5)
**Success Criteria** (what must be TRUE):

  1. Importar las fixtures en una cuenta con contrato de 2 días da conteos estables: `llegada.xlsx` 219 creadas (RECIBIDO_BODEGA, `fecha_limite` 23:59 Bogotá + 2 días, 1 `fuera_cobertura`); luego `entregas_dia.xlsx` 13 aplicadas; luego `entregas_mes.xlsx` 503 creadas con `sin_llegada_registrada` (2 `fuera_cobertura`); 722 envíos y 735 eventos; reimportar cualquiera crea una importación nueva con todo `repetida` y no cambia esos conteos (R20, R21, R22, D-04, D-11).
  2. Importar `entregas_dia` antes que la llegada termina con los 13 envíos ENTREGADO, `fecha_limite` fijada desde el Scan Time, sin `sin_llegada_registrada` y sin `CONFLICTO_CONECTOR` (206 creadas y 13 aplicadas); la regla vive en `modules/envios` y en `transiciones.md` (D-09).
  3. Una fila mala queda `error` con su número y motivo, el resto entra y la importación termina COMPLETADA_CON_ERRORES; una caída de la base no culpa filas y el job reanuda sin duplicar (D-05, ADR-014).
  4. `POST /api/v1/importaciones/imile` responde 202 (coordinador, `Idempotency-Key`, 422 con cabecera desconocida antes de encolar), el original queda en el bucket privado `importaciones` y el worker de dev procesa la importación hasta COMPLETADA (e2e-dev `importaciones-api`); CI exige 90 % de cobertura en `app/modules/envios` y `app/modules/conectores/imile` (D-01, D-03).
  5. El CLI (`just importar-imile`) usa el mismo servicio y el mes privado queda cargado en la cuenta IMILE de dev por el endpoint, con sus conteos en `verificacion.md`, como preparación de la compuerta de H1 (D-02).

  Compuerta del hito H1 (se cierra en 1.5): un mes real cargado; pendientes y liquidación cuadran con lo calculado a mano.

**Plans**: 10 plans en 7 olas (gsd-executor en opus durante la fase; ninguna ola comparte la base local con un `db reset`)

Plans:

- [x] 01.2-01-PLAN.md — (ola 1) envios: llegada tardía D-09, fuera_cobertura derivada, `_origen` ignorado, diferencias en EventoIdReutilizado, envio_creado
- [x] 01.2-02-PLAN.md — (ola 1) defusedxml justificada; paquete del conector, columnas, errores y lector endurecido por cabecera
- [x] 01.2-03-PLAN.md — (ola 2) normalización, UUID v5 determinista y payload mínimo
- [x] 01.2-04-PLAN.md — (ola 2) migración 0006 (importaciones, filas, RLS, bucket), tipos y fixtures compartidas
- [x] 01.2-05-PLAN.md — (ola 3) Storage del original, crear/procesar/obtener importación reanudable por fila, ADR-014
- [x] 01.2-06-PLAN.md — (ola 4) job procesar_importacion_imile con reintentos y locks, Sentry en el worker
- [x] 01.2-07-PLAN.md — (ola 5) CLI, gate de cobertura del conector y script de carga a dev
- [x] 01.2-08-PLAN.md — (ola 5) endpoint POST 202 y GET del reporte, cliente regenerado, e2e de dev
- [x] 01.2-09-PLAN.md — (ola 6) verificación local con /simplify y /code-review, preparación de dev y ciclo 1 de cierre
- [x] 01.2-10-PLAN.md — (ola 7) carga del mes privado en dev, verificacion.md y ciclo 2 de cierre

### Phase 1.3: Pendientes, antigüedad, vencimientos, multa estimada, controles de calidad

**Hito**: H1 Conector IMILE
**Goal**: El backend calcula y expone, sobre los envíos IMILE importados, los pendientes con su antigüedad, los vencidos y entregados tarde contra `fecha_limite`, la multa estimada según el contrato y los hallazgos de los 8 controles de calidad con umbrales por cuenta; API de lectura más exportación .xlsx, sin pantalla
**Depends on**: Phase 1.2
**Requirements**: R24, R25
**Success Criteria** (what must be TRUE):

  1. Con las fixtures (llegada, entregas del día y del mes) y un «ahora» congelado en 2026-11-05 12:00 de Bogotá, el resumen da conteos exactos: 206 pendientes (todos en el rango 3–5), 206 vencidos, 13 entregados tarde y 503 sin plazo, con la hora de la última entrega importada; reimportar no cambia nada (R24, D-01..D-05, D-17).
  2. La multa estimada se calcula para FIJO_POR_ENVIO, FIJO_POR_DIA (día iniciado: un minuto tarde = 1 día) y PORCENTAJE_FLETE sobre vencidos (hasta ahora) y tarde (hasta la entrega); con `multa.tipo`, `multa.valor` o `flete_por_envio` en null el monto sale null con «por confirmar: gerencia» y los vencidos se siguen listando (R24, D-06..D-09).
  3. Cada uno de los 8 controles tiene un caso que lo dispara y otro que no; cambiar un umbral en `contratos.reglas.controles_calidad` y recalcular cambia los hallazgos de `app.hallazgos_calidad` sin tocar `app.eventos` ni `envios.marcas`; el recalculo se encadena tras cada importación, lo reconcilia un periódico por huella y se corre a mano por CLI (R25, D-11..D-14).
  4. `GET /api/v1/seguimiento/{resumen,pendientes,vencimientos,vencimientos.xlsx}` y `GET /api/v1/calidad/hallazgos` responden 200 a un coordinador y 401 sin token en dev (e2e-dev `seguimiento-api`), y las pruebas de API locales cubren el 403 a un usuario de cuenta o sin rol; `packages/api-client` queda regenerado (D-15, D-16).
  5. El resumen sobre el mes cargado en la cuenta IMILE de dev cuadra con un SQL independiente y los conteos (pendientes por rango, vencidos, tarde, sin plazo, hallazgos por control) quedan en `verificacion.md` (D-17).

  Compuerta del hito H1 (se cierra en 1.5): un mes real cargado; pendientes y liquidación cuadran con lo calculado a mano.

**Plans**: 10 plans en 6 olas (la migración corre en la ola 1 junto a planes puros, sin pruebas de base en paralelo con el `db reset`)

Plans:

- [x] 01.3-01-PLAN.md — (ola 1) migración 0007 (hallazgos_calidad, calculos_calidad, catálogo de controles, claves flete_por_envio y controles_calidad), seed, tipos, helper importar_fixture y reglas-imile.md
- [x] 01.3-02-PLAN.md — (ola 1) capa pura de rangos, vencimiento, días iniciados y multa (hypothesis)
- [x] 01.3-03-PLAN.md — (ola 1) capa pura de los 8 controles de calidad, umbrales efectivos y huella (hypothesis)
- [x] 01.3-04-PLAN.md — (ola 2) consultas de seguimiento: hechos por envío, resumen, pendientes y vencimientos con «ahora» inyectado
- [x] 01.3-05-PLAN.md — (ola 2) lecturas tipadas de entregas en envios.consulta (ADR-006), recalculo de hallazgos por (cuenta, día) y lista de hallazgos
- [x] 01.3-06-PLAN.md — (ola 3) endpoints de seguimiento y de hallazgos, exportación .xlsx de vencimientos
- [x] 01.3-07-PLAN.md — (ola 3) CLI de recalculo, recalculo encadenado tras la importación (worker y CLI), periódico revisar_calidad y ADR-015
- [x] 01.3-08-PLAN.md — (ola 4) cliente regenerado, e2e seguimiento-api y glosario
- [x] 01.3-09-PLAN.md — (ola 5) verificación local con /simplify y /code-review, ciclo 1 de cierre en dev
- [x] 01.3-10-PLAN.md — (ola 6) cuadre del mes en dev contra SQL independiente, verificacion.md y ciclo 2 de cierre

### Phase 1.4: Equivalencias de repartidor, cargos y liquidación por paquete entregado

**Hito**: H1 Conector IMILE
**Goal**: El backend convierte el DA de cada entrega IMILE en un repartidor de LUCG mediante equivalencias sugeridas y confirmadas por una persona, genera el cargo `PAGO_ENTREGA` con la tarifa vigente (evento `CARGO_GENERADO` + `app.cargos`, reversos por `CORRECCION`) y produce la liquidación mensual por repartidor con cierre explícito, huella y exportable para el contador; API, CLI y jobs, sin pantalla; cruce y cuadre del mes real en dev
**Depends on**: Phase 1.3
**Requirements**: R23, R26 (parte de repartidores; el cierre de mes para IMILE es de 1.5), R14
**Success Criteria** (what must be TRUE):

  0. Arrastre de 0.2: el cruce de los DA del mes real en dev queda confirmado contra la lista real de repartidores de LUCG, con los conteos en `verificacion.md`: con repartidor, no liquidables y pendientes, sin nombres (D-06, D-07, D-12).
  1. Con las fixtures y tarifas sintéticas, la liquidación por repartidor y periodo da totales exactos, incluidos varios DA por repartidor, un DA no liquidable, uno pendiente, uno sin tarifa y un cambio de tarifa a mitad de mes; regenerar o reimportar no duplica cargos (D-01..D-04, D-09, D-10, D-13, D-19).
  2. Confirmar una equivalencia, cargar una tarifa o reasignar genera o reversa los cargos de los periodos abiertos sin tocar los cerrados; una entrega tardía después del cierre cae en el primer periodo abierto con su fecha real y su semana ISO; toda acción queda auditada (D-05, D-14, D-16, D-17, R14).
  3. Los endpoints de equivalencias, repartidores y liquidación y el exportable (.xlsx y .csv con las 10 columnas de `docs/legal/pago-repartidores.md`) responden 200 a un coordinador y 401 sin token en dev (e2e-dev `liquidacion-api`); las pruebas locales cubren el 403; `packages/api-client` queda regenerado (D-11, D-15, D-18).
  4. Sobre el mes real en dev, las entregas por repartidor (liquidables, sin tarifa y no liquidables) cuadran contra un SQL independiente, con los conteos en `verificacion.md`; los montos reales esperan las tarifas de gerencia (D-19).

  Compuerta del hito H1 (se cierra en 1.5): un mes real cargado; pendientes y liquidación cuadran con lo calculado a mano.

**Plans**: 12 plans en 11 olas (la migración corre en la ola 1 solo junto a la capa pura; de la ola 4 en adelante los planes con pruebas de base van en serie)

Plans:

- [x] 01.4-01-PLAN.md — (ola 1) migración 0008 (cargos inmutables, periodos, equivalencias confirmables, repartidores con documento, tarifas sin solape), tipos y ADR-016
- [x] 01.4-02-PLAN.md — (ola 1) capa pura de liquidación: periodo y semana ISO de Bogotá, tarifa vigente, periodo de destino, ids v5, sugerencia (hypothesis) y gate del 90 %
- [x] 01.4-03-PLAN.md — (ola 2) envios.cargos (CARGO_GENERADO y reverso por CORRECCION) y lecturas tipadas de entregas
- [x] 01.4-04-PLAN.md — (ola 3) contratos del módulo, generación idempotente de cargos y equivalencias pendientes, cuadre con las fixtures
- [x] 01.4-05-PLAN.md — (ola 4) equivalencias (confirmar, no liquidable, reasignar con reversos) y repartidores y tarifas con auditoría
- [x] 01.4-06-PLAN.md — (ola 5) periodos: resumen, cierre con huella, tardía y concurrencia; exportable .xlsx y .csv
- [x] 01.4-07-PLAN.md — (ola 6) job de cargos encadenado tras la importación, periódico reconciliar_cargos, CLI de importación y regla 4 de la skill
- [x] 01.4-08-PLAN.md — (ola 7) API de equivalencias, repartidores y liquidación
- [x] 01.4-09-PLAN.md — (ola 8) CLI de carga desde CSV privado, generar y cerrar periodo, recetas just
- [x] 01.4-10-PLAN.md — (ola 9) cliente regenerado, e2e liquidacion-api de solo lectura y glosario
- [x] 01.4-11-PLAN.md — (ola 10) verificación local con /simplify y /code-review, ciclo 1 de cierre en dev
- [x] 01.4-12-PLAN.md — (ola 11) carga real en dev (ruta del CSV: único insumo humano), cruce y cuadre del mes, verificacion.md y ciclo 2

### Phase 01.4.1: CI rápido para PR de documentación (INSERTED)

**Hito**: H1 Conector IMILE (infraestructura de CI)
**Goal:** Que los PR que solo cambian documentación (`.planning/`, `docs/`, `*.md`) pasen CI y se fusionen a dev en minutos, sin correr `api` (pytest con cobertura), `web` ni `e2e-preview`, y que el despliegue a dev no repita el e2e completo cuando el commit fusionado solo trae documentación.
**Requirements**: ninguno de producto (pedido del desarrollador el 2026-12-06: el ciclo 2 de la fase 1.4, solo documentación, tardó como un PR de código)
**Depends on:** Phase 1.4
**Success Criteria** (what must be TRUE):

  1. Un PR solo de documentación pasa todos los checks requeridos en menos de 2 minutos y `scripts/fusionar-dev.sh` lo fusiona (D-14 sigue cumpliéndose: los checks requeridos reportan éxito, no quedan pendientes).
  2. Un PR que toca código (o `supabase/`, `.github/`, `package.json`, `pyproject.toml`, lockfiles, `justfile`, `scripts/`) corre exactamente los mismos jobs que hoy.
  3. Tras fusionar un commit solo de documentación, el despliegue a dev no ejecuta el e2e completo ni redespliega la API; con código, todo igual que hoy.
  4. La protección de ramas de `dev` y `main` y la guardia de prod no se debilitan; el PR dev → main del cierre de fase sigue exigiendo todos los checks.

**Plans:** 3/3 plans complete

Plans:

- [x] 01.4.1-01-PLAN.md — (ola 1) clasificador de cambios con lista blanca y pruebas sin red; caso solo docs en fusionar-dev
- [x] 01.4.1-02-PLAN.md — (ola 2) job cambios en ci.yml y deploy-dev.yml, desplegar-api, ADR-017 y mensaje de cierre-fase
- [x] 01.4.1-03-PLAN.md — (ola 3) verificación local, ciclo de código y ciclo de documentación en dev, verificacion.md

### Phase 1.5: Consola

**Hito**: H1 Conector IMILE
**Goal**: Consola: el coordinador carga los archivos IMILE, sigue el tablero, resuelve equivalencias, revisa la liquidación y cierra el mes con el reporte IMILE congelado, sin usar CLI
**Depends on**: Phase 1.4
**Requirements**: R10, R11, R14, R20, R21, R22, R23, R24, R25, R26
**Success Criteria** (what must be TRUE):

  1. Las nueve pantallas de D-01 funcionan en dev contra la API real con sus estados (cargando, vacío, error con reintento, sin conexión) y los prototipos reemplazados ya no existen; un coordinador recorre carga → tablero → equivalencias → liquidación → cierre sin usar CLI.
  2. Compuerta del hito H1: el mes real se carga en dev desde la consola; pendientes, vencidos, entregados tarde y entregas por repartidor (liquidables, sin tarifa, no liquidables) cuadran con el reconteo independiente desde los Excel originales (diferencias=0, cifras en `verificacion.md`); volver a subir un archivo no duplica nada.
  3. «Cerrar mes» congela en una sola transacción la liquidación y el reporte IMILE del mes, con huella y corte a fin de mes en Bogotá; lo rechazan los DA pendientes o una importación en curso; después del cierre, el reporte y su .xlsx no cambian aunque se importe más.
  4. El workflow de usuarios (y cuenta IMILE) de prod existe, es idempotente y queda probado en dev; la guía de arranque en prod queda en `docs/runbooks/arranque-prod.md` con los pasos humanos (SMTP, redirecciones) explícitos.
  5. Playwright e2e, capturas de escritorio y móvil y Lighthouse de la consola en dev quedan en `verificacion.md`; R26 pasa a Complete.

**Plans**: 16/16 plans complete en 11 olas (cerrada en dev el 2026-12-07; evidencia en `.planning/phases/01.5-consola/verificacion.md`; gsd-verifier lo corre la sesión principal)

Plans:
**Wave 1**

- [x] 01.5-01-PLAN.md — (ola 1) lecturas para la consola: lista de importaciones, cuentas, municipios y grupos del panel calculados en la API
- [x] 01.5-02-PLAN.md — (ola 1) reconteo independiente desde los Excel IMILE (contar y comparar)

**Wave 2** *(blocked on Wave 1 completion)*

- [x] 01.5-03-PLAN.md — (ola 2) migración 0009, reporte IMILE al corte congelado con huella y cierre conjunto (servicio), ADR-018
- [x] 01.5-04-PLAN.md — (ola 2) marco de la consola, pruebas web, tablero resumen, diagnóstico, SelectorCuenta y Paginador

**Wave 3** *(blocked on Wave 2 completion)*

- [x] 01.5-05-PLAN.md — (ola 3) cierre de mes por HTTP: verificación previa, cierre, reporte y .xlsx; paridad con el reconteo
- [x] 01.5-06-PLAN.md — (ola 3) tablero completo (pendientes, vencimientos, tarde) y detalle de envío

**Wave 4** *(blocked on Wave 3 completion)*

- [x] 01.5-07-PLAN.md — (ola 4) carga de archivos idempotente, importaciones y hallazgos
- [x] 01.5-08-PLAN.md — (ola 4) migración 0010 (auth.users → app.usuarios), script de provisión y pantalla /clave

**Wave 5** *(blocked on Wave 4 completion)*

- [x] 01.5-09-PLAN.md — (ola 5) equivalencias y repartidores con tarifas
- [x] 01.5-10-PLAN.md — (ola 5) workflow de usuarios y cuenta IMILE, decisión de la guardia, ADR-019 y runbook de arranque en prod

**Wave 6** *(blocked on Wave 5 completion)*

- [x] 01.5-11-PLAN.md — (ola 6) pantallas de cierre de mes y de liquidación, ListaVerificacion

**Wave 7** *(blocked on Wave 6 completion)*

- [x] 01.5-12-PLAN.md — (ola 7) e2e de las nueve pantallas con estados y axe; borrar prototipos reemplazados

**Wave 8** *(blocked on Wave 7 completion)*

- [x] 01.5-13-PLAN.md — (ola 8) spec de la compuerta H1 (fuera de e2e:dev) y capturas con fixtures

**Wave 9** *(blocked on Wave 8 completion)*

- [x] 01.5-14-PLAN.md — (ola 9) verificación local, /simplify, /code-review y ciclo 1 en dev con 0009 y 0010

**Wave 10** *(blocked on Wave 9 completion)*

- [x] 01.5-15-PLAN.md — (ola 10) compuerta H1 en dev: mes real por la consola, diferencias=0 y cierre único de 2026-10 y 2026-11

**Wave 11** *(blocked on Wave 10 completion)*

- [x] 01.5-16-PLAN.md — (ola 11) verificacion.md, Lighthouse, workflow de usuarios en dev, R26 Complete, ciclo 2 y promoción

### Phase 2.1: Cuentas, contratos y reglas; usuarios y roles; RLS completa

**Hito**: H2 Núcleo operativo
**Goal**: LUCG administra desde la consola las cuentas (cuatro tipos), sus contratos versionados por vigencia con reglas validadas y sus usuarios con roles por permisos; cada usuario externo solo ve su cuenta (RLS completa probada)
**Depends on**: Phase 1.5
**Requirements**: R01, R02, R03 (R30 es de 2.3 y 2.4, R31 de 2.3 y R32 de 2.5; R33, viaje troncal, sin fase aún: se decide en discuss de 2.3)
**Success Criteria** (what must be TRUE):

  1. Roles, organización y estado salen de `app.usuarios` en cada petición; una baja se nota en la siguiente petición (D-01, D-15).
  2. Contratos sin traslape ni huecos, inmutables una vez vigentes; la `fecha_limite` usa el contrato de la fecha de llegada (D-07, D-08, D-09).
  3. Toda tabla de `app` tiene RLS y políticas (excepciones justificadas en la prueba), toda tabla futura queda obligada por `test_rls_completa.py`, y la matriz de dos cuentas pasa en CI y en dev (D-19, D-20).
  4. Compuerta D-22 en dev: cuenta DIRECTO con contrato, contrato futuro de IMILE, invitación de un coordinador y de un administrador de cuenta, y baja con rechazo en la siguiente petición; matriz RLS en verde; evidencia con Playwright y API en `verificacion.md`.
  5. R01, R02 y R03 pasan a Complete con referencia a `verificacion.md`.

**Plans**: 23/23 plans complete en 15 olas (cerrada en dev el 2026-12-08; evidencia en `.planning/phases/02.1-cuentas-contratos-y-reglas-usuarios-y-roles-rls-completa/verificacion.md`; ciclo 2, promoción y gsd-verifier los corre la sesión principal)

Plans:

- [x] 02.1-01-PLAN.md — migración 0011: catálogo de roles, sesión desde app.usuarios, RLS de catálogos (W1)
- [x] 02.1-23-PLAN.md — esquema estricto de reglas (ReglasContrato) y ADR-021 (W1)
- [x] 02.1-02-PLAN.md — principal_actual desde app.usuarios y fixtures de prueba ligadas a filas (W2)
- [x] 02.1-03-PLAN.md — matriz de permisos y requiere_permiso en los 10 routers (W3)
- [x] 02.1-05-PLAN.md — migración 0012 de contratos y pruebas con contratos versionados (W3)
- [x] 02.1-04-PLAN.md — prueba de RLS completa: estructural y matriz de dos cuentas (W4)
- [x] 02.1-06-PLAN.md — API de contratos versionados y auditoría en core (W4)
- [x] 02.1-08-PLAN.md — fecha_limite con el contrato de llegada; cuenta inactiva no importa (W4)
- [x] 02.1-07-PLAN.md — API de cuentas: alta, edición, desactivación y cláusula (W5)
- [x] 02.1-11-PLAN.md — migración 0013: repartidores, textos y aceptaciones legales; tipos de la base (W5)
- [x] 02.1-09-PLAN.md — API de usuarios: invitar, roles, baja y reactivación (W6)
- [x] 02.1-12-PLAN.md — vinculación y documentos del repartidor (W6)
- [x] 02.1-10-PLAN.md — administrador de cuenta gestiona su cuenta (W7)
- [x] 02.1-13-PLAN.md — consola: cliente, hooks y navegación por permisos (W8)
- [x] 02.1-17-PLAN.md — usuarios e2e de dos cuentas y rls-externos en dev (W8)
- [x] 02.1-22-PLAN.md — consola: Cuentas y ficha de cuenta (W9)
- [x] 02.1-16-PLAN.md — consola: repartidores con vinculación y documentos (W9)
- [x] 02.1-14-PLAN.md — consola: contratos de la cuenta (W10)
- [x] 02.1-15-PLAN.md — consola: usuarios internos y de cuenta (W11)
- [x] 02.1-18-PLAN.md — compuerta D-22 escrita y verificación local completa (W12)
- [x] 02.1-19-PLAN.md — comprobaciones en dev y ciclo 1 con migraciones 0011-0013 (W13)
- [x] 02.1-20-PLAN.md — compuerta D-22 en dev (W14, con checkpoint)
- [x] 02.1-21-PLAN.md — verificación, requisitos, ciclo 2 y promoción (W15)

### Phase 2.2: Máquina de estados completa y custodia; pruebas de toda transición

**Hito**: H2 Núcleo operativo
**Goal**: Máquina de estados completa y custodia por bulto: cada bulto tiene su estado y su custodio verificado, el envío se deriva por una tabla de agregación documentada, cada tipo de evento exige un permiso y toda transición queda probada
**Depends on**: Phase 2.1
**Requirements**: ninguno se cierra; endurece R12–R14 y prepara R31 y R4x (R42, R44). R30 es de 2.3 y 2.4, R31 de 2.3, R32 de 2.5; R33 se decide en discuss de 2.3
**Success Criteria** (what must be TRUE):

  1. Toda transición de la matriz se prueba en dos niveles: pura con el oráculo leído de `transiciones.md` y contra Postgres con los 7 roles y actores cruzados; cobertura de `app/modules/envios` ≥ 90 % (D-19).
  2. Proyección guardada = derivación por bulto y del envío agregado, en las pruebas de propiedades y en toda la base de dev (`comparar` con 0 distintos) (D-05, D-20).
  3. Custodio verificado contra el catálogo de bodegas (0014) y los repartidores activos, el actor es quien recibe, y la cadena de custodia se consulta por API y en la consola (D-11..D-14).
  4. Verificación en dev: envío sintético de dos bultos sembrado por el servicio (idempotente), cadena por API igual al detalle y Playwright `consola-custodia` en verde; evidencia en `verificacion.md` (D-20).
  5. La compuerta del hito H2 (recepción real con diferencias documentada en acta) es de 2.3, no de 2.2.

**Plans**: 15/15 plans complete en 9 olas (cerrada en dev el 2026-12-09; evidencia en `.planning/phases/02.2-m-quina-de-estados-completa-y-custodia-pruebas-de-toda-trans/verificacion.md`)

Plans:

- [x] 02.2-01-PLAN.md — tabla de agregación bultos → envío en el documento y en código con paridad; faltante (D-17); skill y glosario (W1)
- [x] 02.2-02-PLAN.md — migración 0014: catálogo app.bodegas con la principal APARTADO [BLOCKING schema local]; fábricas de actores (W1)
- [x] 02.2-03-PLAN.md — permisos por tipo de evento (PERMISO_EVENTO) y permisos.md con dos tablas (W1)
- [x] 02.2-04-PLAN.md — derivación por bulto (aplicar_envio, derivar_envio), errores nuevos, ADR-023 y exhaustiva pura (W2)
- [x] 02.2-05-PLAN.md — ola de fixtures en tests/envios: actores reales, bodega del catálogo y repartidor activo (W2)
- [x] 02.2-15-PLAN.md — ola de fixtures en liquidación, proyección protegida y migraciones 0007/0008 (W2)
- [x] 02.2-06-PLAN.md — conector IMILE con la bodega principal (D-15) y sus pruebas (W3)
- [x] 02.2-07-PLAN.md — registrar_evento por bulto con envío agregado; siniestro y corrección por bulto; reverso sin aplanar (W3)
- [x] 02.2-08-PLAN.md — permiso del actor, custodio verificado, responsable del faltante, idempotencia del conector (W4)
- [x] 02.2-09-PLAN.md — exhaustiva contra Postgres (21 orígenes × tipos × 7 roles y cruzadas de actor) y propiedad proyección = derivación por bulto (W5)
- [x] 02.2-10-PLAN.md — GET /envios/{id}/custodia (cadena derivada), detalle con la bodega principal en custodia legada y cliente regenerado (W5)
- [x] 02.2-11-PLAN.md — tarjeta «Cadena de custodia» en el detalle del envío de la consola (W6)
- [x] 02.2-12-PLAN.md — CLI de verificación en dev (sembrar/comparar) y e2e de la consola (W7)
- [x] 02.2-13-PLAN.md — ciclo 1 en dev con 0014 [BLOCKING schema dev] y verificación D-20 (W8)
- [x] 02.2-14-PLAN.md — verificación, roadmap, estado, ciclo 2 y promoción (W9)

### Phase 2.3: Relación de llegada, recepción por escaneo, acta, aceptación tácita, notificación

**Hito**: H2 Núcleo operativo
**Goal**: Una cuenta no IMILE anuncia su carga con una relación de llegada subida por archivo en la consola; la bodega la recibe por escaneo bulto a bulto (lector o celular) con daños, sobrantes y faltantes; al cerrar se emite un acta inmutable con huella, se notifica por correo con el PDF y, sin objeción en 24 horas desde el envío, queda aceptada tácitamente
**Depends on**: Phase 2.2
**Requirements**: R30 (por archivo), R31. R30 sigue Pending (captura rápida y etiqueta LUCG en 2.4, API y portal en 5.2); R31 Complete, endurecido en 2.3.1. R33 pasa a 5.4 (D-16)
**Success Criteria** (what must be TRUE):

  1. Una relación .xlsx/.csv se importa con reporte por fila (202 + worker, original en Storage privado, Idempotency-Key) y rechaza cuentas con conector IMILE (D-01..D-05).
  2. Cada lectura registra RECEPCION_ESCANEO por bulto al instante, sin duplicar; daños con foto y causa, sobrantes como renglón del acta y faltantes que siguen por recibir; la primera recepción fija `fecha_limite` (D-06..D-10, D-14).
  3. El acta (principal y complementarias) es inmutable con huella, tiene PDF, se notifica por correo con reintentos y se acepta tácitamente a las 24 h del envío o queda objetada por el coordinador (D-11..D-13).
  4. Cobertura ≥ 90 % en `app/modules/envios`, `app/modules/conectores/imile` y `app/modules/recepcion`; e2e local y dev en verde.
  5. Compuerta del hito H2: simulacro real en dev con bultos físicos, al menos un faltante, un sobrante y un daño, acta emitida, correo recibido y aceptación tácita; evidencia en `verificacion.md` y runbook de la primera recepción real en prod (D-15).

**Plans**: 21/21 plans complete en 12 olas (cerrada en dev el 2026-12-10; evidencia, cobertura D-01..D-16, ciclo 2 y promoción en `.planning/phases/02.3-relaci-n-de-llegada-recepci-n-por-escaneo-acta-aceptaci-n-t-/verificacion.md`). Compuerta del hito H2 cumplida en 2.3.

Plans:

- [x] 02.3-01-PLAN.md — migración 0015: relaciones, actas inmutables, notificaciones, buckets y definer [BLOCKING schema local] (W1)
- [x] 02.3-02-PLAN.md — RECEPCION_CERRADA desde GUIA_CREADA y `fecha_limite` en la primera recepción; nota de recepción (D-03, D-10) (W1)
- [x] 02.3-03-PLAN.md — permisos de relaciones y actas, ADR-024, ADR-025, glosario y R33 a 5.4 (D-16) (W1)
- [x] 02.3-04-PLAN.md — Storage genérico con URL firmada y adaptador de correo Resend/memoria (W1)
- [x] 02.3-05-PLAN.md — módulo recepcion: errores y plantilla de relación (TDD) (W1)
- [x] 02.3-07-PLAN.md — `usa_conector` único y correos de notificación de la cuenta (W2)
- [x] 02.3-08-PLAN.md — contenido canónico del acta y PDF con fpdf2 (TDD) (W2)
- [x] 02.3-09-PLAN.md — relación por archivo: servicio, endpoints y tarea del worker (W3)
- [x] 02.3-10-PLAN.md — notificación del acta: destinatarios, envío, reintentos y plazo de 24 h (W3)
- [x] 02.3-11-PLAN.md — recepción por escaneo: lecturas, daños, sobrantes, fotos y deshacer (W4)
- [x] 02.3-12-PLAN.md — acta congelada, complementarias, RECEPCION_CERRADA, aceptación tácita y objeción (W5)
- [x] 02.3-13-PLAN.md — endpoints de actas, worker del acta y del correo, periódicos y CLI con reloj inyectado (W6)
- [x] 02.3-14-PLAN.md — consola: cliente regenerado, hooks, índice por permisos y correos de cuenta (W7)
- [x] 02.3-15-PLAN.md — consola: Relaciones, detalle y Recepción (W8)
- [x] 02.3-16-PLAN.md — consola: Actas y detalle del acta (W8)
- [x] 02.3-17-PLAN.md — sección Recepción en el menú y e2e del flujo completo (W9)
- [x] 02.3-06-PLAN.md — paso humano previo: cuenta de Resend, clave y direcciones de dev en el llavero (W9)
- [x] 02.3-18-PLAN.md — correo real de dev, ciclo 1 con 0015 [BLOCKING schema dev] y runbook de primera recepción (W10)
- [x] 02.3-19-PLAN.md — compuerta H2: simulacro físico en dev (checkpoint humano único de la fase) (W11)
- [x] 02.3-20-PLAN.md — verificación, requisitos, estado, ejecutor a sonnet, ciclo 2 y promoción (W12)
- [x] 02.3-21-PLAN.md — consola: lector de cámara (zxing-wasm 1.3.5) con paridad con la PWA (W1)

### Phase 02.3.1: Identificación de bultos en la recepción: códigos repetidos por cuenta (ME-06), lectura por referencia con bultos de código propio (ME-01) y fecha límite con la hora del servidor (ME-03) (INSERTED)

**Hito**: H2 Núcleo operativo
**Goal:** Antes de la primera recepción real en prod, que la lectura identifique sin ambigüedad el bulto: códigos de bulto que se repiten entre relaciones de la misma cuenta se resuelven contra las relaciones abiertas (ME-06); si los bultos tienen código propio, leer la referencia del envío no recibe ninguno y pide el rótulo de la caja (ME-01); la fecha límite y el contrato se calculan con la hora del servidor, y la del dispositivo se conserva como dato (ME-03, regla 7). Origen: revisión de código de 2.3 (`02.3-REVIEW.md`), decisión del desarrollador del 2026-12-10.
**Requirements**: R31 (endurecimiento)
**Depends on:** Phase 2.3
**Plans:** 7/7 plans complete

Plans:

- [x] 02.3.1-01-PLAN.md — migración 0018: códigos de bulto únicos por envío [BLOCKING schema local] y servicio de envíos (D-01) (W1)
- [x] 02.3.1-02-PLAN.md — ADR-026, enmienda de ADR-024, nota de recepción y runbook de la primera recepción (D-04) (W1)
- [x] 02.3.1-03-PLAN.md — plantilla: CODIGO_EN_OTRA_FILA y códigos repetidos entre relaciones (D-01, D-02) (W2)
- [x] 02.3.1-04-PLAN.md — fecha límite y contrato con la hora del servidor en RECEPCION_ESCANEO (D-06) (W3)
- [x] 02.3.1-05-PLAN.md — recepción: identificación por relación con la sesión primero y LEER_CODIGO_BULTO (D-03, D-05) (W4)
- [x] 02.3.1-06-PLAN.md — consola: cliente regenerado, LEER_CODIGO_BULTO, AMBIGUO con relación, motivos y e2e (D-02, D-03, D-05) (W5)
- [x] 02.3.1-07-PLAN.md — suite desde cero, ciclo 1 con 0018 [BLOCKING schema dev], verificación, ciclo 2 y promoción (W6)

### Phase 2.4: Captura rápida, etiqueta LUCG e impresión

**Hito**: H2 Núcleo operativo
**Goal**: Un envío se crea sin archivo desde la consola por dos puertas de un mismo servicio (sobrante convertido en envío dentro de la sesión de recepción y formulario «Nuevo envío» con relación de captura), con eventos existentes de la matriz; cada bulto sin código propio (y a pedido, uno con rótulo genérico de una cuenta sin conector) recibe una etiqueta LUCG `guía-posición` derivada que el escáner y el resolvedor identifican siempre como bulto único, impresa en PDF 100×50 mm con Code128 y QR y auditada; nunca para aliados con conector (IMILE)
**Depends on**: Phase 2.3.1
**Requirements**: R30 (parte 2.4: captura rápida y etiqueta LUCG; API y portal siguen en 5.2). R31 sin cambio de estado (el acta muestra el sobrante capturado con su guía); R01 y R03 Complete (remitente de OCASIONAL; bodega en `envios.crear`)
**Success Criteria** (what must be TRUE):

  1. «Nuevo envío» crea el envío en la relación de captura de la cuenta; con «la caja está aquí» queda RECIBIDO_BODEGA con `fecha_limite` del servidor, sin ella GUIA_CREADA y se recibe después leyendo su etiqueta (D-01, D-03, D-05).
  2. Un sobrante se convierte en envío recibido dentro de la sesión; en el acta sigue siendo sobrante, ahora con su guía LUCG; lo anunciado no cambia (D-02).
  3. Los datos se validan con las mismas reglas que la plantilla; referencia opcional; OCASIONAL exige remitente; cuentas con conector rechazadas (D-01, D-04).
  4. La etiqueta `LUCG#########-NN` se resuelve sin guardar nada en la recepción (antes que cualquier otro código, sin AMBIGUO) y en el resolvedor; nunca para IMILE (D-06, D-07, D-08).
  5. El PDF 100×50 mm lleva Code128 y QR legibles por zxing, teléfono enmascarado y operador responsable; la impresión queda auditada e idempotente; SERVICIO_PROPIO diseñada e inactiva (D-07, D-09).
  6. Cobertura ≥ 90 % en `envios`, `recepcion` y `etiquetas`; e2e local y dev en verde; compuerta D-10 en dev con PDF leído por zxing y acta con diferencias; impresión física y primera recepción real en runbook sin bloquear.

**Plans**: 13/13 plans complete en 10 olas (cerrada en dev el 2026-12-11; evidencia, cobertura D-01..D-10, revisión y verificación en `.planning/phases/02.4-captura-r-pida-etiqueta-lucg-e-impresi-n/verificacion.md`; ciclo 2 y promoción en el plan 13)

Plans:

- [x] 02.4-01-PLAN.md — migración 0019: relación de captura, anunciado, sobrante con envío, guía-posición única y auditoría de impresión [BLOCKING schema local] (W1)
- [x] 02.4-02-PLAN.md — permisos (bodega en envios.crear, envios.capturar, etiquetas.imprimir), ADR-027, enmienda de ADR-026, transiciones y glosario (W1)
- [x] 02.4-03-PLAN.md — módulo etiquetas puro: código derivado, PDF 100×50 con Code128 y QR y lector zxing, sin base (W1)
- [x] 02.4-04-PLAN.md — envíos: remitente y nivel «etiqueta» en resolver_referencia (W2)
- [x] 02.4-08-PLAN.md — servicio y endpoint de impresión: selección D-08, rechazo IMILE, auditoría e idempotencia (W2)
- [x] 02.4-05-PLAN.md — plantilla compartida (validar_datos, CODIGO_RESERVADO, remitente) y etiqueta primero en la recepción (W3)
- [x] 02.4-06-PLAN.md — servicio de captura: «Nuevo envío» con relación de captura y sobrante con envío (W4)
- [x] 02.4-07-PLAN.md — acta con sobrante capturado, huella estable y cierre de la relación de captura; endpoints de captura; cobertura en CI (W5)
- [x] 02.4-09-PLAN.md — consola: cliente regenerado, impresión de etiquetas en envío y relación, relación de captura visible (W6)
- [x] 02.4-10-PLAN.md — consola: «Nuevo envío», crear envío desde sobrante y etiquetar a pedido (W7)
- [x] 02.4-11-PLAN.md — e2e de captura, herramienta de la compuerta D-10 y runbook de impresión física (W8)
- [x] 02.4-12-PLAN.md — suite desde cero, ciclo 1 con 0019 [BLOCKING schema dev] y compuerta D-10 en dev (W9)
- [x] 02.4-13-PLAN.md — verificación D-01..D-10, requisitos, estado, ejecutor a sonnet, ciclo 2 y promoción (W10)

### Phase 2.5: Clasificación, inventario físico vs lógico, bloqueos

**Hito**: H2 Núcleo operativo
**Goal**: La bodega clasifica cada bulto por zona confirmando la propuesta por municipio (IMILE incluido, sin reetiquetar), retiene y libera con motivo del catálogo (con zona al liberar), y cuenta su inventario por escaneo contra lo que la plataforma dice que está ahí, con reporte congelado con huella y PDF; sin estados ni tipos de evento nuevos (ADR-028)
**Depends on**: Phase 2.4
**Requirements**: R32 (R30 sigue en 5.2; R31 y R01–R03 Complete; R33 en 5.4)
**Success Criteria** (what must be TRUE):

  1. Escanear un bulto en «Clasificar» propone la zona del municipio (o la del envío); confirmarla registra CLASIFICADO por bulto con la zona en el payload y en la proyección protegida; CON_DIFERENCIA exige confirmación; AMBIGUO nunca adivina y ofrece etiqueta LUCG solo sin conector (D-01..D-05).
  2. La zona se corrige solo con CORRECCION del coordinador; todo DISPONIBLE_ASIGNACION tiene zona; re-derivar da la misma proyección (D-06, D-17).
  3. Retener el envío registra un BLOQUEADO por bulto que la matriz admite, con motivo del catálogo, observación con OTRO y foto opcional; desbloquear (solo coordinador) pide observación y zona si falta; la vista de retenidos muestra motivo, quién, desde y días (D-14..D-18).
  4. Un conteo por escaneo (total, por cuenta o por zona) no registra eventos; al cerrarlo (coordinador) se congela con huella y PDF el reporte de presentes, no encontrados, fuera de inventario, no identificados, movidos y fuera del filtro; un no encontrado se retiene como NO_UBICADO (D-07..D-13).
  5. Cobertura ≥ 90 % en `envios`, `bodega` e `inventario`; e2e local y dev en verde; compuerta D-19 en dev; la recepción real con diferencias en prod (compuerta de H2) queda en el runbook sin bloquear la fase.

**Plans**: 17/17 plans complete en 12 olas (cerrada en dev el 2026-12-11; evidencia, cobertura D-01..D-19, revisión y verificación en `.planning/phases/02.5-clasificaci-n-inventario-f-sico-vs-l-gico-bloqueos/verificacion.md`; ciclo 2 y promoción en el plan 17)

Plans:

- [x] 02.5-01-PLAN.md — ADR-028, notas de dominio y permisos inventario.contar / inventario.cerrar (W1)
- [x] 02.5-02-PLAN.md — ola 0: payloads de bodega en las pruebas, fixtures y carpetas de bodega e inventario (W1)
- [x] 02.5-03-PLAN.md — identificar_bulto en el resolvedor e idempotente público en app/core (W1)
- [x] 02.5-04-PLAN.md — migración 0020: NO_UBICADO, zona protegida, conteo de inventario, RLS [BLOCKING schema local]; dominio_check (W2)
- [x] 02.5-05-PLAN.md — TDD: zona en la derivación y conjuntos de inventario derivados de la matriz (W2)
- [x] 02.5-06-PLAN.md — servicio: payloads de bodega, invariante de zona, zona en el detalle y en comparar (W3)
- [x] 02.5-07-PLAN.md — módulo bodega: clasificación por zona y catálogos (W4)
- [x] 02.5-08-PLAN.md — bodega: retener, desbloquear, corregir zona, foto y retenidos (W5)
- [x] 02.5-09-PLAN.md — módulo inventario: abrir, leer sin eventos, anular y listar conteos (W5)
- [x] 02.5-10-PLAN.md — inventario: reporte al cierre, congelado con huella, PDF; umbrales de cobertura (W6)
- [x] 02.5-11-PLAN.md — consola: cliente, hooks, textos, componentes compartidos y diálogos de bodega (W7)
- [x] 02.5-12-PLAN.md — consola: Clasificar, Retenidos y acciones en el detalle del envío (W8)
- [x] 02.5-13-PLAN.md — consola: Inventario (conteos, sesión y reporte) (W8)
- [x] 02.5-14-PLAN.md — menú «Bodega», e2e local/dev y proyecto de la compuerta (W9)
- [x] 02.5-15-PLAN.md — herramienta de la compuerta D-19 y runbook §10 (W10)
- [x] 02.5-16-PLAN.md — suite desde cero, ciclo 1 con 0020 [BLOCKING schema dev], comparar y compuerta D-19 en dev (W11)
- [x] 02.5-17-PLAN.md — verificación D-01..D-19, R32 Complete, estado, ejecutor a sonnet, ciclo 2 y promoción (W12)

### Phase 3.1: Hojas de ruta, vehículos (R34), asignación por escaneo, confirmación de recepción, transferencias

**Hito**: H3 Rutas y app del repartidor
**Goal**: Coordinador y bodega arman la hoja de ruta de cada repartidor por fecha con un vehículo legalmente apto (SOAT, RTM, licencia y categoría), asignan por escaneo con avisos que no bloquean, y el repartidor confirma en su teléfono, con red, la recepción bulto por bulto y recibe transferencias de otro repartidor; el historial conserva hoja y vehículo; sin estados ni tipos de evento nuevos (ADR-029)
**Depends on**: Phase 2.5
**Requirements**: R34 (todo salvo el regreso del vehículo, que cierra 3.4), R40
**Success Criteria** (what must be TRUE):

  1. Hay un catálogo de vehículos (placa única, tipo, capacidad, propietario, SOAT, RTM, conductores autorizados y vehículo por defecto) y se descarga la relación de vehículos en XLSX (R34, D-14, D-18).
  2. Una hoja por repartidor y fecha; la API rechaza crearla o sacarla con un vehículo con SOAT o RTM vencido o sin fecha, conductor no autorizado o licencia ausente, vencida o de categoría insuficiente, con el motivo legal (D-05, D-15, D-16).
  3. Coordinador y bodega asignan escaneando cada bulto; zona fuera, sin zona, vencido, vence hoy, capacidad y otra hoja son avisos que no bloquean; mover y desasignar dejan eventos; no existe asignación por lista ni rechazo (D-04, D-07..D-13).
  4. El repartidor ingresa al driver, ve «Mi hoja de hoy», confirma la recepción bulto por bulto y recibe transferencias de otro repartidor, todo con red e idempotente (D-01..D-03, regla 4).
  5. La hoja vigente se deriva en la proyección y la re-derivación coincide (comparar con 0 distintos en dev); la salida queda registrada con responsable y el vehículo viaja en los eventos (regla 3, D-06, D-17).
  6. Compuerta 3.1 en dev de punta a punta con dos repartidores (scripts/compuerta-3-1.sh).

**Plans**: 20/20 plans complete en 14 olas (cerrada en dev el 2026-12-12; evidencia, cobertura D-01..D-18, revisión y verificación en `.planning/phases/03.1-hojas-de-ruta-veh-culos-r34-asignaci-n-por-escaneo-confirmac/verificacion.md`; ciclo 2 y promoción en el plan 20)

Plans:

- [x] 03.1-01-PLAN.md — (ola 1) ADR-029 (reglas de rutas por origen), notas de dominio y permisos de rutas
- [x] 03.1-02-PLAN.md — (ola 1) driver: apagar() de la cámara, useEscaner, sesión del repartidor y NetworkOnly de mi hoja
- [x] 03.1-03-PLAN.md — (ola 2) migración 0021: catálogos, vehículos, conductores, hojas, bultos.hoja_ruta_id [BLOCKING schema local]
- [x] 03.1-04-PLAN.md — (ola 3) envios: hoja vigente en derivación, proyección, comparar y detalle del envío
- [x] 03.1-05-PLAN.md — (ola 3) aptitud pura, categoría de licencia y municipios, fábricas de rutas
- [x] 03.1-06-PLAN.md — (ola 4) payloads con hoja por origen en exhaustivas, cli_custodia sembrar y ayudas de pruebas
- [x] 03.1-07-PLAN.md — (ola 5) _validar_rutas por origen en el servicio de eventos y lista cerrada de expectativas
- [x] 03.1-08-PLAN.md — (ola 4) módulo vehiculos: catálogo, conductores y relación XLSX
- [x] 03.1-09-PLAN.md — (ola 6) módulo hojas_ruta: crear, cambiar vehículo, salida, listar y detalle
- [x] 03.1-10-PLAN.md — (ola 7) asignación por escaneo: lectura con avisos, asignar, desasignar, mover, concurrencia
- [x] 03.1-11-PLAN.md — (ola 7) API del repartidor: mi hoja, recepción y transferencia
- [x] 03.1-12-PLAN.md — (ola 8) superficie de permisos, cliente generado y hooks de la consola
- [x] 03.1-13-PLAN.md — (ola 9) consola: vehículos, ficha del repartidor y hoja vigente en el envío
- [x] 03.1-14-PLAN.md — (ola 9) consola: hojas de ruta y diálogos
- [x] 03.1-15-PLAN.md — (ola 9) driver: «Mi hoja», recepción, transferencia y router único
- [x] 03.1-16-PLAN.md — (ola 10) consola: detalle de la hoja con asignación por escaneo y sección Rutas del menú
- [x] 03.1-17-PLAN.md — (ola 11) e2e local de consola y driver, segundo repartidor de e2e sembrado en CI
- [x] 03.1-18-PLAN.md — (ola 12) herramienta de la compuerta 3.1, repartidores del simulacro y runbook de la primera hoja real
- [x] 03.1-19-PLAN.md — (ola 13) suite desde cero, ciclo 1 con la 0021 en dev [BLOCKING schema dev] y compuerta
- [x] 03.1-20-PLAN.md — (ola 14) trazabilidad, requisitos, ejecutor a sonnet, ciclo 2 y promoción a prod

### Phase 3.2: PWA base

**Hito**: H3 Rutas y app del repartidor
**Goal**: El repartidor instala la app (obligatorio en iPhone), registra un único teléfono activo con su autorización, baja su ruta del día con lo necesario para navegar, llamar y escribir por WhatsApp, y recibe sus bultos por escaneo sin señal en una cola local que sube sola, sin duplicados, en lotes idempotentes; el coordinador ve y revoca el teléfono desde la consola (ADR-030)
**Depends on**: Phase 3.1
**Requirements**: R41, R43 (parte del repartidor; conflictos y bandeja del coordinador en 3.5)
**Success Criteria** (what must be TRUE):

  1. Un repartidor tiene a lo sumo un teléfono activo; registrar otro reemplaza el anterior y el coordinador puede revocarlo con motivo; el revocado sube su cola y no encola nada nuevo (D-01, D-02).
  2. La app se instala en Android (recomendado) e iPhone (obligatorio antes del ingreso) y no pide ingreso diario ni se cae sin red con el token vencido (D-03, D-18).
  3. La ruta del día se descarga con paradas agrupadas por municipio y zona, «Cómo llegar», «Llamar» y «WhatsApp», se reemplaza con aviso de cambios y se borra al terminar el día sin perder pendientes (D-06..D-11).
  4. La recepción por escaneo funciona sin señal, sube por `POST /sync/eventos` en lotes idempotentes sin duplicados, conserva la hora del teléfono (anotada si es absurda) y muestra al repartidor lo que no se pudo subir (D-12..D-17).
  5. Compuerta sin red en Playwright con Chromium y WebKit en local y en dev; los teléfonos reales son verificación manual que no bloquea (D-19).

**Plans**: 21/21 plans complete en 15 olas (cerrada en dev el 2026-12-16; evidencia, cobertura D-01..D-21, ciclo 2 y promoción en `.planning/phases/03.2-pwa-base/verificacion.md`)

Plans:

- [x] 03.2-01-PLAN.md — (ola 1) verificación de session_id (A1), ADR-030, glosario, legal y permisos nuevos
- [x] 03.2-02-PLAN.md — (ola 1) lista guiada de 3.2 en dev y retiro del prototipo del driver (código, e2e y acta)
- [x] 03.2-03-PLAN.md — (ola 2) migración 0022 dispositivos_repartidor con RLS y transiciones [BLOCKING schema local]
- [x] 03.2-04-PLAN.md — (ola 3) anotaciones del servidor en registrar_evento, consultas que excluyen conflictos por su clave, session_id en Principal y casos de lectura compartidos
- [x] 03.2-05-PLAN.md — (ola 4) contacto (teléfono, WhatsApp, mapa) e instantánea de la ruta con mapa de lecturas
- [x] 03.2-06-PLAN.md — (ola 4) módulo dispositivos: registro, autorización, revocación y dependencias
- [x] 03.2-07-PLAN.md — (ola 5) teléfono activo en /hojas-ruta/mia* y GET /hojas-ruta/mia/descarga
- [x] 03.2-08-PLAN.md — (ola 6) POST /sync/eventos: lotes idempotentes, custodia, hora y revocado
- [x] 03.2-09-PLAN.md — (ola 7) cliente regenerado y consultas de teléfonos en la consola
- [x] 03.2-10-PLAN.md — (ola 8) consola: teléfono y revocación en Repartidores; marcas en el historial del envío
- [x] 03.2-11-PLAN.md — (ola 8) driver: Dexie v3, recepción encolada, ruta descargada y lecturas sin red
- [x] 03.2-12-PLAN.md — (ola 9) driver: sincronización robusta, estado del teléfono, disparadores y contadores
- [x] 03.2-13-PLAN.md — (ola 10) driver: instalación guiada, registro del teléfono con autorización y revocado
- [x] 03.2-14-PLAN.md — (ola 10) driver: paradas con navegación, llamada y WhatsApp; no subidos; salir seguro
- [x] 03.2-15-PLAN.md — (ola 10) retiro del módulo prueba_campo de la API y skill pwa-offline al día
- [x] 03.2-16-PLAN.md — (ola 11) «Mi hoja» local primero con escaneo sin red y avisos
- [x] 03.2-17-PLAN.md — (ola 12) e2e: repartidores por proyecto, WebKit, sesión con teléfono registrado
- [x] 03.2-18-PLAN.md — (ola 13) compuerta sin red (driver-sin-red.spec.ts) en Chromium y WebKit
- [x] 03.2-19-PLAN.md — (ola 14) suite desde cero, ciclo 1 en dev con la 0022 y compuerta en dev
- [x] 03.2-20-PLAN.md — (ola 15) trazabilidad, requisitos, ciclo 2 y promoción a prod
- [x] 03.2-21-PLAN.md — (ola 2) driver: sesión sin red, cabecera X-Dispositivo-Id y API fuera de Cache Storage (separado del plan 02)

### Phase 3.3: Entrega

**Hito**: H3 Rutas y app del repartidor
**Goal**: El repartidor inicia su ruta después de la salida de bodega y registra sin señal cada entrega completa o parcial con el receptor permitido, documento digitado, fotos con marca de agua, firma cuando el contrato la exige, coordenadas y recaudo en efectivo igual al monto; las evidencias suben a Storage privado después de su evento, sin pérdidas ni duplicados, y la consola muestra la prueba de entrega y el recaudo en poder por hoja (ADR-031, ADR-032)
**Depends on**: Phase 3.2
**Requirements**: R42, R45
**Success Criteria** (what must be TRUE):

  1. «Iniciar ruta» solo funciona con la salida registrada (hoja EN_CURSO) y deja cada bulto en ruta por el repartidor que lo tiene; una recarga agrega solo los nuevos (D-01, D-02, D-22).
  2. La entrega es atómica por envío, por bultos (parcial → ENTREGADO_PARCIAL → ENTREGADO), con receptor del contrato, documento digitado nunca expuesto fuera de su vista enmascarada, evidencias exigidas, coordenadas que nunca bloquean y recaudo igual al monto (D-03..D-16, D-19, D-23).
  3. Fotos y firma suben verificadas por sha256 solo después de su evento y el teléfono las borra con la confirmación del servidor (D-08, D-11, D-20, R45).
  4. Una entrega propia confirmada luego por IMILE cuenta una sola vez y la re-derivación de dev queda igual; los consumidores usan la hora efectiva (D-17, D-21).
  5. Compuerta de entrega sin red en Playwright con Chromium y WebKit en local y en dev; cámara y GPS en teléfonos reales son verificación manual no bloqueante (compuerta H3 en 3.5).

**Plans**: 20/20 plans complete en 14 olas (cerrada en dev el 2026-12-17; evidencia, cobertura D-01..D-25, ciclo 2 y promoción en `.planning/phases/03.3-entrega/verificacion.md`)

Plans:

- [x] 03.3-01-PLAN.md — (ola 1) ADR-031 y ADR-032, transiciones, glosario, skills y permisos entregas.ver y recaudo.ver
- [x] 03.3-02-PLAN.md — (ola 1) migración 0023 app.hora_efectiva con su par de Python [BLOCKING schema local]
- [x] 03.3-03-PLAN.md — (ola 1) driver: seq persistente, rechazados vistos y persistente conservado (D-18, IN-03, IN-04)
- [x] 03.3-04-PLAN.md — (ola 2) consumidores con hora efectiva y guardiana de hora_dispositivo
- [x] 03.3-05-PLAN.md — (ola 2) marca entregado_por_lucg y entrega confirmada por IMILE en la derivación (D-21)
- [x] 03.3-06-PLAN.md — (ola 2) migración 0024 evidencias_entrega con RLS y trigger [BLOCKING schema local]
- [x] 03.3-07-PLAN.md — (ola 3) validaciones en ruta: salida, custodia del actor e INTENTO_PARCIAL sin bulto
- [x] 03.3-08-PLAN.md — (ola 4) módulo entregas (contratos, errores), sync/comun.py e ítem RUTA_INICIADA
- [x] 03.3-09-PLAN.md — (ola 5) ítem ENTREGA: receptor, evidencias declaradas, recaudo e integración D-21
- [x] 03.3-10-PLAN.md — (ola 6) POST /evidencias/{id} y GET /envios/{id}/entregas
- [x] 03.3-11-PLAN.md — (ola 6) documento fuera de toda salida; reglas de entrega y recaudo en la descarga
- [x] 03.3-12-PLAN.md — (ola 7) recaudo en poder por hoja
- [x] 03.3-13-PLAN.md — (ola 8) cliente regenerado; consola: prueba de entrega y recaudo en poder
- [x] 03.3-14-PLAN.md — (ola 9) driver: Dexie v4, GPS de una lectura, iniciar ruta y entrega en la cola
- [x] 03.3-15-PLAN.md — (ola 10) driver: subida de evidencias y ciclo de sincronización
- [x] 03.3-16-PLAN.md — (ola 10) driver: pantalla de entrega con guía de fotos, firma y recaudo
- [x] 03.3-17-PLAN.md — (ola 11) driver: «Iniciar ruta», parada, estados y motivos de rechazo
- [x] 03.3-18-PLAN.md — (ola 12) e2e: repartidores 5 y 6 y compuerta de entrega sin red en Chromium y WebKit
- [x] 03.3-19-PLAN.md — (ola 13) suite desde cero, ciclo 1 en dev con 0023 y 0024 y compuerta en dev
- [x] 03.3-20-PLAN.md — (ola 14) trazabilidad, requisitos, ciclo 2 y promoción a prod

### Phase 3.4: Novedades, política de intentos, cierre de ruta, FALTANTE

**Hito**: H3 Rutas y app del repartidor
**Goal**: El repartidor registra sin señal por qué no entregó (causa del catálogo, fotos y nota según la causa, ubicación que nunca bloquea, fecha acordada opcional); la API aplica la política de intentos del contrato (máximo y ventana en días Bogotá, intento extra con motivo); bodega y coordinador cierran la hoja desde la consola con retorno por escaneo, FALTANTE confirmado, legalización del recaudo y regreso del vehículo que la deja CERRADA (ADR-033)
**Depends on**: Phase 3.3
**Requirements**: R34, R43 (parcial: tipos NOVEDAD y REPROGRAMADO en la cola; la compuerta con teléfonos sigue en 3.5), R44
**Success Criteria** (what must be TRUE):

  1. La novedad sin red registra un INTENTO_FALLIDO por bulto con la causa, la evidencia que exige la causa y la ubicación que nunca bloquea; sube una vez y el repartidor puede entregar en una segunda visita (D-01..D-03, D-17).
  2. La política de intentos del contrato cuenta días Bogotá y la ventana; un envío agotado no se asigna (INTENTOS_AGOTADOS) hasta que el coordinador autoriza un intento extra con motivo; la fecha acordada lo reprograma (D-04..D-08).
  3. El cierre en la consola retorna por escaneo con decisión automática, confirma FALTANTE con observación, legaliza el recaudo por envío y registra el regreso del vehículo con responsable y km; la hoja queda CERRADA y nada sube después sin rechazo (D-09..D-14, D-16, R34).
  4. El coordinador ve la lista de novedades con intentos, ventana, fecha acordada y la evidencia en el envío; la cuenta y bodega solo ven la causa (D-15, Hallazgo 5).
  5. Compuertas en Playwright: novedad sin red en Chromium y WebKit y cierre de ruta en la consola, en local y en dev; re-derivación de dev igual; cámara y GPS en teléfonos reales son verificación manual no bloqueante (compuerta H3 en 3.5).

**Plans**: 20/20 plans complete en 10 olas (cerrada en dev el 2026-12-18; evidencia, cobertura D-01..D-20, ciclo 2 y promoción en `.planning/phases/03.4-novedades-pol-tica-de-intentos-cierre-de-ruta-faltante/verificacion.md`)

Plans:

- [x] 03.4-01-PLAN.md — (ola 1) ADR-033, enmiendas de ADR-029 §2 y ADR-030 §3, glosario, skills y permisos del cierre y de novedades
- [x] 03.4-02-PLAN.md — (ola 1) matriz: filas de FALTANTE, autobucle de CON_NOVEDAD, NOVEDAD_DECISION sin cambio y RETORNO_BODEGA limpia la hoja
- [x] 03.4-03-PLAN.md — (ola 1) migraciones 0025 (evidencia por causa), 0026 (regreso y CERRADA) y 0027 (pendientes del teléfono) [BLOCKING schema local]
- [x] 03.4-04-PLAN.md — (ola 1, tdd) política de intentos pura y sus lectores
- [x] 03.4-05-PLAN.md — (ola 2) validaciones en ruta: novedad, reprogramado, asignar agotado, FALTANTE y decisiones
- [x] 03.4-06-PLAN.md — (ola 3) causas e intentos en la ruta descargada; lectura de asignación INTENTOS_AGOTADOS
- [x] 03.4-07-PLAN.md — (ola 2) cabecera X-Cola-Restante y hojas sin cerrar
- [x] 03.4-08-PLAN.md — (ola 3) módulo novedades: ítems NOVEDAD y REPROGRAMADO en /sync/eventos; HOJA_CERRADA por bulto también en la ENTREGA
- [x] 03.4-09-PLAN.md — (ola 3) resumen del cierre, retorno por escaneo con reintentar automático y FALTANTE
- [x] 03.4-10-PLAN.md — (ola 4) legalización del recaudo y regreso del vehículo (CERRADA)
- [x] 03.4-11-PLAN.md — (ola 4) API de la lista de novedades y decisiones del coordinador; umbral de cobertura de novedades
- [x] 03.4-12-PLAN.md — (ola 4) prueba de la novedad solo con entregas.ver
- [x] 03.4-13-PLAN.md — (ola 5) cliente regenerado y consultas de la consola
- [x] 03.4-14-PLAN.md — (ola 6) driver: estados de novedad, X-Cola-Restante y novedad en la cola
- [x] 03.4-15-PLAN.md — (ola 7) driver: pantalla de novedad, parada con reintento e intentos; IN-02 e IN-04
- [x] 03.4-16-PLAN.md — (ola 6) consola: cierre de ruta, INTENTOS_AGOTADOS y hojas sin cerrar
- [x] 03.4-17-PLAN.md — (ola 6) consola: lista de novedades con decisiones y prueba de la novedad
- [x] 03.4-18-PLAN.md — (ola 8) e2e: repartidores 7..11 y compuerta de novedad sin red en Chromium y WebKit
- [x] 03.4-19-PLAN.md — (ola 9) e2e: compuerta del cierre de ruta en la consola
- [x] 03.4-20-PLAN.md — (ola 10) suite desde cero, ciclo 1 en dev con 0025..0027, compuertas en dev, trazabilidad, ciclo 2 y promover-prod

### Phase 3.5: Sincronización idempotente, conflictos, bandeja del coordinador

**Hito**: H3 Rutas y app del repartidor
**Goal**: Los rechazos de negocio de la cola del repartidor quedan como conflictos en el servidor (no son eventos); el coordinador los ve en la bandeja «Conflictos» de la consola y los aplica (solo entregas, por CORRECCION) o los descarta, con motivo; las fotos del rechazado suben ligadas al conflicto y el teléfono dice «El coordinador lo revisa»; la compuerta H3 con teléfonos reales (Android e iPhone) prueba la ruta completa sin señal sin pérdidas (ADR-034)
**Depends on**: Phase 3.4
**Requirements**: R43 (cierra), R34, R40, R41, R42, R44, R45 (prueba en teléfonos reales: compuerta H3)
**Success Criteria** (what must be TRUE):

  1. Un rechazo de negocio de `POST /sync/eventos` deja un conflicto por ítem con el payload completo y el documento protegido; reenviar no duplica; los técnicos van a Sentry; el contrato del lote solo gana un campo aditivo (D-01..D-03, D-07).
  2. El coordinador ve «Conflictos» con contador, y «N conflictos» en la hoja y el envío; aplica una entrega (CORRECCION por bulto con prueba completa, hora del teléfono, marca de entrega propia y recaudo en poder en la hoja CERRADA) o descarta, con motivo, una sola vez (D-04..D-08).
  3. Las fotos del ítem rechazado suben ligadas al conflicto y el repartidor ve «El coordinador lo revisa» (D-09, D-10).
  4. La fecha acordada se limita con `reprogramar_hasta` de la API en el teléfono y en la consola (D-15); IN-05 corregido.
  5. Compuerta e2e sin red del conflicto en Chromium y WebKit (local) y Chromium (dev); compuerta H3 con un Android 14+ y un iPhone reales en dev: ruta completa sin señal, 0 pérdidas, 0 duplicados, conflicto provocado aplicado desde la bandeja; bloquea el cierre y la promoción (D-11..D-14).

**Plans**: 23 plans en 14 olas (ejecutor en opus durante la fase crítica; 22 y 23 de cierre de brecha). Compuerta H3 aprobada con teléfonos emulados (decisión del 2026-12-22); lo de teléfono real queda en 03.5-HUMAN-UAT.md, pending

Plans:

- [x] 03.5-01-PLAN.md — (ola 1) ADR-034, enmiendas de ADR-030/031/032, glosario, skills y permisos de la bandeja
- [x] 03.5-02-PLAN.md — (ola 1) migración 0028: app.conflictos_sync y evidencias ligadas al conflicto [BLOCKING schema local]
- [x] 03.5-03-PLAN.md — (ola 1, tdd) clasificación de rechazos negocio/técnico con guardia por ast
- [x] 03.5-04-PLAN.md — (ola 2, tras la 0028) reprogramar_hasta en la API: ruta descargada y Novedades (D-15)
- [x] 03.5-05-PLAN.md — (ola 2, tras la 0028) lectores de entrega y marca de entrega propia para la CORRECCION de conflicto
- [x] 03.5-06-PLAN.md — (ola 2) registro idempotente del conflicto y evidencias declaradas contra él
- [x] 03.5-07-PLAN.md — (ola 3) gancho en /sync/eventos, campo aditivo conflicto y Sentry para técnicos
- [x] 03.5-08-PLAN.md — (ola 3) lectura de la bandeja: lista, contador y detalle sin documento
- [x] 03.5-09-PLAN.md — (ola 4) aplicar y descartar; caso guía de punta a punta; umbral de cobertura
- [x] 03.5-10-PLAN.md — (ola 5) cliente regenerado y consultas de la consola
- [x] 03.5-11-PLAN.md — (ola 6) consola: menú con contador, bandeja, detalle y diálogos
- [x] 03.5-12-PLAN.md — (ola 6) consola: «N conflictos» en hoja y envío; fecha máxima en Novedades
- [x] 03.5-13-PLAN.md — (ola 6) driver: cola con conflicto, fotos que suben e IN-05
- [x] 03.5-14-PLAN.md — (ola 7) driver: «El coordinador lo revisa», fecha acordada y lista guiada 3.5
- [x] 03.5-15-PLAN.md — (ola 8) e2e: repartidores 12..17 y conflicto sin red en Chromium y WebKit
- [x] 03.5-16-PLAN.md — (ola 9) compuerta H3: script, pasos y lista guiada del humano
- [x] 03.5-17-PLAN.md — (ola 10) suite desde cero y ciclo 1 en dev con la 0028
- [x] 03.5-18-PLAN.md — (ola 11, humano) compuerta H3: siembra, tramo A y salida
- [x] 03.5-19-PLAN.md — (ola 12, humano) compuerta H3: ruta sin señal, cierre y reconexión
- [x] 03.5-20-PLAN.md — (ola 13) compuerta H3: verificación, aplicar desde la bandeja e informe
- [x] 03.5-21-PLAN.md — (ola 14) trazabilidad, ciclo 2 y promover-prod
- [x] 03.5-22-PLAN.md — (ola 11, cierre de brecha) WR-05 de la revisión: avisos SIN_RELACION y TELEFONO_REVOCADO, sin evidencias de teléfono revocado (decisión del 2026-12-18; llega a dev en el ciclo 2)
- [x] 03.5-23-PLAN.md — (ola 12, cierre de brecha) compuerta H3 con teléfonos emulados (decisión del 2026-12-22: sin teléfonos); lo de teléfono real queda en 03.5-HUMAN-UAT.md pendiente

### Phase 03.5.1: Selector de cuenta del encabezado para cualquier aliado activo; sección IMILE solo cuando la cuenta elegida usa el conector (INSERTED)

**Hito**: H3 (insertada; antes de que una cuenta aliada sin conector opere en prod)
**Goal:** El selector de cuenta del encabezado de la consola lista cualquier cuenta aliada activa (no solo las que usan el
conector IMILE), y la sección IMILE del menú (tablero, carga, importaciones, hallazgos, equivalencias, cierre) solo aparece
y solo responde cuando la cuenta elegida usa ese conector. Origen: reporte del desarrollador del 2026-12-18 (una cuenta
aliada nueva con contrato vigente y guías no aparecía en el encabezado y «Tablero IMILE» se mostraba igual); decisión:
opción 1.
**Requirements**: TBD (consola; D-01 de 1.5 se enmienda)
**Depends on:** Phase 3.5
**Success Criteria** (what must be TRUE):

  1. El encabezado lista las cuentas aliadas activas del ámbito del usuario, con contrato vigente primero; una cuenta aliada recién creada con contrato vigente aparece sin recargar a mano.
  2. Con una cuenta que no usa el conector IMILE, la sección IMILE no aparece en el menú y sus rutas muestran un estado claro en vez de datos.
  3. La API de seguimiento IMILE (tablero, resumen, vencimientos) rechaza una `cuenta_id` que no usa el conector (mismo predicado `usa_conector` que etiquetas y recepción), aunque se escriba a mano en `?cuenta=`.
  4. `?cuenta=` se conserva al navegar y la cuenta por defecto sigue siendo la primera con contrato vigente; e2e en dev con una cuenta IMILE y una cuenta aliada sin conector.

**Plans:** 9/9 plans complete

Plans:

- [x] 03.5.1-01-PLAN.md — (ola 1) siembra e2e y ensayo de la compuerta sin importar en cuentas sin conector
- [x] 03.5.1-02-PLAN.md — (ola 1) API: `usa_conector`, guarda de tres estados y cliente
- [x] 03.5.1-03-PLAN.md — (ola 2) API: 409 `CUENTA_SIN_CONECTOR` en las nueve lecturas IMILE con `cuenta_id`
- [x] 03.5.1-04-PLAN.md — (ola 2) consola: cuentas aliadas activas, `?cuenta=` validada, menú, encabezado e índice
- [x] 03.5.1-05-PLAN.md — (ola 2) consola: «Usa conector IMILE» en Administración y enlaces con `?cuenta=`
- [x] 03.5.1-06-PLAN.md — (ola 3) consola: estado «Esta cuenta no usa el conector IMILE», 409 tardío y nombres del cierre
- [x] 03.5.1-07-PLAN.md — (ola 4) e2e del selector en local y dev, runbook y enmienda de 1.5
- [x] 03.5.1-08-PLAN.md — (ola 5) suite desde cero, ciclos en dev, trazabilidad y promover-prod
- [x] 03.5.1-09-PLAN.md — (ola 3, separado del 03) API: 409 en la carga, el detalle de importación y las equivalencias por id

### Phase 03.5.2: Contrato de API en e2e-dev: schemathesis con versión fijada, autenticado y que falla ante 5xx (INSERTED)

**Hito**: H3 (insertada; hallazgo del ciclo 1 de 3.5, 2026-12-18)
**Goal:** El paso «Contrato de API (Schemathesis)» de `e2e-dev.yml` vuelve a dar evidencia: hoy `uvx schemathesis` sin
versión fijada instala la 4.x, que rechaza `--hypothesis-max-examples`; el paso termina en `|| true` y `E2E_TOKEN_ADMIN`
llega vacío, así que no prueba nada y nunca falla.
**Requirements**: TBD (calidad del pipeline de dev)
**Depends on:** Phase 3.5, Phase 3.5.1 (criterio 4)
**Success Criteria** (what must be TRUE):

  1. schemathesis con versión fijada y opciones válidas para esa versión; el paso falla el job ante cualquier respuesta 5xx (sin `|| true`).
  2. Corre autenticado como el administrador e2e de dev (token obtenido en el job, nunca impreso ni guardado en artefactos), sobre todas las operaciones o con exclusiones justificadas.
  3. El resultado (operaciones, casos y fallos) queda en el resumen del run de e2e-dev y en `verificacion.md`.
  4. Con la API de 3.5.1 ya desplegada en prod, se retira la tolerancia temporal al campo `usa_conector` ausente (D-17 de 03.5.1): `usaConectorImile` (`apps/web/src/consola/lib/conector.ts`) solo acepta `true`, Administración deja de mostrar «—» (`textoUsaConector` en `lib/etiquetas.ts`) y `e2e/consola-sesion.spec.ts` exige `usa_conector === true`. Si la API de 3.5.1 aún no está en prod, este criterio espera.

**Plans:** 7/7 plans complete

Plans:

- [x] 03.5.2-01-PLAN.md — (ola 1) API: `posicion`, periodo y trabajo inexistente sin 500; cliente regenerado
- [x] 03.5.2-02-PLAN.md — (ola 2) API: NUL, sustitutos y horas extremas responden 422; aviso a Sentry en sync
- [x] 03.5.2-03-PLAN.md — (ola 1) Schemathesis 4.36.5 fijado, exclusiones, `contrato-api.sh` con límite de tiempo y resumen, con pruebas
- [x] 03.5.2-04-PLAN.md — (ola 3) corridas locales sin 5xx, paso encendido en `e2e-dev.yml` y runbook
- [x] 03.5.2-05-PLAN.md — (ola 4) suite local, ciclo 1 y medición del contrato en dev
- [x] 03.5.2-06-PLAN.md — (ola 5) retiro de D-17, solo con la API de 3.5.1 en prod
- [x] 03.5.2-07-PLAN.md — (ola 6) ciclo 2, trazabilidad y promover-prod

### Phase 4.1: Devoluciones a aliado y a IMILE con acta

**Hito**: H4 Cierre del MVP
**Goal**: Devoluciones a aliado y a IMILE con acta
**Depends on**: Phase 3.5
**Requirements**: R50
**Success Criteria** (what must be TRUE):

  1. El coordinador decide «Devolver» desde Novedades, Retenidos, el detalle del envío o una lista de guías, con motivo, y puede cancelar mientras el lote no se cierre; un envío por devolver no se asigna a una hoja de ruta por ninguna puerta.
  2. Bodega arma por escaneo un lote de una sola cuenta; al cerrarlo, todos sus bultos pasan juntos a EN_DEVOLUCION y se emite un acta congelada con huella, en PDF y con su Excel, sin datos personales.
  3. Se registra la salida del lote y la cuenta recibe un solo correo informativo con el acta, sin plazo ni aceptación tácita.
  4. Un bulto queda DEVUELTO_REMITENTE solo con el acta firmada adjunta, quién recibió y la fecha; si salen 20 y se reciben 19, el que falta sigue EN_DEVOLUCION como diferencia hasta que aparece o se declara el siniestro.
  5. Una entrega que IMILE reporta sobre un bulto en devolución lo deja ENTREGADO y el lote lo avisa, sin cambiar el acta.
  6. Los vencidos en devolución salen en un grupo aparte en el tablero y en el cierre de mes, su multa corre hasta el recibo (por confirmar: gerencia) y los meses ya cerrados no cambian.
  7. La devolución no genera cargos y todo el flujo pasa en dev con el contrato de API en verde.

Compuerta del hito H4: diez días de conciliación sin diferencias; MVP en prod.

**Plans:** 22/22 plans complete

Plans:

- [x] 04.1-01-PLAN.md — (ola 1) ADR-035, fila RECIBIDO_BODEGA → EN_DEVOLUCION, permisos y glosario
- [x] 04.1-02-PLAN.md — (ola 1) migración 0029 aplicada en local, RLS, catálogo de motivos y tipos
- [x] 04.1-03-PLAN.md — (ola 2) «por devolver» bloquea la asignación; retorno, novedades y conflictos lo respetan
- [x] 04.1-04-PLAN.md — (ola 3) módulo devoluciones: motivos, proponer, decidir y cancelar
- [x] 04.1-05-PLAN.md — (ola 3) marca, acciones y datos de la devolución en Novedades, Retenidos y el envío (API)
- [x] 04.1-06-PLAN.md — (ola 3) vencidos en devolución, corte de mes, Excel y reconteo
- [x] 04.1-07-PLAN.md — (ola 4) marcar varios envíos, lista «Por devolver», motivos y cuentas
- [x] 04.1-08-PLAN.md — (ola 5) lote abierto: abrir, leer, quitar, anular y consultar
- [x] 04.1-09-PLAN.md — (ola 6) cierre del lote, acta congelada, concurrencia y tope de bultos medido
- [x] 04.1-10-PLAN.md — (ola 7) PDF en el worker y Excel del lote
- [x] 04.1-11-PLAN.md — (ola 8) salida del lote y correo a la cuenta sin plazo
- [x] 04.1-12-PLAN.md — (ola 9) recibo con acta firmada, diferencias, siniestro y entregas de IMILE
- [x] 04.1-13-PLAN.md — (ola 10) cliente regenerado, consultas, textos y componentes compartidos
- [x] 04.1-14-PLAN.md — (ola 11) diálogos y acciones en Novedades, Retenidos y el envío (consola)
- [x] 04.1-15-PLAN.md — (ola 11) tablero y cierre de mes con vencidos en devolución
- [x] 04.1-16-PLAN.md — (ola 12) pantalla «Devoluciones» y «Marcar envíos»
- [x] 04.1-17-PLAN.md — (ola 13) lote abierto en la consola
- [x] 04.1-18-PLAN.md — (ola 14) lote cerrado en la consola: acta, salida, correo y diferencias
- [x] 04.1-19-PLAN.md — (ola 14) confirmar el recibo en la consola
- [x] 04.1-20-PLAN.md — (ola 15) e2e del flujo completo, con 20 bultos y 19 recibidos
- [x] 04.1-21-PLAN.md — (ola 16) suite local desde cero, ciclo 1 en dev, migración y tope comprobados
- [x] 04.1-22-PLAN.md — (ola 17) trazabilidad, ciclo de documentos y promover-prod

### Phase 4.2: Reporte diario a cuentas; exportación de facturables

**Hito**: H4 Cierre del MVP
**Goal**: Cada cuenta activa recibe por correo, a las 7:00 de Bogotá, el reporte del día anterior con sus totales y un Excel; y LUCG exporta y confirma la lista de envíos facturables de cada cuenta y mes.
**Depends on**: Phase 4.1
**Requirements**: R52 (solo el correo a la cuenta; queda parcial, D-18), R54 (solo su parte en el reporte diario; se completa en 4.3), R02 (ya completo; se agrega el interruptor del reporte)
**Success Criteria** (what must be TRUE):

  1. Un reporte por cuenta activa y día sale a las 7:00 de Bogotá con recibidos, entregados, con novedad, devueltos y pendientes; el correo lleva un solo Excel, y repetir el trabajo no duplica (D-01, D-05, D-06).
  2. El Excel trae los movimientos con su causa y los pendientes con su vencimiento; las novedades muestran el teléfono de LUCG cuando está configurado, y lo registrado tarde sale una vez con su fecha real (D-02, D-03, D-04, D-09).
  3. El reporte se enciende por cuenta en el contrato, apagado por defecto; avisa cuando faltan los datos del día y no envía correo si no hay nada que informar (D-07, D-08, D-19).
  4. Cada reporte se recuenta desde los eventos por otra vía y la consola muestra si coincide o qué envíos no; el coordinador lo consulta y lo reenvía (D-05, D-17).
  5. La lista de facturables tiene una fila por envío, con la fecha real del hecho; aparta lo corregido y los devueltos, y no lleva valores (D-10, D-11, D-12, D-13, D-16).
  6. Un coordinador confirma la lista de una cuenta y un mes; queda fija con su huella, ningún envío entra en dos listas y lo tardío va al mes siguiente sin confirmar (D-14, D-15).
  7. Todo funciona en dev, con un reporte real de las 7:00 en una cuenta de prueba, y la fase queda promovida a la espera de jaras97.

Compuerta del hito H4 (se mide en 4.4): diez días de conciliación sin diferencias; MVP en prod.

**Plans:** 23/23 plans complete

Plans:

- [x] 04.2-01-PLAN.md — (ola 1) ADR-036, notas de dominio y legales, términos y permisos
- [x] 04.2-02-PLAN.md — (ola 1) migración 0030 aplicada en local, RLS y tipos
- [x] 04.2-03-PLAN.md — (ola 1) interruptor del reporte en el contrato y rechazo de DEVUELTO_REMITENTE (API)
- [x] 04.2-04-PLAN.md — (ola 2) pasos de la historia de un envío: fecha del hecho facturable y estado al cierre
- [x] 04.2-05-PLAN.md — (ola 2) base del módulo reportes: contenidos, configuración y cuentas activas
- [x] 04.2-06-PLAN.md — (ola 3) contenido del reporte diario: movimientos, pendientes, totales y aviso de datos
- [x] 04.2-07-PLAN.md — (ola 3) borrador de la lista de facturables y mes destino
- [x] 04.2-08-PLAN.md — (ola 4) reconteo independiente desde los eventos
- [x] 04.2-09-PLAN.md — (ola 4) Excel del reporte diario
- [x] 04.2-10-PLAN.md — (ola 4) verificación previa y confirmación de la lista de facturables
- [x] 04.2-11-PLAN.md — (ola 5) emisión congelada del reporte, foto única, concurrencia y último día de una cuenta apagada
- [x] 04.2-12-PLAN.md — (ola 5) Excel de facturables
- [x] 04.2-13-PLAN.md — (ola 6) correo del reporte diario, Excel guardado una vez y reenvío
- [x] 04.2-14-PLAN.md — (ola 6) API de facturables
- [x] 04.2-15-PLAN.md — (ola 7) trabajo de las 7:00, reconciliación y CLI para dev, con la lista de cuentas encendidas
- [x] 04.2-16-PLAN.md — (ola 7) API del reporte diario
- [x] 04.2-17-PLAN.md — (ola 8) cliente regenerado, consultas y textos
- [x] 04.2-18-PLAN.md — (ola 9) interruptor en el formulario de contrato (consola)
- [x] 04.2-19-PLAN.md — (ola 9) lista y detalle del reporte diario (consola)
- [x] 04.2-20-PLAN.md — (ola 10) pantalla «Facturables» (consola)
- [x] 04.2-21-PLAN.md — (ola 11) e2e del reporte diario y de facturables
- [x] 04.2-22-PLAN.md — (ola 12) suite local desde cero, ciclo 1 en dev y migración comprobada
- [x] 04.2-23-PLAN.md — (ola 13) reporte real de las 7:00, trazabilidad y promover-prod (no antes de las 07:30 de la mañana siguiente al 22)

### Phase 4.3: PQR mínimo, tablero operativo con indicadores por repartidor (R53), semáforo de vencimientos, novedad visible a la cuenta (R54)

**Hito**: H4 Cierre del MVP
**Goal**: PQR mínimo, tablero operativo con indicadores por repartidor (R53), semáforo de vencimientos, novedad visible a la cuenta (R54)
**Depends on**: Phase 4.2
**Requirements**: R51 (parcial: sin indemnización, que llega cuando LUCG tenga servicio propio habilitado (D-19 de 5.1)), R53, R54 (parcial: falta el teléfono de coordinación en prod)
**Success Criteria** (what must be TRUE):

  1. El coordinador registra una PQR con canal, quién la presenta y la fecha en que se recibió; el plazo corre desde esa fecha (15 días hábiles en el servicio, 10 en consultas de datos y 15 en reclamos de datos) y un reclamo no se registra sin envío (D-01, D-02).
  2. Una PQR se investiga con notas, se responde con adjunto y queda cerrada, se reabre con un plazo nuevo y declara un siniestro por bulto; nada de su historial se borra (D-03 a D-05).
  3. «Operación» es la primera pantalla del coordinador, con todas las cuentas; la cifra de cada tarjeta es igual al total de la lista que abre; bodega sigue en «Buscar envío» (D-06 a D-09, D-15).
  4. Los indicadores por repartidor, municipio y cuenta muestran numerador, divisor y la fecha de cada fórmula, en orden alfabético y sin total, y se descargan en Excel con las mismas cifras (D-10 a D-13).
  5. El semáforo aparece con fecha y hora en la consola y en cada parada de la app, donde cambia de color sin señal (D-14).
  6. Los festivos de Colombia no cuentan como hábiles en las PQR ni en los envíos nuevos; las fechas límite guardadas y las de IMILE no cambian (D-17).
  7. La novedad del primer intento fallido, registrada en el teléfono, sale en el Excel del reporte diario de la cuenta (D-16).

  La compuerta del hito H4 (diez días de conciliación sin diferencias; MVP en prod) se comprueba en la fase 4.4.

**Plans**: 33 planes en 16 olas
Plans:
- [x] 04.3-01-PLAN.md — (ola 1) ADR-037, notas legales, términos y permisos
- [x] 04.3-02-PLAN.md — (ola 1) [BLOCKING] migración 0031 aplicada en local, RLS y tipos
- [x] 04.3-03-PLAN.md — (ola 1) calendario de festivos, nivel del semáforo y plazos guardados intactos
- [x] 04.3-04-PLAN.md — (ola 2) semáforo, tarjeta y tabla en `packages/ui`
- [x] 04.3-05-PLAN.md — (ola 2) registro, plazo y ficha de la PQR (API)
- [x] 04.3-06-PLAN.md — (ola 2) lectura de indicadores medida con volumen sintético
- [x] 04.3-07-PLAN.md — (ola 3) tramos, fórmulas y propiedades de los indicadores
- [x] 04.3-08-PLAN.md — (ola 3) notas, respuesta con adjunto, reapertura y corrección (API)
- [x] 04.3-09-PLAN.md — (ola 2) filtros y semáforo en novedades (API)
- [x] 04.3-10-PLAN.md — (ola 4) siniestro desde la PQR (API)
- [x] 04.3-11-PLAN.md — (ola 4) consulta de indicadores por rango y cuenta (API)
- [x] 04.3-12-PLAN.md — (ola 3) pendientes, contador y resumen del tablero (API)
- [x] 04.3-13-PLAN.md — (ola 5) lista y rutas de PQR
- [x] 04.3-14-PLAN.md — (ola 4) plazo y PQR en el detalle del envío (API)
- [x] 04.3-15-PLAN.md — (ola 5) Excel de indicadores
- [x] 04.3-16-PLAN.md — (ola 3) R54 de punta a punta, del teléfono al Excel
- [x] 04.3-17-PLAN.md — (ola 3) plazo en la hoja de ruta y en la ruta del teléfono (API)
- [x] 04.3-18-PLAN.md — (ola 6) rutas de operación y cobertura exigida
- [x] 04.3-19-PLAN.md — (ola 7) cliente generado y contrato de API con tope medido
- [x] 04.3-20-PLAN.md — (ola 8) hooks y textos de la consola
- [x] 04.3-21-PLAN.md — (ola 9) pantallas «Operación» y «Pendientes»
- [x] 04.3-22-PLAN.md — (ola 9) pantalla «Indicadores»
- [x] 04.3-23-PLAN.md — (ola 9) lista y registro de PQR (consola)
- [x] 04.3-24-PLAN.md — (ola 10) detalle, notas y corrección de la PQR (consola)
- [x] 04.3-25-PLAN.md — (ola 11) respuesta, reapertura y siniestro (consola)
- [x] 04.3-26-PLAN.md — (ola 9) semáforo y PQR en envío y novedades (consola)
- [x] 04.3-27-PLAN.md — (ola 9) semáforo en el armado y festivos en el contrato (consola)
- [x] 04.3-28-PLAN.md — (ola 8) semáforo por parada en la app, sin señal
- [x] 04.3-29-PLAN.md — (ola 12) menú, primera pantalla y contador
- [x] 04.3-30-PLAN.md — (ola 13) e2e de PQR y del tablero
- [x] 04.3-31-PLAN.md — (ola 14) revisión final y suite local desde cero
- [x] 04.3-32-PLAN.md — (ola 15) ciclo 1 en dev y comprobaciones
- [x] 04.3-33-PLAN.md — (ola 16) trazabilidad, ciclo 2 y promover-prod

### Phase 4.4: Inventario inicial, capacitación, dos semanas en paralelo, primer PR `dev → main` de la plataforma a prod

**Hito**: H4 Cierre del MVP
**Goal**: Dejar construido y ensayado en dev todo lo que necesita el arranque real: cruce diario independiente contra los archivos de IMILE, copias cifradas con restauración probada, guías y práctica por rol, y runbook de arranque. El inicio real, el piloto y los diez días los ejecutan personas con el runbook (D-01, D-20)
**Depends on**: Phase 4.3
**Requirements**: N03 (parcial: copias y restauración probadas en dev; faltan credenciales de prod y la prueba trimestral), N07, N01 (medido para el cruce, sigue pendiente). Hito H4: R50–R54 no se cierran aquí
**Success Criteria** (what must be TRUE):

  1. Al terminar cada importación de IMILE, el cruce compara el archivo original, leído por otra vía, con la plataforma y con lo que registraron bodega y repartidores; quitar una entrega de la plataforma la hace aparecer como diferencia (D-06).
  2. El coordinador ve en «Cruce diario» cada día, sus diferencias por guía y el avance; anota y corrige causas sin perder lo anterior (D-07, D-09).
  3. Los diez días cuentan desde el inicio registrado: un día sin movimiento no suma ni interrumpe, y un error de la plataforma los hace volver a empezar el día siguiente a su corrección (D-08, D-10).
  4. Las entregas sin hoja de ruta van aparte siempre y el reconteo corre sin enviar correos a IMILE (D-06, D-14).
  5. La base se copia a diario y los archivos que falten también, cifrados para dos llaves, con un interruptor para cada copia y aviso si algo falla (D-16 a D-18).
  6. Una copia de dev se restauró en una base aparte, con conteos comparados y tiempo medido (D-19).
  7. Hay una guía en PDF por rol y una siembra de práctica repetible en dev, y cada guía se siguió sin salirse del texto (D-11, D-12).
  8. El ensayo completo pasa en dev, el runbook de arranque dice quién hace cada paso y la fase se promueve a prod (D-01 a D-05, D-13, D-15, D-20, D-21).

  Compuerta del hito H4, **sin marcar al cerrar esta fase**: diez días reales de conciliación sin diferencias; MVP en prod. Se cumple con diez días reales (runbook `arranque-mvp.md`). No frena H5 (D-20).

**Plans**: 30/30 planes ejecutados, en 17 olas
Plans:
**Wave 1**
- [x] 04.4-01-PLAN.md — (ola 1) [BLOCKING] migraciones 0032 (cruce) y 0033 (rol de copias), RLS y tipos
- [x] 04.4-02-PLAN.md — (ola 1) ADR-038 y ADR-039, términos, permisos y notas legales
- [x] 04.4-03-PLAN.md — (ola 1) comprobaciones tempranas en dev: rol, vía de escritura, clave de Storage, red y Railway

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 04.4-04-PLAN.md — (ola 2) tajada trazadora: las entregas de un archivo, cruzadas y visibles en la consola
- [x] 04.4-05-PLAN.md — (ola 2) imagen y trabajo de copias, probados en local

**Wave 3** *(blocked on Wave 2 completion)*
- [x] 04.4-06-PLAN.md — (ola 3) lector completo: llegadas, filas ilegibles y archivos con problemas
- [x] 04.4-07-PLAN.md — (ola 3) tres fuentes y su comparación
- [x] 04.4-08-PLAN.md — (ola 3) resultado del día y días seguidos, como función pura
- [x] 04.4-09-PLAN.md — (ola 3) servicio de copias en Railway (sin horario aún), despliegue condicionado y runbook; punto de control condicional
- [x] 04.4-10-PLAN.md — (ola 3) siembra de práctica repetible

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 04.4-11-PLAN.md — (ola 4) medición completa del día, con reconteo en memoria
- [x] 04.4-12-PLAN.md — (ola 4) restauración ensayada con un script

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 04.4-13-PLAN.md — (ola 5) medición automática: después de cada archivo y por barrido
- [x] 04.4-14-PLAN.md — (ola 5) lecturas de la API: avance, días, detalle, diferencias y causas

**Wave 6** *(blocked on Wave 5 completion)*
- [x] 04.4-15-PLAN.md — (ola 6) escrituras de la API: causas, inicio y error corregido
- [x] 04.4-17-PLAN.md — (ola 6) volumen: 2.000 filas al día y dos meses de archivos

**Wave 7** *(blocked on Wave 6 completion)*
- [x] 04.4-16-PLAN.md — (ola 7) cliente generado, consultas y textos de la consola

**Wave 8** *(blocked on Wave 7 completion)*
- [x] 04.4-18-PLAN.md — (ola 8) diálogos del cruce y ancho de la lista paginada

**Wave 9** *(blocked on Wave 8 completion)*
- [x] 04.4-19-PLAN.md — (ola 9) lista «Cruce diario» con el avance de los diez días
- [x] 04.4-20-PLAN.md — (ola 9) cruce de un día: comparación, diferencias e historial

**Wave 10** *(blocked on Wave 9 completion)*
- [x] 04.4-21-PLAN.md — (ola 10) prueba de punta a punta del cruce
- [x] 04.4-25-PLAN.md — (ola 10) runbook de arranque y corrección del de restauración

**Wave 11** *(blocked on Wave 10 completion)*
- [x] 04.4-22-PLAN.md — (ola 11) generador de guías y guía de coordinación
- [x] 04.4-24-PLAN.md — (ola 11) compuerta de la fase: arranque, días simulados y jornada con registros propios

**Wave 12** *(blocked on Wave 11 completion)*
- [x] 04.4-23-PLAN.md — (ola 12) guías de bodega y del repartidor

**Wave 13** *(blocked on Wave 12 completion)*
- [x] 04.4-26-PLAN.md — (ola 13) revisión final y suite local desde cero

**Wave 14** *(blocked on Wave 13 completion)*
- [x] 04.4-27-PLAN.md — (ola 14) ciclo 1 en dev, comprobaciones y jornada con registros propios

**Wave 15** *(blocked on Wave 14 completion)*
- [x] 04.4-28-PLAN.md — (ola 15) credenciales, horario y copias en dev, y restauración ensayada con una copia de dev; punto de control condicional

**Wave 16** *(blocked on Wave 15 completion)*
- [x] 04.4-29-PLAN.md — (ola 16) ensayo completo en dev, guías seguidas paso a paso y contraste al día siguiente

**Wave 17** *(blocked on Wave 16 completion)*
- [x] 04.4-30-PLAN.md — (ola 17) trazabilidad, ciclo 2 y promoción a prod; punto de control condicional

**Cross-cutting constraints:**
- Ningún paso se parte entre páginas y ninguna guía pasa de su máximo de páginas
- Ningún texto de una captura mide menos de 10px en la página

### Phase 5.1: Tarifas con historial

**Hito**: H5 Portal y clientes directos
**Goal**: LUCG cobra a cada cuenta con su propia tarifa: cada envío guarda su precio y con qué regla se calculó, un cambio de tarifa rige hacia adelante sin tocar lo cobrado y la lista de facturables sale con valores
**Depends on**: Phase 4.4
**Requirements**: R60 (servicio: solo última milla; el origen y las demás modalidades, en 5.3). R61 a R66 son de otras fases de H5
**Success Criteria** (what must be TRUE):

  1. El superadministrador crea la tarifa de una cuenta y la general, con excepciones por destino; la primera puede empezar hoy, las siguientes desde mañana, y dos vigencias nunca se traslapan (D-01 a D-05, D-08).
  2. Cada envío aceptado guarda su precio con desglose, según la tarifa vigente el día de aceptación; un aliado sin tarifa propia queda «sin tarifa» y se opera igual; IMILE sin llegada usa la fecha de entrega, provisional (D-05 a D-07, D-12, D-21).
  3. El peso se declara en «Nuevo envío» y en la plantilla, y bodega lo corrige sin ver precios; el recálculo queda en el historial y el kilo empezado se cobra completo (D-10, D-11, D-18).
  4. Corregir una tarifa muestra antes cuántos envíos cambian, exige motivo y no toca ninguno en una lista confirmada (D-09).
  5. El coordinador ve las tarifas y asigna una, con motivo, a envíos sin tarifa, uno o varios; sin municipio se cobra el precio de todos los destinos si no hay excepciones (D-12, D-16, D-22).
  6. La lista de facturables muestra valor por envío, total antes de impuestos y avisos, en pantalla y en Excel; las confirmadas antes no cambian (D-15, D-17).
  7. La devolución se cobra solo si la tarifa trae ese valor, la entrega parcial paga el precio completo y ningún envío se cobra en dos listas (D-13, D-20).
  8. Bodega, repartidor y roles externos no reciben precios en ninguna respuesta de la API (D-16).

  Sin recargos por valor declarado ni recaudo (D-14). La indemnización espera el servicio propio habilitado (D-19). Compuerta del hito H5, **sin marcar al cerrar esta fase**: un cliente directo opera un mes sin ayuda.

**Plans**: 26 planes en 16 olas

**Modelo del ejecutor (paso del orquestador, antes de lanzar cada tramo).** CLAUDE.md pide opus mientras se toca `envios`. `execute-phase`
lee el modelo una sola vez, al empezar: el cambio solo sirve si las olas se lanzan por separado con `--wave`.

1. Olas 1 y 2 con `sonnet`: `/gsd:execute-phase 5.1 --wave 1` y `--wave 2`.
2. **Antes de la ola 3:** `model_overrides.gsd-executor` en `opus` en `.planning/config.json`, con su commit.
3. Olas 3 a 7 con `opus`, cada una con su `--wave`. Cubren el gancho en `envios` (04), la llegada y la tarea que completa (05), el
   peso (07 y 09), los candados al confirmar (13) y el último plan que puede tocar el gancho (11).
4. **Después de la ola 7:** devolverlo a `sonnet`, con su commit. El resto, con `/gsd:execute-phase 5.1`.

Plans:
**Wave 1**
- [x] 05.1-01-PLAN.md — (ola 1) [BLOCKING] migración 0034: tarifas, precio, historial, peso y cobro único; RLS y tipos
- [x] 05.1-02-PLAN.md — (ola 1) ADR-040, enmiendas, términos, permisos y UI-SPEC con D-20 a D-22
- [x] 05.1-03-PLAN.md — (ola 1) fórmula del precio y muestra fija de una lista anterior

**Wave 2** *(blocked on Wave 1 completion)*
- [x] 05.1-26-PLAN.md — (ola 2) medida base de la importación, candados y primera tarifa de una cuenta; sola en su ola

**Wave 3** *(blocked on Wave 2 completion)*
*Orquestador: `gsd-executor` en `opus` antes de lanzar esta ola.*
- [x] 05.1-04-PLAN.md — (ola 3) tajada trazadora: de la tarifa de una cuenta al precio visible en el envío

**Wave 4** *(blocked on Wave 3 completion)*
- [x] 05.1-05-PLAN.md — (ola 4) precio de los aliados, llegada tardía, zona y tarea que completa lo que falte
- [x] 05.1-06-PLAN.md — (ola 4) cadena de vigencias, tarifa general y situación de la cuenta
- [x] 05.1-07-PLAN.md — (ola 4) peso en «Nuevo envío» y en la plantilla

**Wave 5** *(blocked on Wave 4 completion)*
- [x] 05.1-08-PLAN.md — (ola 5) corrección de una tarifa con efecto previo, motivo y huella
- [x] 05.1-09-PLAN.md — (ola 5) corregir el peso y detalle completo del precio
- [x] 05.1-10-PLAN.md — (ola 5) facturables con valores: contenido versión 2, lista de envíos y Excel

**Wave 6** *(blocked on Wave 5 completion)*
- [ ] 05.1-12-PLAN.md — (ola 6) precios por resolver y asignación de tarifa, uno o en lote
- [ ] 05.1-13-PLAN.md — (ola 6) confirmar facturables con valores, avisos y cobro único

**Wave 7** *(blocked on Wave 6 completion)*
- [ ] 05.1-11-PLAN.md — (ola 7) medición de la importación y de una corrección grande; decisión S-8; sola en su ola

**Wave 8** *(blocked on Wave 7 completion)*
*Orquestador: `gsd-executor` de vuelta en `sonnet` antes de lanzar esta ola.*
- [ ] 05.1-14-PLAN.md — (ola 8) S-8 cerrado: recálculo en el worker solo si la medición lo pide

**Wave 9** *(blocked on Wave 8 completion)*
- [ ] 05.1-15-PLAN.md — (ola 9) precio oculto por rol, entradas extremas y contrato de API sin tarifa general
- [ ] 05.1-16-PLAN.md — (ola 9) siete carreras de concurrencia

**Wave 10** *(blocked on Wave 9 completion)*
- [ ] 05.1-17-PLAN.md — (ola 10) formato, textos y consultas de la consola

**Wave 11** *(blocked on Wave 10 completion)*
- [ ] 05.1-18-PLAN.md — (ola 11) pestaña «Tarifas», «Tarifa general» y detalle
- [ ] 05.1-20-PLAN.md — (ola 11) precio y peso en el envío y en «Clasificar»
- [ ] 05.1-21-PLAN.md — (ola 11) pantalla de facturables con valores y peso en la captura

**Wave 12** *(blocked on Wave 11 completion)*
- [ ] 05.1-19-PLAN.md — (ola 12) formulario de tarifa, revisión y corrección

**Wave 13** *(blocked on Wave 12 completion)*
- [ ] 05.1-22-PLAN.md — (ola 13) pantalla «Precios por resolver»

**Wave 14** *(blocked on Wave 13 completion)*
- [ ] 05.1-23-PLAN.md — (ola 14) prueba de punta a punta y respaldos de la interfaz

**Wave 15** *(blocked on Wave 14 completion)*
- [ ] 05.1-24-PLAN.md — (ola 15) revisión final, suite desde cero y ciclo 1 en dev

**Wave 16** *(blocked on Wave 15 completion)*
- [ ] 05.1-25-PLAN.md — (ola 16) comprobaciones en dev, trazabilidad, ciclo 2 y promoción a prod; punto de control condicional

### Phase 5.2: Portal transaccional y de aliados

**Hito**: H5 Portal y clientes directos
**Goal**: Portal transaccional y de aliados
**Depends on**: Phase 5.1
**Requirements**: TBD (hito H5: R60–R66)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 5.2. Compuerta del hito H5: un cliente directo opera un mes sin ayuda.

**Plans**: TBD

### Phase 5.3: Mostrador, envíos salientes, transportador tercero

**Hito**: H5 Portal y clientes directos
**Goal**: Mostrador, envíos salientes, transportador tercero
**Depends on**: Phase 5.2
**Requirements**: TBD (hito H5: R60–R66)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 5.3. Compuerta del hito H5: un cliente directo opera un mes sin ayuda.

**Plans**: TBD

### Phase 5.4: Recogidas y viajes troncales con modalidad y costo

**Hito**: H5 Portal y clientes directos
**Goal**: Recogidas y viajes troncales con modalidad y costo
**Depends on**: Phase 5.3
**Requirements**: R33 (viaje troncal, D-16 de 2.3); resto TBD (hito H5: R60–R66)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 5.4. Compuerta del hito H5: un cliente directo opera un mes sin ayuda.

**Plans**: TBD

### Phase 5.5: Seguimiento público y avisos al destinatario (WhatsApp)

**Hito**: H5 Portal y clientes directos
**Goal**: Seguimiento público y avisos al destinatario (WhatsApp)
**Depends on**: Phase 5.4
**Requirements**: TBD (hito H5: R60–R66)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 5.5. Compuerta del hito H5: un cliente directo opera un mes sin ayuda.

**Plans**: TBD

### Phase 5.6: Sitio público integrado (R65)

**Hito**: H5 Portal y clientes directos
**Goal**: Sitio público integrado (R65): acceso clientes, rastrear envío, cotización como solicitud
**Depends on**: Phase 5.5
**Requirements**: TBD (hito H5: R60–R66)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 5.6. Compuerta del hito H5: un cliente directo opera un mes sin ayuda.

**Plans**: TBD

### Phase 6.1: Recaudo completo

**Hito**: H6 Dinero
**Goal**: Recaudo completo
**Depends on**: Phase 5.6
**Requirements**: TBD (hito H6: R70–R75)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 6.1. Compuerta del hito H6: cierre de mes desde el sistema validado por el contador.

**Plans**: TBD

### Phase 6.2: Cargos, prefacturas, integración contable

**Hito**: H6 Dinero
**Goal**: Cargos, prefacturas, integración contable
**Depends on**: Phase 6.1
**Requirements**: TBD (hito H6: R70–R75)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 6.2. Compuerta del hito H6: cierre de mes desde el sistema validado por el contador.

**Plans**: TBD

### Phase 6.3: Cartera y cuentas por pagar

**Hito**: H6 Dinero
**Goal**: Cartera y cuentas por pagar
**Depends on**: Phase 6.2
**Requirements**: TBD (hito H6: R70–R75)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 6.3. Compuerta del hito H6: cierre de mes desde el sistema validado por el contador.

**Plans**: TBD

### Phase 6.4: Liquidaciones por modalidad, documento soporte

**Hito**: H6 Dinero
**Goal**: Liquidaciones por modalidad, documento soporte
**Depends on**: Phase 6.3
**Requirements**: TBD (hito H6: R70–R75)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 6.4. Compuerta del hito H6: cierre de mes desde el sistema validado por el contador.

**Plans**: TBD

### Phase 6.5: Costos con prorrateo troncal (R74), gastos generales y flujo de caja (R75), rentabilidad, tablero financiero

**Hito**: H6 Dinero
**Goal**: Costos con prorrateo troncal (R74), gastos generales y flujo de caja (R75), rentabilidad, tablero financiero
**Depends on**: Phase 6.4
**Requirements**: TBD (hito H6: R70–R75)
**Success Criteria** (what must be TRUE):

  1. TBD en /gsd:discuss-phase 6.5. Compuerta del hito H6: cierre de mes desde el sistema validado por el contador.

**Plans**: TBD
