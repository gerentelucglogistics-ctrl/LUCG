# ADR-017: CI y despliegue a dev por clasificación de cambios
**Estado:** Aceptada · **Fecha:** 2026-12-06 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- El PR #44, que solo tocaba `.planning/`, tardó 21 min en CI y 7 min de despliegue a dev (runs 47707370042 y
  47709614075) para no probar ni desplegar nada.
- Un workflow saltado por `paths` deja los checks requeridos en Pending y bloquea la fusión; un job saltado por `if:`
  reporta Success. Por eso el salto va por `if:` de job y no por filtros de ruta, y los nombres de los checks no cambian.

## Decisión
1. **Clasificador.** `scripts/clasificar-cambios.sh` lee rutas por stdin y imprime `solo_docs=true|false` con lista
   blanca: `.planning/**`, `docs/**` salvo `docs/dominio/**`, y los `*.md` de la raíz. Todo lo demás es código,
   incluidos `.claude/**` y cualquier `.md` bajo `apps/`; una lista vacía es código. Se usa `git diff --no-renames`.
2. **CI (`ci.yml`).** Un job `cambios` cuyo paso nunca falla (cualquier error produce `solo_docs=false`). `api` lleva
   `if: ${{ !cancelled() && needs.cambios.outputs.solo_docs != 'true' }}`; `web`, `e2e-preview` y `visual-sitio` llevan
   compuertas explícitas `!cancelled() && needs.<padre>.result == 'success'`. No se confía en el `success()` implícito
   de `if:`, que mira toda la cadena de ancestros (actions/runner#491): con un `cambios` fallido saltaría checks
   requeridos y un salto cuenta como Success (fallo abierto). `guardia` corre siempre. Solo clasifica el PR hacia `dev`;
   el push y el PR hacia `main` corren completos.
3. **Despliegue a dev (`deploy-dev.yml`).** La base es el `head_sha` del último "Despliegue a dev" de push a `dev` en
   iniciar (`max_by(.run_started_at)` entre los completados, así cuenta una re-ejecución de un run viejo), no el SHA
   previo del evento (la concurrencia cancela runs pendientes). Si ese run no terminó en éxito, pudo migrar o desplegar
   la API a medias y se despliega todo (hallazgo de /code-review: con "último exitoso", un revert de solo código tras un
   run fallido dejaba la API de dev en código que ya no está en `dev`). El clasificador se toma de la base
   (`git show <base>:scripts/clasificar-cambios.sh`), igual que en ci.yml. `migraciones` lleva `if:` sobre `cambios` y
   `desplegar-api`, `apps`, `sembrar-e2e`, `e2e` y `sentry` llevan compuertas explícitas sobre `needs.<padre>.result`.
   Si la base falta, no es ancestro, no tiene el clasificador, el diff falla o `cambios` falla, se despliega todo.
4. **Renombre.** El job `api` de deploy-dev pasa a `desplegar-api` para no compartir nombre con el check requerido
   `api` de `main`.

## Consecuencias
- Protección de `dev` y `main`, rulesets, `fusionar-dev.sh`, `promover-prod.sh` y `.claude/` no cambian.
- El push a `dev` sigue corriendo CI completo: la punta de `dev` siempre tiene los checks `api` y `web` de CI.
- Un PR que modifica el clasificador no decide su propio CI: `ci.yml` ejecuta la versión de la base
  (`git show origin/dev:scripts/clasificar-cambios.sh`) y, si la base no la tiene, clasifica `false`. El riesgo residual
  es el mismo que el de editar `ci.yml` (R6 de ADR-009); `guardia` prueba el clasificador.
- `cierre-fase.sh` informa los jobs que corrieron en el despliegue, para que `verificacion.md` cite lo real.

## Alternativas descartadas
- `paths-ignore` / `paths` en `on:`: deja checks requeridos en Pending.
- `dorny/paths-filter`: acción de terceros sin necesidad.
- Saltar pasos dentro de cada job: sigue gastando runners y tiempo de arranque.
- Job agregador `ci-ok`: exige cambiar la protección de ramas.
- `if:` solo en el primer job con cascada implícita: fallo abierto si `cambios` falla.
- `always()`: correría tras cancelaciones.

## Pendientes
- `.claude/get-shit-done/**` cuenta como código a revisar; reconsiderar si las actualizaciones de GSD se vuelven frecuentes.
- Hallazgo previo, diferido y fuera de alcance: `scripts/auditar-github.sh` (`main_ruleset`) exige una regla `update`
  que el ruleset de `main` ya no tiene desde ADR-013.
