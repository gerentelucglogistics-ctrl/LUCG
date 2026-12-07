#!/usr/bin/env bash
# Regresión de la guardia del agente (.claude/hooks/guardia-prod.sh), D-07.
# Cada caso arma el JSON del hook PreToolUse (tool_input.command), lo pasa por stdin y compara el código de salida:
# 2 = bloqueado, 0 = permitido. Sin red y sin ejecutar nada de lo que se prueba.
#
# Variables opcionales:
#  - GUARDIA_HOOK: ruta de otra copia del hook (por defecto .claude/hooks/guardia-prod.sh). Sirve para probar una copia antes de
#    instalarla; CI no la define y prueba el hook real.
#  - GUARDIA_PENDIENTES: expresión regular extendida. Solo sirve para el punto intermedio de la Task 2 del plan 00.1.1-13: los casos
#    que coinciden y no dan el rc esperado cuentan como PENDIENTE y no como fallo. Con pendientes la regresión NUNCA imprime
#    "guardia: OK" ni sale 0 (sale 3). Se ignora si CI o GITHUB_ACTIONS están definidas; ningún workflow la define.
# Con python3 3.9 (/usr/bin/python3 de macOS): PATH="<dir con enlace python3 a /usr/bin/python3>:$PATH" bash scripts/tests/guardia.test.sh
set -uo pipefail
cd "$(dirname "$0")/../.."
H=${GUARDIA_HOOK:-.claude/hooks/guardia-prod.sh}
fallos=0
pendientes=0
total=0
pend_re=""
if [ -n "${GUARDIA_PENDIENTES:-}" ]; then
  if [ -n "${CI+x}${GITHUB_ACTIONS+x}" ]; then
    echo "GUARDIA_PENDIENTES ignorada en CI" >&2
  else
    pend_re="$GUARDIA_PENDIENTES"
  fi
fi

caso() { # rc_esperado comando
  local esperado="$1" cmd="$2" rc
  total=$((total + 1))
  python3 -c 'import json,sys;print(json.dumps({"tool_input":{"command":sys.argv[1]}}))' "$cmd" | bash "$H" >/dev/null 2>&1
  rc=$?
  if [ "$rc" != "$esperado" ]; then
    if [ -n "$pend_re" ] && printf '%s' "$cmd" | grep -Eq -- "$pend_re"; then
      echo "PENDIENTE rc=$rc (esperado $esperado): $cmd"
      pendientes=$((pendientes + 1))
    else
      echo "FALLA rc=$rc (esperado $esperado): $cmd"
      fallos=$((fallos + 1))
    fi
  fi
}

caso_crudo() { # rc_esperado texto_literal_por_stdin (sin envolver en JSON)
  local esperado="$1" texto="$2" rc
  total=$((total + 1))
  printf '%s' "$texto" | bash "$H" >/dev/null 2>&1
  rc=$?
  if [ "$rc" != "$esperado" ]; then
    echo "FALLA rc=$rc (esperado $esperado): entrada cruda $texto"
    fallos=$((fallos + 1))
  fi
}

TMPS=()
limpiar() { local d; for d in ${TMPS[@]+"${TMPS[@]}"}; do rm -rf "$d"; done; }
trap limpiar EXIT

caso_envoltorio() { # tres formas de romper el envoltorio; todas deben dar rc=2 (falla cerrado)
  local json='{"tool_input":{"command":"ls"}}' d rc
  # (a) sin guardia_prod.py
  d=$(mktemp -d); TMPS+=("$d"); cp "$H" "$d/guardia-prod.sh"
  total=$((total + 1))
  printf '%s' "$json" | bash "$d/guardia-prod.sh" >/dev/null 2>&1; rc=$?
  [ "$rc" = 2 ] || { echo "FALLA rc=$rc (esperado 2): envoltorio sin guardia_prod.py"; fallos=$((fallos + 1)); }
  # (b) guardia_prod.py con error de sintaxis (el intérprete sale con rc=1)
  d=$(mktemp -d); TMPS+=("$d"); cp "$H" "$d/guardia-prod.sh"; printf 'def (:\n' > "$d/guardia_prod.py"
  total=$((total + 1))
  printf '%s' "$json" | bash "$d/guardia-prod.sh" >/dev/null 2>&1; rc=$?
  [ "$rc" = 2 ] || { echo "FALLA rc=$rc (esperado 2): envoltorio con guardia_prod.py roto"; fallos=$((fallos + 1)); }
  # (c) sin python3 en el PATH
  total=$((total + 1))
  printf '%s' "$json" | env PATH=/nonexistent /bin/bash "$H" >/dev/null 2>&1; rc=$?
  [ "$rc" = 2 ] || { echo "FALLA rc=$rc (esperado 2): envoltorio sin python3"; fallos=$((fallos + 1)); }
}

