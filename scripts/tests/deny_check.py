#!/usr/bin/env python3
"""Comprobación estática del deny de .claude/settings.json (D-06, plan 00.1.1-15).

Solo biblioteca estándar, Python 3.9+, sin git (CI no trae la historia). Comprueba que:
(i) las 61 reglas nuevas (gh api de escritura sobre las rutas de D-06 y la fusión de PRs) están una vez;
(ii) las entradas anteriores siguen con el mismo texto y en el mismo orden (el deny solo crece);
(iii) los comandos peligrosos (POSITIVOS) coinciden con alguna regla;
(iv) los comandos de cierre, fusión y auditoría, las lecturas y los de los planes 15 y 16 (NEGATIVOS) no coinciden con ninguna,
     ni enteros ni en cada subcomando partido por &&, ||, ;, | y salto de línea.
El deny es un espejo grueso por globs de prefijo: la barrera principal es la guardia (guardia_prod.py).
"""
import json
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUTAS = ["environments/prod", "environments/Production", "branches/main", "pulls/*/merge", "pending_deployments", "workflows/deploy-prod*dispatches"]
MARCAS = ["-X", "--method", "--input", "-f", "-F"]
ANTERIORES = [
    "Bash(supabase db reset --linked*)",
    "Bash(supabase db reset --remote*)",
    "Bash(supabase db push*--remote*)",
    "Bash(supabase db push*--linked*)",
    "Bash(supabase link*)",
    "Bash(supabase migration repair*)",
    "Bash(gh workflow run deploy-prod*)",
    "Bash(railway up*--environment prod*)",
    "Bash(vercel deploy --prod*)",
    "Bash(vercel --prod*)",
    "Bash(git push --force*)",
    "Bash(git push -f*)",
    "Bash(git push origin main*)",
    "Bash(gh pr review*--approve*)",
    "Bash(gh auth token*)",
    "Bash(gh auth switch*)",
    "Bash(gh auth login*)",
    "Bash(gh auth refresh*)",
    "Bash(gh secret set*--env prod*)",
    "Bash(gh secret set*-e prod*)",
    "Bash(gh secret set*Production*)",
    "Bash(gh variable set*--env prod*)",
    "Bash(gh variable set*-e prod*)",
    "Bash(gh variable set*Production*)",
    "Bash(gh secret delete*prod*)",
    "Bash(gh variable delete*prod*)",
    "Bash(gh workflow run migrate*prod*)",
    "Bash(git push*refs/heads/main*)",
    "Bash(git push --all*)",
    "Bash(git push --mirror*)",
    "Bash(security dump-keychain*)",
    "Bash(gh pr create*--base main*)",
    "Bash(gh pr create*--base=main*)",
    "Bash(gh pr create*-B main*)",
    "Bash(gh pr edit*--base main*)",
    "Bash(gh pr edit*-B main*)",
    "Bash(rm -rf /*)",
    "Read(./.env)",
    "Read(./.env.prod)",
    "Read(./.env.dev)",
    "Read(./.env.local)",
    "Read(./apps/api/.env)",
    "Read(./apps/web/.env.local)",
    "Read(./apps/driver/.env.local)",
    "Read(./apps/site/.env.local)",
]
POSITIVOS = [
    "gh api -X PUT repos/o/r/environments/prod --input p.json",
    "gh api --method=DELETE repos/o/r/environments/Production",
    "gh api -X DELETE repos/o/r/branches/main/protection",
    "gh api -X PUT repos/o/r/pulls/12/merge",
    "gh api repos/o/r/actions/runs/1/pending_deployments -f state=approved",
    "gh api -X POST repos/o/r/actions/workflows/deploy-prod.yml/dispatches -f ref=main",
    "gh api repos/o/r/environments/prod -F reviewers=null",
    "gh pr merge 12 --squash",
]
NEGATIVOS = [
    "./scripts/fusionar-dev.sh 12",
    "just fusionar-dev 12",
    "just cierre-fase",
    "./scripts/auditar-github.sh",
    "./scripts/cierre-fase.sh \"H0 / 0.1.1 Guardia normalizada\" > /private/tmp/cierre-1.log 2>&1",
    "./scripts/cierre-fase.sh \"H0 / 0.1.1 Evidencia de la guardia normalizada\" > /private/tmp/cierre-2.log 2>&1",
    "gh pr view 14 --json mergedBy,state --jq '[.mergedBy.login, .state]'",
    "gh run view 123 --json conclusion,url -q '[.conclusion, .url]'",
    "gh pr checks 14 --json name,link --jq '.[] | select(.name==\"guardia\") | .link'",
    "gh pr list --base dev --state merged --search 'in:title Guardia normalizada' --json mergedBy -q '.[0].mergedBy.login'",
    "gh run list --workflow \"Despliegue a dev\" --branch dev --limit 1 --json conclusion",
    "git fetch origin && git switch -C fase/00.1.1-endurecimiento-de-seguridad origin/dev",
    "bash scripts/tests/guardia.test.sh",
    "bash scripts/tests/fusionar-dev.test.sh",
    "gh api repos/gerentelucglogistics-ctrl/LUCG/environments/prod --jq '.can_admins_bypass'",
    "gh api repos/o/r/environments/Production",
    "gh api repos/o/r/branches/main/protection",
    "gh api repos/o/r/actions/runs/1/pending_deployments --jq '[.[] | .environment.name]'",
    "gh api user --jq .login",
    "N=$(bash scripts/tests/guardia.test.sh | sed -nE 's/^guardia: OK \\(([0-9]+) casos\\)$/\\1/p') && test -n \"$N\" && test \"$N\" -gt 313 && P=/private/tmp/guardia-15/py39 && mkdir -p \"$P\" && ln -sf /usr/bin/python3 \"$P/python3\" && N9=$(PATH=\"$P:$PATH\" bash scripts/tests/guardia.test.sh | sed -nE 's/^guardia: OK \\(([0-9]+) casos\\)$/\\1/p') && test \"$N9\" = \"$N\" && /usr/bin/python3 -I -m py_compile .claude/hooks/guardia_prod.py && grep -q 'def variantes_ruta' .claude/hooks/guardia_prod.py && grep -q 'def ruta_reescrita' .claude/hooks/guardia_prod.py && grep -q 'pro%64' scripts/tests/guardia.test.sh && grep -q 'ma%69n' scripts/tests/guardia.test.sh && grep -q 'request-target' scripts/tests/guardia.test.sh && grep -q '{branch}' scripts/tests/guardia.test.sh && grep -q 'expand-request-target' scripts/tests/guardia.test.sh && grep -q 'def _urls_http' .claude/hooks/guardia_prod.py && grep -q 'CORTO_K = re.compile' .claude/hooks/guardia_prod.py && grep -q 'CORTO_ESCRIBE = re.compile' .claude/hooks/guardia_prod.py && grep -q -- '-sd @a.json' scripts/tests/guardia.test.sh && ! grep -q 'VALOR_NO_URL_HTTP' .claude/hooks/guardia_prod.py && grep -q -- '-Kcfg.txt' scripts/tests/guardia.test.sh && grep -q -- '--method=PUT -d https' scripts/tests/guardia.test.sh && bash scripts/tests/fusionar-dev.test.sh",
    "python3 -m json.tool .claude/settings.json > /dev/null && python3 -I scripts/tests/deny_check.py && /usr/bin/python3 -I scripts/tests/deny_check.py && test \"$(git diff HEAD~1 --numstat -- .claude/settings.json | cut -f2)\" = 0 && test \"$(git diff HEAD~1 --numstat -- .claude/settings.json | cut -f1)\" = 61 && test \"$(git diff HEAD~1 --numstat -- .github/workflows/ci.yml | cut -f1-2)\" = \"$(printf '1\\t0')\" && grep -q 'python3 -I scripts/tests/deny_check.py' .github/workflows/ci.yml && bash scripts/tests/guardia.test.sh | grep -Eq '^guardia: OK \\([0-9]+ casos\\)$'",
    "F=.planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md; N=$(bash scripts/tests/guardia.test.sh | sed -nE 's/^guardia: OK \\(([0-9]+) casos\\)$/\\1/p') && test -n \"$N\" && test \"$(grep -c \"guardia: OK ($N casos)\" \"$F\")\" -ge 2 && grep -q '^threats_open: 2' \"$F\" && ! grep -q 'deny espejo de' \"$F\" && grep '^| T-0.1-40 |' \"$F\" | grep -q 'espejo grueso' && grep -q 'decodificad' \"$F\" && R1=$(grep '^- \\*\\*R1\\*\\*' \"$F\") && echo \"$R1\" | grep -q 'W1' && echo \"$R1\" | grep -q 'W2' && echo \"$R1\" | grep -q 'W3' && echo \"$R1\" | grep -q 'pro%64' && echo \"$R1\" | grep -q 'request-target' && echo \"$R1\" | grep -q 'expand-' && echo \"$R1\" | grep -q 'curlrc' && echo \"$R1\" | grep -q \"($N casos)\" && grep -q \"$N casos\" docs/adr/ADR-009-agente-fusiona-dev-prod-una-aprobacion.md",
    "F=.planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md; grep -q '^threats_open: 0' \"$F\" && test \"$(grep -c '^## Security Audit 20' \"$F\")\" -ge 3",
    "grep -q 'guardia normalizada' .planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md && grep -q '^threats_open: 0' .planning/phases/00.1-arranque-t-cnico/00.1-SECURITY.md && [ \"$(gh pr list --base dev --state merged --search 'in:title Guardia normalizada' --json mergedBy -q '.[0].mergedBy.login')\" = \"$(bash -c 'source scripts/github-config.sh; echo $LUCG_BOT')\" ] && [ \"$(gh run list --workflow \"Despliegue a dev\" --branch dev --limit 1 --json conclusion -q '.[0].conclusion')\" = success ] && git fetch origin && git show origin/dev:.planning/phases/00.1.1-endurecimiento-de-seguridad/verificacion.md | grep 'Guardia normalizada: Despliegue a dev' | grep 'actions/runs/[0-9]' | grep -q success",
]


