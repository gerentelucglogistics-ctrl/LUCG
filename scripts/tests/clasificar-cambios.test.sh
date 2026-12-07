#!/usr/bin/env bash
# Regresión sin red de scripts/clasificar-cambios.sh (fase 01.4.1, ADR-017).
# Lista blanca de documentación; todo lo demás (o lo dudoso) es código: falla cerrado.
set -uo pipefail
RAIZ="$(cd "$(dirname "$0")/../.." && pwd)"
SCRIPT="${RAIZ}/scripts/clasificar-cambios.sh"
fallos=0

verificar() { # nombre esperado salida
  if [ "$3" != "solo_docs=$2" ]; then
    echo "FALLA $1: salida '$3' (esperado solo_docs=$2)"; fallos=$((fallos + 1))
  fi
}

caso() { # nombre esperado [rutas...]
  local nombre="$1" esperado="$2" salida; shift 2
  salida=$(printf '%s\n' "$@" | bash "$SCRIPT" 2>&1)
  verificar "$nombre" "$esperado" "$salida"
}

caso_vacio() { # nombre esperado (sin ninguna línea)
  local salida
  salida=$(printf '' | bash "$SCRIPT" 2>&1)
  verificar "$1" "$2" "$salida"
}

caso_opts() { # nombre esperado evento base ruta
  local salida
  salida=$(printf '%s\n' "$5" | bash "$SCRIPT" --evento "$3" --base "$4" 2>&1)
  verificar "$1" "$2" "$salida"
}

caso_grande() { # nombre esperado plantilla [opciones...]
  local nombre="$1" esperado="$2" plantilla="$3" salida rc; shift 3
  salida=$(
    set -o pipefail
    seq 1 5000 | sed "s|^|${plantilla}_|; s|\$|.md|" | bash "$SCRIPT" "$@" 2>&1
  )
  rc=$?
  verificar "$nombre" "$esperado" "$salida"
  [ "$rc" = 0 ] || { echo "FALLA ${nombre}: la tubería salió ${rc}"; fallos=$((fallos + 1)); }
}

caso_rc() { # nombre rc_esperado [argumentos...]
  local nombre="$1" rc_esp="$2" salida rc; shift 2
  salida=$(bash "$SCRIPT" "$@" 2>/dev/null </dev/null)
  rc=$?
  [ "$rc" = "$rc_esp" ] || { echo "FALLA ${nombre}: rc=${rc} (esperado ${rc_esp})"; fallos=$((fallos + 1)); }
  [ -z "$salida" ] || { echo "FALLA ${nombre}: stdout no vacío: ${salida}"; fallos=$((fallos + 1)); }
}

# Documentación pura
caso "planning" true ".planning/STATE.md" ".planning/phases/01.4/verificacion.md"
caso "docs" true "docs/adr/ADR-017-x.md" "docs/legal/riesgos.md" "docs/glosario.md"
caso "md de la raiz" true "README.md" "CLAUDE.md"
caso "mezcla de docs" true ".planning/STATE.md" "docs/glosario.md" "README.md"

# Código (o dudoso)
caso "dominio" false "docs/dominio/estados.md"
caso "skills" false ".claude/skills/imile-conector/SKILL.md"
caso "gsd" false ".claude/get-shit-done/workflows/x.md"
caso "claude settings" false ".claude/settings.json"
caso "md bajo apps" false "apps/api/tests/fixtures/imile/README.md"
caso "agents del sitio" false "apps/site/AGENTS.md"
caso "docs y workflow" false ".planning/STATE.md" ".github/workflows/ci.yml"
caso "script" false "scripts/fusionar-dev.sh"
caso "migracion" false "supabase/migrations/x.sql"
caso "lockfile" false "pnpm-lock.yaml"
caso "justfile" false "justfile"
caso "package.json" false "package.json"
caso "pyproject" false "apps/api/pyproject.toml"
caso "e2e" false "e2e/x.spec.ts"
caso "mezcla codigo y docs" false "apps/api/app/x.py" "docs/x.md"
caso "ruta citada" false '".planning/ñ.md"'
caso_vacio "lista vacia" false
caso "solo lineas vacias" false "" ""

# Un archivo movido de código a docs/ solo aparece con su ruta vieja si el diff lleva --no-renames: los dos
# workflows deben conservarlo (hallazgo de /code-review).
for wf in ci.yml deploy-dev.yml; do
  grep -q -- 'diff --no-renames --name-only' "${RAIZ}/.github/workflows/${wf}" ||
    { echo "FALLA ${wf}: el diff del clasificador no lleva --no-renames"; fallos=$((fallos + 1)); }
done

# Opciones de evento y base
caso_opts "pr a dev docs" true pull_request dev ".planning/x.md"
caso_opts "pr a main" false pull_request main ".planning/x.md"
caso_opts "push" false push "" ".planning/x.md"
caso_opts "pr a dev codigo" false pull_request dev "apps/api/app/x.py"

# Errores de uso
caso_rc "opcion desconocida" 2 --otra
caso_rc "evento sin valor" 2 --evento

# Entradas grandes (más de 64 KB) bajo pipefail: sin SIGPIPE
caso_grande "grande codigo" false "apps/api/app/modulo_con_nombre_largo"
caso_grande "grande compuerta" false ".planning/fase/nota_con_nombre_largo" --evento pull_request --base main
caso_grande "grande docs" true ".planning/fase/nota"

if [ "$fallos" -eq 0 ]; then
  echo "clasificar-cambios: OK"
  exit 0
fi
echo "clasificar-cambios: ${fallos} fallas"
exit 1