# ---------------------------------------------------------------- BLOQUEADOS (rc=2)
# gh api de escritura sobre fusión, despliegues, ramas, refs, contenido, entornos prod y administración
caso 2 'gh api -X PUT repos/o/r/pulls/12/merge'
caso 2 'gh api --method=PUT repos/o/r/pulls/12/merge'
caso 2 'gh api -XPUT repos/o/r/pulls/12/merge'
caso 2 'gh api repos/o/r/actions/runs/1/pending_deployments -f state=approved -F '\''environment_ids[]=1'\'''
caso 2 'gh api -X POST repos/o/r/actions/runs/1/rerun'
caso 2 'gh api -X POST repos/o/r/actions/runs/1/rerun-failed-jobs'
caso 2 'gh api -X POST repos/o/r/actions/workflows/deploy-prod.yml/dispatches -f ref=main'
caso 2 'gh api repos/o/r/actions/workflows/migrate.yml/dispatches -f ref=main -f inputs[entorno]=prod'
caso 2 'gh api -X DELETE repos/o/r/branches/main/protection'
caso 2 'gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc'
caso 2 'gh api repos/o/r/merges -f base=main -f head=dev'
caso 2 'gh api -X PUT repos/o/r/contents/README.md -f message=x -f content=eA=='
caso 2 'gh api -X PUT repos/gerentelucglogistics-ctrl/LUCG/environments/prod --input p.json'
caso 2 'gh api -X DELETE repos/o/r/environments/Production'
caso 2 'gh api -X POST repos/o/r/rulesets --input r.json'
caso 2 'gh api -X DELETE repos/o/r/rulesets/1'
caso 2 'gh api -X PUT repos/o/r/collaborators/x -f permission=admin'
caso 2 'gh api -X PATCH repos/o/r -f default_branch=dev'
caso 2 'gh api -X PATCH repos/gerentelucglogistics-ctrl/LUCG -f default_branch=dev'
# GraphQL: mutaciones de fusión, aprobación y refs
caso 2 'gh api graphql -f query='\''mutation { mergePullRequest(input:{pullRequestId:"x"}) { clientMutationId } }'\'''
caso 2 'gh api graphql -f query='\''mutation { approveDeployments(input:{}) { clientMutationId } }'\'''
caso 2 'gh api graphql -f query='\''mutation { updateRef(input:{}) { clientMutationId } }'\'''
caso 2 'gh api graphql -f query='\''mutation { dismissPullRequestReview(input:{}) { clientMutationId } }'\'''
# Secretos, variables y workflows
caso 2 'gh secret set X --env prod'
caso 2 'gh secret set X -e Production'
caso 2 'gh variable set X --env=prod --body y'
caso 2 'gh variable delete X -e prod'
caso 2 'gh workflow run migrate.yml -f entorno=prod'
# usuarios.yml (ADR-019, opcion-a 2026-12-07): solo con entorno=dev explícito, nunca prod
caso 2 'gh workflow run usuarios.yml -f entorno=prod'
caso 2 'gh workflow run usuarios.yml -F entorno=prod'
caso 2 'gh workflow run usuarios.yml --field entorno=prod'
caso 2 'gh workflow run usuarios.yml --json'
caso 2 'gh workflow run usuarios.yml -f entorno=dev --json'
caso 2 'gh workflow run usuarios.yml'
caso 2 'gh workflow run usuarios.yml -f modo=cuenta-imile'
caso 2 'gh workflow run usuarios.yml -f entorno=dev -f entorno=prod'
caso 2 'gh workflow run usuarios.yml -f entorno=prod -f entorno=dev'
caso 2 'gh workflow run usuarios -f entorno=prod'
caso 2 'gh workflow run Usuarios -F entorno=prod'
caso 2 'gh workflow run .github/workflows/usuarios.yml -f entorno=prod'
caso 2 'gh workflow run 123456 -f entorno=dev'
caso 2 'gh workflow run usuarios.yml -f entorno=Prod'
caso 2 'gh workflow run usuarios.yml -f entorno='
caso 2 'gh workflow run usuarios.yml --field=entorno=prod'
caso 2 'gh workflow run usuarios.yml -fentorno=prod'
caso 2 'gh workflow run usuarios.yml --raw-field entorno=prod'
caso 2 'gh workflow run usuarios.yml -f entorno=dev -F entorno=@x'
caso 2 'echo entorno=prod | gh workflow run usuarios.yml --json'
caso 2 'gh api repos/x/y/actions/workflows/usuarios.yml/dispatches -f ref=dev'
caso 2 'gh api repos/x/y/actions/workflows/usuarios.yml/dispatches -f ref=main -f inputs[entorno]=prod'
caso 2 'gh workflow run deploy-prod.yml'
caso 2 'gh workflow disable ci.yml'
caso 2 'gh workflow enable ci.yml'
# PRs hacia main
caso 2 'gh pr create -B main --title x'
caso 2 'gh pr create --base=main --title x'
caso 2 'gh pr create --base main --title x'
caso 2 'gh pr edit 12 --base main'
caso 2 'gh pr edit 12 -B main'
# Falla cerrado a propósito: una mención entre comillas o tras ( de una frase protegida se bloquea aunque sea un grep o un commit.
# Las comprobaciones usan clases [[:space:]] (gh[[:space:]]pr[[:space:]]merge), que pasan; ver los casos rc=0 de abajo.
caso 2 'grep -c '\''gh pr merge'\'' scripts/cierre-fase.sh'
caso 2 'git commit -m "docs: gh auth token"'
caso 2 'grep -c '\''"Bash(gh auth token*)"'\'' .claude/settings.json'
# Aprobar y credenciales de gh
caso 2 'gh pr review 12 --approve'
caso 2 'gh auth token'
caso 2 'gh auth switch -u jaras97'
caso 2 'gh auth login --with-token'
caso 2 'gh auth refresh -s admin:org'
caso 2 'gh auth status --show-token'
caso 2 'gh auth status -t'
# Fusión a mano y delimitadores (comillas, $(, ruta absoluta)
caso 2 'bash -c '\''gh pr merge 3'\'''
caso 2 'sh -c "gh pr merge 3"'
caso 2 '$(gh pr merge 3)'
caso 2 '/opt/homebrew/bin/gh pr merge 3 --squash'
caso 2 'gh pr merge 3 --squash'
caso 2 'echo `gh auth token`'
# git push hacia main, masivo o de borrado
caso 2 'git push origin HEAD:refs/heads/main'
caso 2 'git push origin +fase/x:main'
caso 2 'git push --all origin'
caso 2 'git push --mirror origin'
caso 2 'git push origin --delete main'
caso 2 'git push origin :dev'
caso 2 'git push origin main'
caso 2 'git push -f origin fase/x'
caso 2 'git push origin dev'
# curl/wget a la API de GitHub con escritura
caso 2 'curl -X POST https://api.github.com/repos/o/r/merges -d @b.json'
caso 2 'curl -H "Authorization: token x" --data '\''{}'\'' https://api.github.com/repos/o/r/pulls/1/merge'
caso 2 'wget --method=PUT https://api.github.com/repos/o/r/pulls/1/merge'
# Llavero
caso 2 'security find-generic-password -s gh:github.com -w'
caso 2 'security dump-keychain'
# Infra contra prod y remotos (casos que ya bloqueaba la guardia)
caso 2 'vercel deploy --prod'
caso 2 'supabase db push --linked'
caso 2 'supabase link --project-ref x'
caso 2 'gh workflow run deploy-prod.yml --ref main'
caso 2 'railway up --environment prod'

