#!/usr/bin/env bash
# Única vía del agente (bot) para llevar dev a main al cerrar una fase (ADR-013).
# Abre (o reutiliza) el PR dev -> main del bot, espera los checks y lo fusiona con merge commit.
# No despliega: deploy-prod.yml queda esperando la aprobación de jaras97 en el entorno prod (el único paso humano).
# Uso: ./scripts/promover-prod.sh "H1 / 1.2 Importador IMILE"
set -euo pipefail
TITULO="${1:?uso: promover-prod.sh \"<título del PR>\"}"
source "$(dirname "${BASH_SOURCE[0]}")/github-config.sh"
ESPERA="${LUCG_ESPERA_SEG:-5}"
INTENTOS="${LUCG_INTENTOS:-30}"
REQUERIDOS=(api web guardia visual-sitio)

fallar() { echo "$*" >&2; exit 1; }

[ "$(gh api user --jq .login)" = "$LUCG_BOT" ] || fallar "gh no está con la cuenta ${LUCG_BOT}; promover-prod solo corre como el bot"
git fetch -q origin dev main
if git diff --quiet origin/main origin/dev; then
  echo "main ya tiene el contenido de dev; nada que promover"
  exit 0
fi

pr_abierto() { gh pr list --head dev --base main --state open --json number -q '.[0].number // empty'; }
if [ -z "$(pr_abierto)" ]; then
  DESDE=$(git log -1 --format=%cI origin/main)
  CAMBIOS=$(git log --first-parent --format='- %s' --since="$DESDE" origin/dev)
  CUERPO=$(printf 'Promoción de dev a prod al cerrar fase (ADR-013). Todo verificado en dev.\n\n%s\n\nEvidencia: `.planning/phases/*/verificacion.md`.\nAl fusionar, deploy-prod.yml espera la aprobación de jaras97 en el entorno `prod`.\n' "$CAMBIOS")
  gh pr create --base main --head dev --title "$TITULO" --body "$CUERPO"
fi
PR=$(pr_abierto)
[ -n "$PR" ] || fallar "No hay PR abierto de dev hacia main"

VISTA=$(gh pr view "$PR" --json baseRefName,headRefName,author,headRefOid,isCrossRepository,isDraft)
campo() { jq -r "$1" <<<"$VISTA"; }
[ "$(campo .baseRefName)" = "main" ] || fallar "El PR #${PR} no apunta a main"
[ "$(campo .headRefName)" = "dev" ] || fallar "El PR #${PR} no sale de dev"
[ "$(campo .author.login)" = "$LUCG_BOT" ] || fallar "El PR #${PR} no lo abrió el bot; ciérralo o fusiónalo a mano"
[ "$(campo .isCrossRepository)" = "false" ] || fallar "El PR #${PR} viene de otro repositorio"
[ "$(campo .isDraft)" = "false" ] || fallar "El PR #${PR} es borrador"
SHA=$(campo .headRefOid)
[ "$SHA" = "$(git rev-parse origin/dev)" ] || fallar "El PR #${PR} no está en la punta de dev; vuelve a correr"

for _ in $(seq 1 "$INTENTOS"); do
  [ "$(gh pr checks "$PR" --json name 2>/dev/null | jq length 2>/dev/null || echo 0)" -gt 0 ] && break
  sleep "$ESPERA"
done
gh pr checks "$PR" --watch >/dev/null 2>&1 || true
CHECKS=$(gh pr checks "$PR" --json name,bucket)
for nombre in "${REQUERIDOS[@]}"; do
  # Un mismo nombre puede salir dos veces (p. ej. visual-sitio en pass y en skipping): basta que ninguno falle.
  malos=$(jq -r --arg n "$nombre" '[.[] | select(.name == $n) | .bucket | select(. != "pass" and . != "skipping")] | join(",")' <<<"$CHECKS")
  hay=$(jq -r --arg n "$nombre" '[.[] | select(.name == $n)] | length' <<<"$CHECKS")
  [ "$hay" -gt 0 ] || fallar "falta el check ${nombre}; no se fusiona"
  [ -z "$malos" ] || fallar "El check ${nombre} está en ${malos}; no se fusiona"
done

# Merge commit (no squash): main y dev comparten historia y el siguiente PR solo trae lo nuevo.
gh pr merge "$PR" --merge --match-head-commit "$SHA"
MERGE_SHA=$(gh pr view "$PR" --json mergeCommit -q .mergeCommit.oid)

RUN=""
for _ in $(seq 1 18); do
  RUN=$(gh run list --workflow "Despliegue a prod" --commit "$MERGE_SHA" --limit 1 --json databaseId -q '.[0].databaseId // empty')
  [ -n "$RUN" ] && break
  sleep 10
done

cat <<MSG

PR #${PR} fusionado en main (${MERGE_SHA:0:7}).
Único paso humano: con jaras97, aprobar el entorno prod en
  https://github.com/${LUCG_REPO}/actions/runs/${RUN:-<no apareció; revisa Actions>}
  (Review deployments -> prod -> Approve and deploy)
MSG
