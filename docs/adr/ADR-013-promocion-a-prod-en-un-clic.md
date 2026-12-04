# ADR-013: Promoción a prod en un clic (enmienda ADR-009)
**Estado:** Aceptada · **Fecha:** 2026-12-04 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- Con ADR-009, cerrar una fase pedía tres pasos humanos con dos cuentas: crear el PR `dev` → `main` y fusionarlo con la
  cuenta LUCG, y aprobar el entorno `prod` con jaras97. En la 1.1 (PR #33) el desarrollador pidió reducirlo al mínimo.
- La regla `main-solo-admin` (restringir actualizaciones de `main` salvo admin) impedía que el bot fusionara.
- La aprobación de jaras97 en el entorno `prod` ya es la compuerta real: sin ella no se migra la base ni se despliega nada.

## Decisión
- El bot lleva `dev` a `main` solo con `scripts/promover-prod.sh` (`just promover-prod "<título>"`), una vez por fase
  cerrada y verificada en dev. El script exige que gh sea el bot, que el PR sea del bot, de `dev` a `main`, en la punta
  de `dev`, con los checks api, web, guardia y visual-sitio en pass o skipping, y fusiona con merge commit
  (`--match-head-commit`) para que `main` y `dev` compartan historia.
- El único paso humano por fase es aprobar el despliegue en el entorno `prod` con jaras97 (revisor único, sin bypass).
- La regla de `main` pasa de «solo admin» a: PR obligatorio (0 aprobaciones), checks requeridos, sin force push y sin
  borrado. Nadie hace push directo a `main`. El cambio lo hace una vez la cuenta LUCG desde la configuración del repo.
- La guardia y el deny siguen bloqueando `gh pr merge` crudo, `gh pr create --base main` crudo, push a `main`, aprobar
  revisiones o despliegues, y escrituras en la administración del repo o en secretos de prod.

## Consecuencias
+ Un clic por fase, con una sola cuenta (jaras97).
+ `main` refleja lo promovido; si jaras97 no aprueba, prod no cambia (queda pendiente hasta aprobar o rechazar).
− Un PR del bot puede llegar a `main` sin revisión humana del diff; la mitigación es la verificación en dev, los checks
  requeridos y la aprobación de prod antes de cualquier migración o despliegue.
− Si se rechaza un despliegue, `main` queda adelante de prod hasta la siguiente aprobación.