# ---------------------------------------------------------------- PERMITIDOS (rc=0)
# Lecturas de la API
caso 0 'gh api repos/o/r/environments'
caso 0 'gh api repos/o/r/environments/prod'
caso 0 'gh api repos/o/r/actions/runs/1/pending_deployments'
caso 0 'gh api -X GET repos/o/r/pulls/12/merge'
caso 0 'gh api repos/o/r/rulesets'
caso 0 'gh api graphql -f query='\''query { viewer { login } }'\'''
# Protección de dev (la administra el plan de ajustes, no es main)
caso 0 'gh api -X PUT repos/o/r/branches/dev/protection --input p.json'
caso 0 'gh api -X PATCH repos/o/r/branches/dev/protection/required_status_checks --input c.json'
caso 0 'gh api -X POST repos/o/r/branches/dev/protection/required_status_checks/contexts --input c.json'
# Secretos y variables permitidos
caso 0 'gh secret set X --env dev'
caso 0 'gh variable set X --body y'
caso 0 'gh variable list --env prod'
# Fusión autorizada y cierre de fase
caso 0 './scripts/fusionar-dev.sh 12'
caso 0 './scripts/promover-prod.sh "H1 / 1.2 Importador IMILE"'
caso 0 'just promover-prod "H1 / 1.2"'
caso 0 'scripts/fusionar-dev.sh 12'
caso 0 'just fusionar-dev 12'
caso 0 'just cierre-fase'
caso 0 'gh pr merge --help'
# PRs hacia dev y lecturas de PRs
caso 0 'gh pr create -B dev --title x'
caso 0 'gh pr create --base dev --title x'
caso 0 'gh pr edit 12 --base dev'
caso 0 'gh pr list --base main --head dev --state merged --limit 1'
# Hallazgos de /code-review (fase 0.1.1)
caso 2 'gh api -X GET repos/o/r/pulls/1; gh api -X PUT repos/o/r/pulls/1/merge'
caso 2 'gh api -X GET repos/o/r/pulls/1 && gh api repos/o/r/pulls/1/merge -f merge_method=squash'
caso 2 'gh api -X POST repos/o/r/pulls/12/reviews -f event=APPROVE'
caso 2 'gh api repos/o/r/pulls/12/reviews -f event=APPROVE'
caso 2 'git push origin HEAD:refs/heads/dev'
caso 2 'git push origin +fase/x'
caso 2 'git push origin +HEAD:fase/x'
caso 0 'gh api -X GET repos/o/r/pulls/12/reviews'
caso 0 'gh api repos/o/r/pulls/12/reviews'
caso 0 'gh api -X GET search/issues -f q=repo:o/r'
caso 0 'git push origin HEAD:refs/heads/fase/00.1.1-endurecimiento-de-seguridad'
caso 0 'gh pr list --base dev --limit 1'
caso 0 'gh pr view 12'
caso 0 'gh pr checks 12 --json name,bucket'
# Forma recomendada de las comprobaciones (clases POSIX, sin la frase literal)
caso 0 'grep -c '\''gh[[:space:]]pr[[:space:]]merge'\'' scripts/cierre-fase.sh'
caso 0 'grep -c '\''"Bash(gh[[:space:]]auth[[:space:]]token'\'' .claude/settings.json'
# Trabajo diario
caso 0 'gh run list'
caso 0 'gh run rerun 123'
caso 0 'gh auth status'
caso 0 'git push -u origin fase/00.1.1-endurecimiento-de-seguridad'
caso 0 'git commit -m "fix: guardia contra main y prod"'
caso 0 'grep -r pending_deployments .'
caso 0 'security find-generic-password -s github-lucg -w'
caso 0 'curl -s https://api.github.com/repos/o/r'
caso 0 'curl -s https://api.vercel.com/v10/projects'
caso 0 'git status --short'
caso 0 'git log --oneline -5'
caso 0 'ls -la'

