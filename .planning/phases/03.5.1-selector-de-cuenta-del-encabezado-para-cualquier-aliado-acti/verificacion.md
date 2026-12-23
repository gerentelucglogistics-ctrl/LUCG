# Verificación — Fase 3.5.1 Selector de cuenta para cualquier aliado activo; sección IMILE según el conector

**Fecha:** 2026-12-23 · **Rama:** `fase/03.5.1-selector-cuenta` · **Alcance:** decisiones D-01..D-17 y criterios SC1..SC4

Nada contra prod ni `main` desde el agente. El MCP de Supabase (solo `select`) apunta a dev. En este archivo solo hay ids
técnicos, conteos, estados y enlaces: ningún correo, clave ni nombre de persona.

## Suite local (antes del ciclo 1)

Base local reiniciada desde cero, sin leer ningún `.env`; usuarios de e2e desechables solo locales. API en :8010, web en
:5183 y driver en :5184 (el :5173 lo usaba otro proyecto de la máquina).

| Comando | Resultado |
|---|---|
| `just db-reset` y siembra del administrador y los repartidores 1..17 | exit 0; sin migraciones nuevas en la fase |
| Suite de la API (`just test`, repartida en tres procesos, cada uno con una copia de la base recién reiniciada; cobertura combinada y los mismos umbrales) | **6383 passed**, 0 fallidas; cobertura global **99 %** (umbral 70 %) |
| Cobertura `envios` / `conectores/imile` / `liquidacion` | 99 % / 99 % / 99 % (umbral 90 %) |
| Cobertura del resto de módulos con umbral | recepcion 98; etiquetas, inventario, vehiculos, hojas_ruta y core 99; bodega, dispositivos, sync, entregas, novedades y conflictos 100 |
| Unitarias | web **869** (código final), driver **552**, ui **84** |
| `just test-scripts`, `just lint`, `dominio_check.py`, `glosario.py --check`, `pnpm --filter web build` | exit 0 |
| `pnpm e2e` (proyectos `local` y `consola-imile`, código final) | **98 passed**, 0 fallidas, 0 saltadas; `selector-cuenta` 6/6, `consola-sesion` 2/2, `consola-imile` 51 |
| `scripts/compuerta-ensayo.sh` (código final, `9143eefb`) | **ok** en 233 s: corrida A falla a propósito, B con diferencias=0 en 2026-10 y 2026-11, C no cierra sin confirmar, D deja los dos meses CERRADOS con huella |

La API no cambió después de su suite: lo posterior solo toca la web y la documentación.

### Corridas que fallaron antes de quedar en verde

| Qué | Causa | Resolución |
|---|---|---|
| e2e, 1.ª corrida: 96 pasadas y 2 fallidas | `recepcion`: el worker local arrancó sin `CORREO_PROVEEDOR=memoria`. `consola-sesion`: la página no cargó en 5 s, con carga media de 44 en 12 núcleos | Variable corregida; 2.ª corrida 98/98 |
| Driver: 3 de 552 por tiempo agotado | Carga de la máquina; la fase no toca esa app | Repetida: 552/552 |
| Ensayo: 2 corridas fallidas en la carga del archivo | El Storage local no arrancaba a tiempo tras el reinicio (`HealthCheckTimeoutError`, carga media 35–60). Sin bloqueos en la base ni `CUENTA_SIN_CONECTOR`: no fue la guarda | Repetido con la máquina descargada: ok |

## Revisión de código

| Revisión | Resultado |
|---|---|
| `/code-review` de la fase | 4 importantes. Corregidos tres (`8f949acf`): Liquidación pedía el total de todas las cuentas mientras cargaba la elegida; «Buscar envío» se quedaba cargando sin cuentas activas; el cierre no decía que hay que reactivar la cuenta inactiva. El cuarto (DA pendientes fuera de ALIADO) es el supuesto A1: ver la comprobación previa |
| `/simplify` | Una sola consulta del conector y estados de cuenta compartidos |
| `03.5.1-REVIEW.md` | 0 críticos, 4 advertencias corregidas (`9143eefb`) con prueba, 3 informativos (uno corregido, dos en `deferred-items.md`) |

## Comprobación previa en dev

Con el MCP de Supabase, solo `select`, antes de fusionar (2026-12-23):

| Consulta | Resultado |
|---|---|
| (1) DA sin confirmar por tipo de cuenta: `app.equivalencias_repartidor` con `confirmado = false` unida a `app.cuentas`, agrupada por `tipo` | **0** en todos los tipos; no bloquea |
| (2) Importaciones por tipo de cuenta: `app.importaciones` unida a `app.cuentas`, agrupada por `tipo` | ALIADO 40, DIRECTO 2 (se esperaban las de «E2E Cuenta B») |
| (3) ALIADO activas y conector de la primera con contrato vigente por nombre | 3 activas, 2 con conector; la primera **usa** el conector |

**Nota para jaras97 (supuesto A1):** no se comprobó en prod que ninguna cuenta que no sea ALIADO tenga importaciones o DA
sin confirmar. Si las hubiera, la guarda impide resolverlas por `/equivalencias` y bloquearían el cierre de mes.