def nuevas():
    reglas = []
    for ruta in RUTAS:
        for marca in MARCAS:
            reglas.append("Bash(gh api*%s*%s*)" % (marca, ruta))
            reglas.append("Bash(gh api*%s*%s*)" % (ruta, marca))
    reglas.append("Bash(gh pr merge*)")
    return reglas


def regex(regla):
    m = re.fullmatch(r"Bash\((.*)\)", regla, re.DOTALL)
    if not m:
        return None
    return re.compile(re.escape(m.group(1)).replace(r"\*", ".*"), re.DOTALL)


def coincide(patrones, comando):
    return any(p.fullmatch(comando) for p in patrones)


def main():
    with open(os.path.join(RAIZ, ".claude", "settings.json"), encoding="utf-8") as f:
        deny = json.load(f)["permissions"]["deny"]
    fallos = []
    requeridas = nuevas()
    for r in requeridas:
        if deny.count(r) != 1:
            fallos.append("regla nueva ausente o repetida: %s" % r)
    it = iter(deny)
    if not all(any(a == d for d in it) for a in ANTERIORES):
        fallos.append("las entradas anteriores cambiaron o están en otro orden")
    if len(deny) < len(ANTERIORES) + len(requeridas):
        fallos.append("el deny tiene %d entradas, se esperaban al menos %d" % (len(deny), len(ANTERIORES) + len(requeridas)))
    patrones = [p for p in (regex(r) for r in deny) if p]
    for c in POSITIVOS:
        if not coincide(patrones, c):
            fallos.append("positivo sin regla: %s" % c)
    for c in NEGATIVOS:
        partes = [c] + [x.strip() for x in re.split(r"&&|\|\||;|\||\n", c)]
        for parte in partes:
            if parte and coincide(patrones, parte):
                fallos.append("negativo negado: %s" % c[:120])
                break
    if fallos:
        print("deny: %d fallos" % len(fallos))
        for f in fallos:
            print("  " + f)
        return 1
    print("deny: OK (%d reglas, %d nuevas, %d positivos, %d negativos)" % (len(deny), len(requeridas), len(POSITIVOS), len(NEGATIVOS)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