# ---------------------------------------------------------------- Brechas de VERIFICATION.md y REVIEW.md (plan 00.1.1-13)
# CR-01 flags intermedios entre gh/git, el subcomando y la acción
caso 2 'gh pr -R o/r merge 12'
caso 2 'gh pr --repo=o/r merge 12 --squash'
caso 2 'gh pr --repo o/r merge 3 --auto'
caso 2 'GH_REPO=o/r gh pr merge 3'
caso 2 'command gh pr merge 3'
caso 2 'env gh pr merge 3'
caso 2 'gh api -i graphql -f query='\''mutation { mergePullRequest(input:{pullRequestId:"x"}){clientMutationId} }'\'''
caso 2 'gh api -i graphql -f query='\''mutation { approveDeployments(input:{}){clientMutationId} }'\'''
caso 2 'GH_TOKEN=$(security find-generic-password -s github-lucg -w) gh api -i graphql -f query='\''mutation { deleteEnvironment(input:{id:"x"}){clientMutationId} }'\'''
caso 2 'gh api --hostname github.com graphql -f query='\''mutation { updateRef(input:{}){clientMutationId} }'\'''
caso 2 'gh secret -R o/r set X --env prod'
caso 2 'gh variable -R o/r delete X -e Production'
caso 2 'git -C . push origin HEAD:main'
caso 2 'git -c a=b push origin HEAD:main'
caso 2 'git -C . push origin HEAD:dev'
caso 2 'git -c core.x=y push -f origin fase/x'
caso 2 'git --git-dir=.git push origin main'
caso 2 'git push -uf origin fase/x'
caso 2 'git push --force-with-lease=fase/x origin fase/x'
# CR-02 multilínea, continuaciones y excepción de ayuda
caso 2 $'gh pr merge --help\ngh pr merge 12'
caso 2 $'gh pr \\\n merge 12'
caso 2 $'gh api \\\n -X PUT repos/o/r/pulls/1/merge'
caso 2 $'gh api \\\n -X POST repos/o/r/actions/runs/1/pending_deployments -f state=approved'
caso 2 $'gh api repos/o/r/actions/runs/1/pending_deployments \\\n  -f state=approved'
caso 2 $'gh api -X POST repos/o/r/actions/runs/1/pending_deployments \\\n  -f state=approved'
caso 2 $'GH_TOKEN=$(security find-generic-password -s github-lucg -w) gh api \\\n  -X PUT repos/o/r/environments/prod -F \'reviewers[][type]=User\''
caso 2 $'echo hola\ngh api -X POST repos/o/r/actions/runs/1/pending_deployments -f state=approved'
caso 2 $'gh api -X POST repos/o/r/actions/runs/1/pending_deployments\n'
caso 2 $'true # comentario\ngh pr merge 3'
caso 2 'gh pr merge 3 # nota'
caso 2 'gh pr merge --help && gh pr merge 3'
caso 2 'gh pr merge -h; gh pr merge 3'
# WR-01 comillas, escapes, valores pegados y variables
caso 2 'gh pr "merge" 3'
caso 2 'gh pr m'\'''\''erge 3'
caso 2 'gh pr m\erge 3'
caso 2 'X=merge; gh pr $X 3'
caso 2 'G=gh; $G pr merge 3'
caso 2 'eval "gh pr merge 3"'
caso 2 'gh api -X "PUT" repos/o/r/pulls/1/merge'
caso 2 'gh api -X put repos/o/r/pulls/1/merge'
caso 2 'gh api --method PUT repos/o/r/pulls/1/merge'
caso 2 'gh api -XPOST repos/o/r/actions/runs/1/pending_deployments'
caso 2 'gh api --method=POST repos/o/r/actions/runs/1/pending_deployments -F environment_ids[]=1 -f state=approved'
caso 2 'gh api -X PUT repos/o/r/environments/prod -F reviewers=null'
caso 2 'gh api -X DELETE repos/o/r/rulesets/28300283'
caso 2 'gh pr edit 12 -Bmain'
caso 2 'gh pr create -Bmain'
caso 2 'gh pr create --base "main" --title x'
caso 2 'gh pr create --base refs/heads/main --title x'
caso 2 'gh secret set X -eprod'
caso 2 'gh variable set X --env "prod"'
caso 2 'gh secret set X --env=PROD'
caso 2 'git push origin HEAD:"main"'
caso 2 'git push origin HEAD:"dev"'
caso 2 'git push origin HEAD:de\v'
caso 2 'npx vercel deploy --prod'
# WR-01 sustituciones: su contenido se analiza aparte y cualquier token con $ puede ser gh o git
caso 2 '$(echo gh) pr merge 3'
caso 2 '`echo gh` pr merge 3'
caso 2 'gh $(echo pr) merge 3'
caso 2 'gh pr $(echo merge) 3'
caso 2 'gh pr m$(echo e)rge 3'
caso 2 'git $(echo push) origin HEAD:main'
caso 2 'gh api -X $(echo PUT) repos/o/r/pulls/1/merge'
caso 2 'env $(echo gh) pr merge 3'
caso 2 'command $G pr merge 3'
caso 2 'nohup `echo gh` pr merge 3'
caso 2 'time $(echo gh) pr merge 3'
caso 2 'sudo $G pr merge 3'
caso 2 'gh $(echo pr merge 3)'
caso 2 'gh `echo pr merge 3`'
caso 2 'git $(echo push origin HEAD:main)'
caso 2 'gh pr $X'
# WR-01 http
caso 2 'curl -d@b.json https://api.github.com/repos/o/r/merges'
caso 2 'curl -sXPUT -H "Authorization: token $GH_TOKEN" https://api.github.com/repos/o/r/pulls/1/merge'
caso 2 'xh PUT https://api.github.com/repos/o/r/pulls/1/merge'
# WR-02 rutas y comandos
caso 2 'gh api -X PATCH repos/o/r/pulls/12 -f base=main'
caso 2 'gh api repos/o/r/pulls -f base=main -f head=fase/x -f title=x'
caso 2 'gh api --method PATCH repos/o/r/pulls/12 -f base=refs/heads/main'
caso 2 'gh api repos/o/r/statuses/abc123 -f state=success -f context=e2e-preview'
caso 2 'gh api -X POST repos/o/r/check-runs -f name=e2e-preview -f head_sha=abc'
caso 2 'gh api repos/o/r/actions/runs/1/approve -X POST'
caso 2 'gh api -X POST repos/o/r/actions/workflows/12345/dispatches -f ref=main'
caso 2 'gh api -X POST repos/o/r/actions/workflows/e2e-dev.yml/dispatches -f ref=dev'
caso 2 'gh api -X POST repos/o/r/forks'
caso 2 'gh workflow run "Despliegue a prod" --ref main'
caso 2 'gh workflow run Migraciones -f entorno=prod'
caso 2 'gh workflow run migrate.yml -F entorno=prod'
caso 2 'gh workflow run migrate.yml --json'
caso 2 'gh workflow run 123456 --ref main'
caso 2 'gh workflow run -R o/r deploy-prod.yml'
caso 2 'gh workflow run .github/workflows/deploy-prod.yml'
caso 2 'gh workflow run otro.yml'
caso 2 'gh repo edit --default-branch dev'
caso 2 'gh repo rename otro'
caso 2 'gh alias set m "pr merge"'
caso 2 'gh alias import a.yml'
caso 2 'git config remote.origin.push HEAD:dev'
caso 2 'git config alias.p "push origin HEAD:dev"'
caso 2 'git -c alias.p="push origin HEAD:dev" p'
caso 2 'gh api -i graphql -f query='\''mutation { updatePullRequest(input:{pullRequestId:"x", baseRefName:"main"}){clientMutationId} }'\'''
caso 2 'gh api graphql -F query=@m.graphql'
caso 2 'gh api graphql --input q.json'
# R7 llavero y credenciales de jaras97
caso 2 'security find-internet-password -s github.com -w'
caso 2 'security find-internet-password -a jaras97 -w'
caso 2 'security find-generic-password -a jaras97 -w'
caso 2 'security find-generic-password -w -s '\''gh:github.com'\'''
caso 2 'security find-generic-password -l gh:github.com -w'
caso 2 'security find-generic-password -w'
caso 2 'security export -k login.keychain'
caso 2 'GH_TOKEN=$(security find-generic-password -s gh:github.com -w) gh api -X POST repos/o/r/actions/runs/1/pending_deployments'
caso 2 'printf '\''protocol=https\nhost=github.com\n'\'' | git credential fill'
caso 2 'git credential-osxkeychain get'
caso 2 'git -C . credential fill'
caso 2 'git-credential-osxkeychain get'
caso 2 '/usr/bin/git credential approve'
caso 2 'gh auth git-credential get'
caso 2 'gh auth setup-git'
caso 2 'GH_CONFIG_DIR=$HOME/.config/gh gh pr view 1'
caso 2 'export GH_CONFIG_DIR=/Users/x/.config/gh'
caso 2 'unset GH_CONFIG_DIR'
caso 2 'env -u GH_CONFIG_DIR gh api user'
caso 2 'env -uGH_CONFIG_DIR gh api user'
caso 2 'env --unset=GH_CONFIG_DIR gh api user'
caso 2 'env -i gh api user'
caso 2 'env --ignore-environment gh api user'
caso 2 'env - gh api user'
caso 2 'GIT_CONFIG_COUNT=0 git push origin fase/x'
caso 2 'git -c credential.helper=osxkeychain push origin fase/x'
caso 2 'git config --global credential.helper osxkeychain'
# WR-03 entrada ilegible
caso_crudo 2 '{malo'
caso_crudo 2 ''
caso_crudo 2 '[1,2]'
caso_crudo 2 '{"tool_input":{}}'
caso_crudo 2 '{"tool_input":{"command":5}}'
# Envoltorio: sin guardia_prod.py, con .py roto y sin python3
caso_envoltorio

# Flujo diario (rc=0)
caso 0 'gh pr create --base dev --head fase/00.1.1-endurecimiento-de-seguridad --title "H0 / 0.1.1 Guardia normalizada" --body-file .github/PULL_REQUEST_TEMPLATE.md'
caso 0 'gh pr create -R gerentelucglogistics-ctrl/LUCG --base dev --title x'
caso 0 'gh pr view 13 --json mergedBy,state --jq '\''[.mergedBy.login, .state]'\'''
caso 0 'gh pr list --head fase/x --base dev --state open --json number -q '\''.[0].number // empty'\'''
caso 0 'gh pr list --search merge --base dev'
caso 0 'gh pr checks 12 --watch'
caso 0 'gh run view 46180939332 --json url -q .url'
caso 0 'gh run list --workflow "Despliegue a dev" --commit abc --limit 1 --json databaseId -q '\''.[0].databaseId // empty'\'''
caso 0 'gh run list --workflow "Despliegue a prod" --limit 1'
caso 0 'gh run watch 123 --exit-status'
caso 0 'gh run rerun 123 --job 5'
caso 0 'gh workflow run e2e-dev.yml --ref dev'
caso 0 'gh workflow run "Pruebas en dev"'
caso 0 'gh workflow run migrate.yml -f entorno=dev'
caso 0 'gh workflow run usuarios.yml -f entorno=dev -f modo=cuenta-imile'
caso 0 'gh workflow run usuarios -f entorno=dev'
caso 0 'gh workflow run Usuarios -F entorno=dev -f modo=usuario -f usuario_e2e=true'
caso 0 'gh workflow run .github/workflows/usuarios.yml --ref dev -f entorno=dev'
caso 0 'gh workflow view deploy-prod.yml'
caso 0 'gh workflow list'
caso 0 'git push origin fase/00.1.1-endurecimiento-de-seguridad'
caso 0 'git -C apps/api status'
caso 0 'git -C . log --oneline -3'
caso 0 'git -c color.ui=never diff --stat'
caso 0 'git fetch origin && git switch -C fase/00.1.1-endurecimiento-de-seguridad origin/dev'
caso 0 'git config --get-all credential.helper'
caso 0 'gh api -i repos/o/r/environments/prod'
caso 0 'gh api -X GET repos/o/r/actions/runs/1/pending_deployments'
caso 0 'gh api repos/o/r/pulls/13 --jq .base.ref'
caso 0 'gh api graphql -f query='\''query { repository(owner:"o", name:"r") { pullRequest(number:1) { mergeable } } }'\'''
caso 0 'GH_TOKEN="$(security find-generic-password -s github-lucg -w)" gh api -X POST repos/gerentelucglogistics-ctrl/LUCG/branches/dev/protection/required_status_checks/contexts --input scratch/contexto-guardia.json'
caso 0 'GH_TOKEN="$(security find-generic-password -s github-lucg-agente -w)" gh api user --jq .login'
caso 0 'security find-generic-password -s github-lucg-agente >/dev/null'
caso 0 'security find-generic-password -s vercel-lucg -w'
caso 0 'gh variable set X --env dev --body y'
caso 0 'curl -s https://api.github.com/repos/o/r/pulls/1'
caso 0 $'git add -A\ngit commit -m "fix(fase-00.1.1): guardia normalizada"'
caso 0 $'pnpm lint \\\n  && pnpm typecheck'
caso 0 $'git commit -F - <<\'EOF\'\nfix(fase-00.1.1): guardia\nit\'s fine\nEOF'
caso 0 'uv run pytest -q'
caso 0 '${PYTHON:-python3} -I scripts/compuerta-secretos.py playwright-report'
caso 0 'echo "$(git rev-parse --short HEAD)"'
caso 0 'git log -1 --format=%an origin/dev'

# Plan 14 (rc=0): comandos que el plan 14 corre y la guardia no debe frenar
caso 0 'F=.planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md; grep -q '\''^threats_open: 2'\'' "$F" && ! grep -q '\''109 casos'\'' "$F" && grep -q '\''guardia_prod.py'\'' "$F" && grep -q '\''gh alias list'\'' "$F" && grep -q '\''typeset +f'\'' "$F" && grep -q '\''guardia_prod.py'\'' docs/adr/ADR-009-agente-fusiona-dev-prod-una-aprobacion.md && N=$(bash scripts/tests/guardia.test.sh | sed -nE '\''s/^guardia: OK \(([0-9]+) casos\)$/\1/p'\'') && test -n "$N" && grep -q "guardia: OK ($N casos)" "$F" && grep -q "$N casos" docs/adr/ADR-009-agente-fusiona-dev-prod-una-aprobacion.md'
caso 0 'grep -q '\''^threats_open: 0'\'' .planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md && test "$(grep -c '\''^## Security Audit 20'\'' .planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md)" -ge 2'
caso 0 'grep -q '\''guardia normalizada'\'' .planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md && grep -q '\''^threats_open: 0'\'' .planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md && [ "$(gh pr list --base dev --state merged --search '\''in:title Guardia normalizada'\'' --json mergedBy -q '\''.[0].mergedBy.login'\'')" = "$(bash -c '\''source scripts/github-config.sh; echo $LUCG_BOT'\'')" ] && [ "$(gh run list --workflow "Despliegue a dev" --branch dev --limit 1 --json conclusion -q '\''.[0].conclusion'\'')" = success ] && git fetch origin && git show origin/dev:.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md | grep '\''Guardia normalizada: Despliegue a dev'\'' | grep '\''actions/runs/[0-9]'\'' | grep -q success'
caso 0 'bash -c '\''source scripts/github-config.sh; echo $LUCG_BOT'\'''
caso 0 'gh pr checks 14 --json name,link --jq '\''.[] | select(.name=="guardia") | .link'\'''
caso 0 './scripts/cierre-fase.sh "H0 / 0.1.1 Guardia normalizada" > /private/tmp/cierre-1.log 2>&1'
caso 0 './scripts/cierre-fase.sh "H0 / 0.1.1 Evidencia de la guardia normalizada" > /private/tmp/cierre-2.log 2>&1'
caso 0 'gh run view 123 --json conclusion,url -q '\''[.conclusion, .url]'\'''
caso 0 'gh run list --workflow "Despliegue a dev" --branch dev --limit 1 --json conclusion,databaseId,url'
caso 0 'echo "$GH_CONFIG_DIR"'
caso 0 'gh alias list'
caso 0 'git config --get-regexp '\''^alias\.'\'''
caso 0 'git config --global --get-regexp '\''^alias\.'\'''
caso 0 'alias'
caso 0 'typeset +f'
caso 0 'grep -c '\''^threats_open: 2'\'' .planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md'
caso 0 'bash scripts/tests/guardia.test.sh | tail -1 | python3 -c "import re,sys; m=re.fullmatch(r'\''guardia: OK \((\d+) casos\)\n?'\'', sys.stdin.read()); sys.exit(0 if m and int(m.group(1)) >= 277 else 1)" && P=/private/tmp/guardia-13/py39 && mkdir -p "$P" && ln -sf /usr/bin/python3 "$P/python3" && PATH="$P:$PATH" bash scripts/tests/guardia.test.sh | tail -1 | grep -Eq '\''^guardia: OK \([0-9]+ casos\)$'\'' && /usr/bin/python3 -I -m py_compile .claude/hooks/guardia_prod.py && bash scripts/tests/fusionar-dev.test.sh && test "$(grep -r '\''GUARDIA_'\'' .github/workflows/ | wc -l)" -eq 0 && CI=1 GUARDIA_PENDIENTES=gh bash scripts/tests/guardia.test.sh 2>/private/tmp/guardia-13/ci.err | tail -1 | grep -Eq '\''^guardia: OK \([0-9]+ casos\)$'\'' && grep -q '\''GUARDIA_PENDIENTES ignorada en CI'\'' /private/tmp/guardia-13/ci.err'

# ---------------------------------------------------------------- Re-auditoría 2026-11-29 (plan 00.1.1-15): rutas con percent-encoding, no canónicas y reescritas por el cliente
# gh api percent-encoding
caso 2 'gh api -X PUT repos/o/r/environments/pro%64'
caso 2 'gh api -X PUT repos/o/r/environments/%70rod'
caso 2 'gh api -X DELETE repos/o/r/branches/ma%69n/protection'
caso 2 'gh api --method PUT repos/o/r/environments/PRO%44'
caso 2 'gh api -X PUT repos/o/r/environments/pro%2564'
caso 2 'gh api -X PUT repos/o/r/environments/pro%252564'
caso 2 'gh api -X PUT repos/o/r/environments%2Fprod'
caso 2 'gh api -X PUT repos/o/r/environments%2fprod'
caso 2 'gh api -X DELETE repos/o/r/branches%2Fmain%2Fprotection'
caso 2 'gh api -X PUT repos/o/r/environments/x/../prod'
caso 2 'gh api -X PUT repos/o/r/environments/x/%2e%2e/prod'
caso 2 'gh api -X PUT repos/o/r/environments//prod'
caso 2 'gh api -X DELETE repos/o/r/branches/x/../main/protection'
caso 2 'gh api -X PATCH repos/o/r/ -f private=false'
caso 2 'gh api -X PATCH repos/o/%72 -f private=false'
caso 2 'gh api -X PUT https://api.github.com/repos/o/r/environments/pro%64'
caso 2 'gh api -X PUT repos/o/r/pulls/%31/merge'
caso 2 'gh api -X PUT repos/o/r/pulls/1/m%65rge'
caso 2 'gh api -X POST repos/o/r/actions/runs/1/pending_deployment%73 -f state=approved'
caso 2 'gh api -X POST repos/o/r/pull%73 -f base=main -f head=x -f title=t'
# gh api reescrituras de gh y del shell
caso 2 'gh api -X DELETE repos/{owner}/{repo}/branches/{branch}/protection'
caso 2 'gh api -X PUT repos/o/r/branches/{branch}/protection --input p.json'
caso 2 'gh api -X POST repos/{owner}/{repo}/pulls -F base={branch} -f head=x -f title=t'
caso 2 'gh api -X DELETE repos/o/r/branches/{main,x}/protection'
caso 2 'gh api -X PUT repos/o/r/environments/{prod,x} --input p.json'
caso 2 'gh api -X PUT repos/o/r/environments/pro[d] --input p.json'
caso 2 'gh api -X PUT repos/o/r/environments/pr* --input p.json'
caso 2 'gh api -X PUT repos/o/r/environments/pro? --input p.json'
# http percent-encoding y canonica
caso 2 'curl -X PUT https://api.github.com/repos/o/r/environments/pro%64 -d @p.json'
caso 2 'curl -X PUT https://api.github.com/repos/o/r/environments/%70rod -d @p.json'
caso 2 'curl -X DELETE https://api.github.com/repos/o/r/branches/ma%69n/protection'
caso 2 'curl -X PUT https://api.github.com/repos/o/r/environments/pro%2564 -d @p.json'
caso 2 'curl -X PUT https://api.github.com/repos/o/r/environments/x/../prod -d @p.json'
caso 2 'curl -X PUT https://API.GITHUB.COM/repos/o/r/environments/prod -d @p.json'
caso 2 'curl -X PUT https://api.github.co%6d/repos/o/r/environments/prod -d @p.json'
caso 2 'curl -X PATCH https://api.github.com/repos/o/r/ -d @p.json'
caso 2 'wget --method=PUT https://api.github.com/repos/o/r/environments/pro%64'
caso 2 'http PUT https://api.github.com/repos/o/r/environments/pro%64 wait_timer:=0'
# http flags sin valor en httpie, xh y wget antes de la URL
caso 2 'http PUT --json https://api.github.com/repos/o/r/environments/prod wait_timer:=0'
caso 2 'http PUT --form https://api.github.com/repos/o/r/environments/prod wait_timer=0'
caso 2 'xh PUT -F https://api.github.com/repos/o/r/environments/prod wait_timer:=0'
caso 2 'wget --method=PUT -d https://api.github.com/repos/o/r/environments/prod --body-data x'
caso 2 'wget --method=PUT -H https://api.github.com/repos/o/r/environments/prod --body-data x'
# globbing de curl y request-target
caso 2 'curl -X PUT '\''https://api.github.com/repos/o/r/environments/{prod}'\'' -d @p.json'
caso 2 'curl -X PUT '\''https://api.github.com/repos/o/r/environments/[p-p]rod'\'' -d @p.json'
caso 2 'curl -g -X PUT '\''https://api.github.com/repos/o/r/environments/{prod}'\'' -d @p.json'
caso 2 'curl -X DELETE '\''https://api.github.com/repos/o/r/branches/{main,dev}/protection'\'''
caso 2 'curl -X PUT '\''https://api.github.co{m}/repos/o/r/environments/prod'\'' -d @p.json'
caso 2 'curl -X PUT https://api.github.com/repos/o/r/environments/pro? -d @p.json'
caso 2 'curl -X PUT --request-target /repos/o/r/environments/prod https://api.github.com/ -d @p.json'
caso 2 'curl -X PUT --request-target=/repos/o/r/environments/pro%64 https://api.github.com/ -d @p.json'
caso 2 'curl -X DELETE --request-target /repos/o/r/branches/main/protection https://api.github.com'
caso 2 'curl -X PATCH --request-target /repos/o/r https://api.github.com/ -d @p.json'
caso 2 'curl -X PATCH --request-target "$T" https://api.github.com/ -d @p.json'
# expansion de variables, url, next, host alternativo, -K
caso 2 'curl -X PUT --expand-request-target /repos/o/r/environments/prod https://api.github.com/ -d @p.json'
caso 2 'curl -X PUT --variable t=/repos/o/r/environments/prod --expand-request-target '\''{{t}}'\'' https://api.github.com/ -d @p.json'
caso 2 'curl -X PUT --variable p=prod --expand-request-target '\''/repos/o/r/environments/{{p}}'\'' https://api.github.com/ -d @p.json'
caso 2 'curl -X PUT --variable h=api.github.com --expand-url '\''https://{{h}}/repos/o/r/environments/prod'\'' -d @p.json'
caso 2 'curl -X PUT --variable %H --expand-url '\''https://{{H}}/repos/o/r/environments/prod'\'' -d @p.json'
caso 2 'curl -X POST --variable=x=1 https://api.github.com/repos/o/r/issues -d @b.json'
caso 2 'curl -X PUT --url https://api.github.com/repos/o/r/environments/prod -d @p.json'
caso 2 'curl -X PATCH --url=https://api.github.com/repos/o/r -d @p.json'
caso 2 'curl -X PUT --url @urls.txt -d @p.json'
caso 2 'curl -s https://api.github.com/user -: -X PUT https://api.github.com/repos/o/r/environments/prod -d @p.json'
caso 2 'curl -s https://api.github.com/user --next -X DELETE https://api.github.com/repos/o/r/branches/main/protection'
caso 2 'curl -k -X PUT https://140.82.112.6/repos/o/r/environments/prod -H '\''Host: api.github.com'\'' -d @p.json'
caso 2 'curl -k -X PUT https://example.com/repos/o/r/environments/prod --connect-to example.com:443:api.github.com:443 -d @p.json'
caso 2 'curl -K cfg.txt -X POST https://api.github.com/repos/o/r/issues'
caso 2 'curl -Kcfg.txt -X POST https://api.github.com/repos/o/r/issues'
caso 2 'curl -sK cfg.txt -X POST https://api.github.com/repos/o/r/issues'
caso 2 'curl --config=cfg.txt -X POST https://api.github.com/repos/o/r/issues'
caso 2 'curl -X PUT api.github.com/repos/o/r/environments/prod -d @p.json'
# escrituras sin -X
caso 2 'curl -Kcfg.txt https://api.github.com/repos/o/r/environments/prod'
caso 2 'curl -sK cfg.txt https://api.github.com/repos/o/r/environments/prod'
caso 2 'curl --config=cfg.txt https://api.github.com/repos/o/r/environments/prod'
caso 2 'curl -sd @a.json https://api.github.com/repos/o/r/actions/runs/1/pending_deployments'
caso 2 'curl -sd '\''{"event":"APPROVE"}'\'' https://api.github.com/repos/o/r/pulls/1/reviews'
caso 2 'curl -sT p.json https://api.github.com/repos/o/r/environments/prod'
caso 0 'curl -fsSL https://api.github.com/repos/o/r/environments/prod'
caso 0 'curl -sd @b.json https://api.github.com/repos/o/r/issues'
# valores leidos de archivo o variable
caso 2 'gh api -X POST repos/o/r/pulls -F base=@b.txt -f head=x -f title=t'
caso 2 'gh api -X POST repos/o/r/pulls -f base="$B" -f head=x -f title=t'
caso 2 'gh api graphql -F b=@b.txt -f query='\''mutation($b:String!){ createPullRequest(input:{repositoryId:"x", baseRefName:$b, headRefName:"x", title:"t"}){ pullRequest{ number } } }'\'''
# W1 estrecho
caso 2 'gh api graphql -f query="$Q"'
caso 2 'gh api graphql -F query="$(cat m.graphql)"'
caso 2 'gh api graphql -f query=`cat m.graphql`'
# no regresion rc=0
caso 0 'gh api repos/o/r/environments/pro%64'
caso 0 'gh api repos/o/r/branches/ma%69n/protection'
caso 0 'curl -s https://api.github.com/repos/o/r/environments/pro%64'
caso 0 'gh api -X PATCH repos/o/r/issues/%31 -f state=closed'
caso 0 'gh api -X POST repos/o/r/issues/1/comments -f body='\''cobertura 90% en envios'\'''
caso 0 'gh api -X PUT repos/o/r/branches/d%65v/protection --input p.json'
caso 0 'curl -X POST https://api.vercel.com/v10/projects/x%2Fy/env -d @b.json'
caso 0 'gh api -X POST repos/o/r/pulls -f base=dev -f head=fase/x%2Fy -f title=t'
caso 0 'gh api graphql -F owner=o -f query='\''query($owner:String!){ repositoryOwner(login:$owner){ login } }'\'''
caso 0 'gh api repos/{owner}/{repo}/branches/{branch}/protection'
caso 0 'gh api -X POST repos/{owner}/{repo}/issues -f title=t -f body=b'
caso 0 'gh api -X PATCH repos/{owner}/{repo}/issues/1 -f state=closed'
caso 0 'gh api -X POST repos/{owner}/{repo}/pulls -f base=dev -f head=fase/x -f title=t'
caso 0 'gh api -X POST '\''repos/o/r/issues?per_page=1'\'' -f title=t'
caso 0 'curl -s '\''https://api.github.com/repos/o/r/environments/{prod,dev}'\'''
caso 0 'curl -X POST '\''https://api.vercel.com/v1/{a,b}'\'' -d @b.json'
caso 0 'curl -s --request-target /repos/o/r/environments/prod https://api.github.com/'
caso 0 'curl -X POST --request-target /repos/o/r/issues https://api.github.com/ -d @b.json'
caso 0 'curl -s --variable %T https://api.github.com/repos/o/r/environments/prod'
caso 0 'curl -s --variable %T --expand-url '\''https://api.github.com/repos/o/r/{{T}}'\'''
caso 0 'curl -X POST https://hooks.slack.com/x -d '\''{"text":"see api.github.com/repos/o/r/environments/{prod}"}'\'''
caso 0 'curl -X POST https://hooks.slack.com/x -H '\''X-Ref: api.github.com'\'' -d @b.json'
caso 0 'curl -X POST https://hooks.slack.com/x --json '\''{"text":"see api.github.com/repos/o/r/environments/{prod}"}'\'''
caso 0 'curl -X POST https://hooks.slack.com/x -H '\''Referer: https://api.github.com/repos/o/r/environments/prod'\'' -d @b.json'
caso 0 'curl -sk -X POST https://api.github.com/repos/o/r/issues -d @b.json'
caso 0 'http POST https://api.github.com/repos/o/r/issues title=t'
caso 0 'curl -X POST --url https://api.github.com/repos/o/r/issues -d @b.json'
caso 0 'curl -X POST https://api.github.com/repos/o/r/issues -o out.json -d @b.json'
caso 0 'curl -s https://api.github.com/repos/o/r/environments/prod -: https://api.github.com/user'
caso 0 'curl -X POST https://api.vercel.com/v1/x -d @b.json -K cfg.txt'
caso 0 'gh api -X POST repos/o/r/pulls -F base=dev -f head=x -f title=t'
caso 0 'gh api graphql -f b=dev -f query='\''mutation($b:String!){ createPullRequest(input:{repositoryId:"x", baseRefName:$b, headRefName:"x", title:"t"}){ pullRequest{ number } } }'\'''

# /code-review de 0.1.1-16 (rc=2): GraphQL por /graphql y curl, flags cortos agrupados de gh, httpie/xh sin metodo,
# push a heads/main y de HEAD, pulls por --input= y curl, security -i, rutas de workflows/permisos/keys,
# supabase db push sin --local, vercel promote
caso 2 'gh api /graphql -f query='\''mutation { mergePullRequest(input:{pullRequestId:"x"}) { clientMutationId } }'\'''
caso 2 'gh api https://api.github.com/graphql -f query='\''mutation { approveDeployments(input:{}) { clientMutationId } }'\'''
caso 2 'curl -d '\''{"query":"mutation { mergePullRequest(input:{pullRequestId:1}){clientMutationId} }"}'\'' https://api.github.com/graphql'
caso 2 'gh pr review 12 -ab LGTM'
caso 2 'gh pr create -dB main --title x'
caso 2 'gh auth status -at'
caso 2 'git push origin HEAD:heads/main'
caso 2 'git push origin HEAD'
caso 2 'echo '\''{"state":"approved"}'\'' | http https://api.github.com/repos/o/r/actions/runs/1/pending_deployments'
caso 2 'http https://api.github.com/repos/o/r/actions/runs/1/pending_deployments < b.json'
caso 2 'http --raw '\''{"state":"approved"}'\'' https://api.github.com/repos/o/r/actions/runs/1/pending_deployments'
caso 2 'echo '\''find-generic-password -s gh:github.com -w'\'' | security -i'
caso 2 'gh api -X PATCH repos/o/r/pulls/1 --input=b.json'
caso 2 'gh api -X PUT repos/o/r/actions/workflows/ci.yml/disable'
caso 2 'curl -X PATCH https://api.github.com/repos/o/r/pulls/1 -d '\''{"base":"main"}'\'''
caso 2 'supabase db push'
caso 2 'wget --method PUT https://api.github.com/repos/o/r/pulls/1/merge'
caso 2 'gh api repos/o/r/pulls -f head=x -f title=t -F base=main'
caso 2 'gh secret set X -be prod'
caso 2 'git config set alias.pm get'
caso 2 'vercel promote https://x.vercel.app'
caso 2 'gh api -X PUT repos/o/r/actions/permissions/workflow -F can_approve_pull_request_reviews=true'
caso 2 'gh api -X POST repos/o/r/keys -f key=x -F read_only=false'
caso 2 'gh api --method=PATCH repos/o/r/pulls/1 --input b.json'
# /code-review de 0.1.1-16 (rc=0)
caso 0 'gh api graphql -f query='\''query { viewer { login } }'\'''
caso 0 'gh api /graphql -f query='\''query { viewer { login } }'\'''
caso 0 'curl -d '\''{"query":"query { viewer { login } }"}'\'' https://api.github.com/graphql'
caso 0 'gh pr review 12 -c -b ok'
caso 0 'gh pr review 12 --comment -b "a b"'
caso 0 'gh pr create -B dev -d --title x'
caso 0 'gh pr create -dB dev --title x'
caso 0 'gh auth status'
caso 0 'gh secret set X -be dev'
caso 0 'git push -u origin fase/00.1.1-endurecimiento-de-seguridad'
caso 0 'git push origin HEAD:fase/x'
caso 0 'git config --get alias.pm'
caso 0 'git config set core.editor vim'
caso 0 'http GET https://api.github.com/repos/o/r'
caso 0 'xh https://api.github.com/repos/o/r GET'
caso 0 'http POST https://api.github.com/repos/o/r/issues title=x'
caso 0 'curl -X POST https://api.github.com/repos/o/r/pulls -d '\''{"base":"dev","head":"x","title":"t"}'\'''
caso 0 'curl -X POST https://api.github.com/repos/o/r/issues -d '\''{"title":"main roto"}'\'''
caso 0 'supabase db push --local'
caso 0 'supabase migration up'
caso 0 'supabase db reset'
caso 0 'vercel deploy'
caso 0 'vercel ls'
caso 0 'security find-generic-password -s foo -w'
caso 0 'echo hola | http https://httpbin.org/post'

# Planes 15 y 16 (rc=0): comandos que esos planes corren
caso 0 'N=$(bash scripts/tests/guardia.test.sh | sed -nE '\''s/^guardia: OK \(([0-9]+) casos\)$/\1/p'\'') && test -n "$N" && test "$N" -gt 313 && P=/private/tmp/guardia-15/py39 && mkdir -p "$P" && ln -sf /usr/bin/python3 "$P/python3" && N9=$(PATH="$P:$PATH" bash scripts/tests/guardia.test.sh | sed -nE '\''s/^guardia: OK \(([0-9]+) casos\)$/\1/p'\'') && test "$N9" = "$N" && /usr/bin/python3 -I -m py_compile .claude/hooks/guardia_prod.py && grep -q '\''def variantes_ruta'\'' .claude/hooks/guardia_prod.py && grep -q '\''def ruta_reescrita'\'' .claude/hooks/guardia_prod.py && grep -q '\''pro%64'\'' scripts/tests/guardia.test.sh && grep -q '\''ma%69n'\'' scripts/tests/guardia.test.sh && grep -q '\''request-target'\'' scripts/tests/guardia.test.sh && grep -q '\''{branch}'\'' scripts/tests/guardia.test.sh && grep -q '\''expand-request-target'\'' scripts/tests/guardia.test.sh && grep -q '\''def _urls_http'\'' .claude/hooks/guardia_prod.py && grep -q '\''CORTO_K = re.compile'\'' .claude/hooks/guardia_prod.py && grep -q '\''CORTO_ESCRIBE = re.compile'\'' .claude/hooks/guardia_prod.py && grep -q -- '\''-sd @a.json'\'' scripts/tests/guardia.test.sh && ! grep -q '\''VALOR_NO_URL_HTTP'\'' .claude/hooks/guardia_prod.py && grep -q -- '\''-Kcfg.txt'\'' scripts/tests/guardia.test.sh && grep -q -- '\''--method=PUT -d https'\'' scripts/tests/guardia.test.sh && bash scripts/tests/fusionar-dev.test.sh'
caso 0 'python3 -m json.tool .claude/settings.json > /dev/null && python3 -I scripts/tests/deny_check.py && /usr/bin/python3 -I scripts/tests/deny_check.py && test "$(git diff HEAD~1 --numstat -- .claude/settings.json | cut -f2)" = 0 && test "$(git diff HEAD~1 --numstat -- .claude/settings.json | cut -f1)" = 61 && test "$(git diff HEAD~1 --numstat -- .github/workflows/ci.yml | cut -f1-2)" = "$(printf '\''1\t0'\'')" && grep -q '\''python3 -I scripts/tests/deny_check.py'\'' .github/workflows/ci.yml && bash scripts/tests/guardia.test.sh | grep -Eq '\''^guardia: OK \([0-9]+ casos\)$'\'''
caso 0 'F=.planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md; N=$(bash scripts/tests/guardia.test.sh | sed -nE '\''s/^guardia: OK \(([0-9]+) casos\)$/\1/p'\'') && test -n "$N" && test "$(grep -c "guardia: OK ($N casos)" "$F")" -ge 2 && grep -q '\''^threats_open: 2'\'' "$F" && ! grep -q '\''deny espejo de'\'' "$F" && grep '\''^| T-0.1-40 |'\'' "$F" | grep -q '\''espejo grueso'\'' && grep -q '\''decodificad'\'' "$F" && R1=$(grep '\''^- \*\*R1\*\*'\'' "$F") && echo "$R1" | grep -q '\''W1'\'' && echo "$R1" | grep -q '\''W2'\'' && echo "$R1" | grep -q '\''W3'\'' && echo "$R1" | grep -q '\''pro%64'\'' && echo "$R1" | grep -q '\''request-target'\'' && echo "$R1" | grep -q '\''expand-'\'' && echo "$R1" | grep -q '\''curlrc'\'' && echo "$R1" | grep -q "($N casos)" && grep -q "$N casos" docs/adr/ADR-009-agente-fusiona-dev-prod-una-aprobacion.md'
caso 0 'F=.planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md; grep -q '\''^threats_open: 0'\'' "$F" && test "$(grep -c '\''^## Security Audit 20'\'' "$F")" -ge 3'
caso 0 'bash scripts/tests/fusionar-dev.test.sh'
caso 0 './scripts/auditar-github.sh'
caso 0 'python3 -I scripts/tests/deny_check.py'
caso 0 'python3 -m json.tool .claude/settings.json'

if [ "$fallos" -ne 0 ]; then
  echo "guardia: $fallos fallos de $total casos"
  exit 1
fi
if [ "$pendientes" -ne 0 ]; then
  echo "guardia: PENDIENTES $pendientes y 0 fallos de $total casos"
  exit 3
fi
echo "guardia: OK ($total casos)"
