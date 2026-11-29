#!/usr/bin/env python3
# ruff: noqa: E501, UP036
# E501: las líneas largas son reglas y mensajes legibles de una sola pieza. UP036: el motor corre fuera de apps/api, con el
# python3 del PATH (puede ser 3.9), y debe fallar cerrado en vez de lanzar un error de sintaxis si el intérprete es más viejo.
"""Guardia del agente (hook PreToolUse de Bash), ADR-009 y D-04/D-07.

El agente (bot) fusiona a dev solo con scripts/fusionar-dev.sh; no fusiona, aprueba ni administra main ni prod, y no lee las
credenciales de jaras97. Esta guardia evalúa el comando NORMALIZADO, no el texto crudo:

- une las continuaciones ``\\<salto>`` y trata cada salto de línea como separador de comandos;
- saca el contenido de ``$(...)`` y de backticks y lo analiza aparte (en la línea exterior queda el marcador ``$SUB``);
- tokeniza con shlex (quita comillas y escapes: ``m''erge``, ``"main"``, ``HEAD:de\\v``) y parte en segmentos por ``; & | ( )``;
- reglas por herramienta (gh, git, security, curl...) sobre los tokens, tolerantes a flags globales y valores pegados;
- cualquier token con ``$`` puede ser gh o git (comodín): falla cerrado.

Falla cerrado: entrada ilegible, error interno o comando que no se puede evaluar terminan con salida 2 (bloqueado).
Requiere Python >= 3.9 y solo usa la biblioteca estándar. No es una frontera de seguridad: código ejecutado desde archivos,
alias o funciones del shell no se ven (R1). Regresión: scripts/tests/guardia.test.sh
"""
import json
import os
import re
import shlex
import sys

MENSAJE = "Bloqueado: {}. Prod y main los maneja el desarrollador; dev se fusiona con scripts/fusionar-dev.sh."
MAX_PROFUNDIDAD = 4
SUB = "$SUB"
LISTO = "escribe el subcomando de gh/git literal, sin sustituciones ni variables"
ASIGNACION = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SEPARADORES = re.compile(r"^[;&|()]+$")

# Flags de gh y git que llevan valor (modo (i) de posicionales).
VALOR_GH = frozenset(
    "-R --repo -X --method -H --header -f -F --field --raw-field --input -q --jq -t --template --hostname -e --env -b --body "
    "-B --base --head -T --title -l --label -a --assignee -m --milestone -r --reviewer -S --search -s --state -L --limit "
    "-w --workflow -c --commit -u --user --json --ref -j --job --branch --cache -p --preview".split()
)
VALOR_GIT = frozenset(
    "-C -c --git-dir --work-tree --namespace --config-env --super-prefix -o --push-option --repo --receive-pack --exec".split()
)

ESCRITURA = ("POST", "PUT", "PATCH", "DELETE")
RUTAS_PROTEGIDAS = [
    re.compile(p)
    for p in (
        r"pulls/\d+/(merge|reviews)",
        r"actions/runs/\d+/(pending_deployments|rerun|rerun-failed-jobs|deployment_protection_rule|approve)",
        r"actions/workflows/[^/]+/dispatches",
        r"branches/main",
        r"git/refs",
        r"/merges",
        r"/contents/",
        r"environments/(prod|production)",
        r"/rulesets",
        r"/collaborators",
        r"/statuses/",
        r"/check-runs",
        r"/check-suites",
        r"/forks",
        r"^repos/[^/]+/[^/]+$",
    )
]
RUTA_PULLS = re.compile(r"^repos/[^/]+/[^/]+/pulls(/\d+)?$")
GRAPHQL_PELIGROSAS = (
    "mergepullrequest", "enablepullrequestautomerge", "approvedeployments", "rejectdeployments", "mergebranch", "updateref",
    "updaterefs", "createcommitonbranch", "createref", "deleteref", "branchprotectionrule", "ruleset", "environment",
    "addpullrequestreview", "submitpullrequestreview", "dismisspullrequestreview", "updaterepository",
)
WORKFLOWS_DEV = frozenset(
    ("ci.yml", "ci", "e2e-dev.yml", "pruebas en dev", "deploy-dev.yml", "despliegue a dev", "salud.yml", "salud diaria")
)
WORKFLOWS_MIGRAR = frozenset(("migrate.yml", "migraciones"))


def bloquear(motivo):
    print(MENSAJE.format(motivo), file=sys.stderr)
    sys.exit(2)


def leer_comando():
    """WR-03: la entrada debe ser {"tool_input": {"command": <str>}}; cualquier otra forma bloquea."""
    try:
        datos = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        datos = None
    entrada = datos.get("tool_input") if isinstance(datos, dict) else None
    comando = entrada.get("command") if isinstance(entrada, dict) else None
    if not isinstance(comando, str):
        bloquear("la guardia no pudo leer el comando")
    return comando


# ------------------------------------------------------------------------------------------------- normalización
def _cierre_parentesis(texto, inicio):
    """Índice del ')' que cierra el '(' en inicio-1 (anidamiento balanceado), o -1."""
    nivel = 1
    for i in range(inicio, len(texto)):
        if texto[i] == "(":
            nivel += 1
        elif texto[i] == ")":
            nivel -= 1
            if nivel == 0:
                return i
    return -1


def extraer_sustituciones(texto):
    """Saca cada $(...) y cada par de backticks; devuelve (exterior con '$SUB', [contenidos]). Sin cerrar: falla cerrado."""
    exterior = []
    contenidos = []
    i = 0
    n = len(texto)
    while i < n:
        if texto.startswith("$(", i):
            fin = _cierre_parentesis(texto, i + 2)
            contenidos.append(texto[i + 2 :] if fin < 0 else texto[i + 2 : fin])
            exterior.append(SUB)
            i = n if fin < 0 else fin + 1
        elif texto[i] == "`":
            fin = texto.find("`", i + 1)
            contenidos.append(texto[i + 1 :] if fin < 0 else texto[i + 1 : fin])
            exterior.append(SUB)
            i = n if fin < 0 else fin + 1
        else:
            exterior.append(texto[i])
            i += 1
    return "".join(exterior), contenidos


def _tokenizar(texto):
    try:
        lex = shlex.shlex(texto, posix=True, punctuation_chars=";&|()<>")
        lex.whitespace_split = True
        lex.commenters = ""
        return list(lex)
    except ValueError:
        # Comillas sin cerrar (heredocs con apóstrofos): respaldo crudo, falla cerrado.
        crudo = re.sub(r"['\"\\]", "", texto)
        tokens = []
        for parte in re.split(r"([;&|()]+)", crudo):
            if SEPARADORES.match(parte):
                tokens.append(parte)
            else:
                tokens.extend(t for t in re.split(r"[\s<>]+", parte) if t)
        return tokens


def normalizar(texto):
    """Devuelve (segmentos, contenidos_de_sustituciones); cada segmento es una lista de tokens."""
    texto = re.sub(r"\\\r?\n", " ", texto)
    exterior, contenidos = extraer_sustituciones(texto)
    exterior = re.sub(r"\r\n|\r|\n", " ; ", exterior)
    segmentos = [[]]
    for token in _tokenizar(exterior):
        if SEPARADORES.match(token):
            segmentos.append([])
        else:
            segmentos[-1].append(token)
    return [s for s in segmentos if s], contenidos


# ------------------------------------------------------------------------------------------------- utilidades de reglas
def comodin(token):
    return "$" in token or "`" in token


def limpiar(token):
    return re.sub(r"[^A-Za-z0-9_-]+$", "", token).lower()


def posicionales(tokens, tabla, modo):
    """No-flags de tokens. Modo 'i': los flags de la tabla toman valor; 'ii': ninguno; 'iii': todos salvo --x=v y pegados."""
    pos = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith("-") and len(t) > 1:
            toma = (t.startswith("--") and "=" not in t) or len(t) == 2
            if toma and (modo == "iii" or (modo == "i" and t in tabla)):
                i += 1
        else:
            pos.append(t)
        i += 1
    return pos


def valores(tokens, cortos, largos):
    """Valores de un flag en todas sus formas (--x v, --x=v, -X v, -Xv, -X=v), en minúsculas y sin refs/heads/."""
    salida = []
    for i, t in enumerate(tokens):
        siguiente = tokens[i + 1] if i + 1 < len(tokens) else None
        if t.startswith("--"):
            nombre, igual, valor = t.partition("=")
            if nombre in largos:
                if igual:
                    salida.append(valor)
                elif siguiente is not None:
                    salida.append(siguiente)
        elif t.startswith("-") and len(t) > 1:
            for c in cortos:
                if t == c:
                    if siguiente is not None:
                        salida.append(siguiente)
                elif t.startswith(c):
                    salida.append(t[len(c) :].lstrip("="))
    return [v.lower().replace("refs/heads/", "") for v in salida]


def ruta_protegida(ruta):
    """True si la ruta de la API de GitHub es una de las que el agente nunca escribe."""
    ruta = re.sub(r"^https?://(api|uploads)\.github\.com/", "", ruta.lower()).lstrip("/").split("?")[0]
    return any(p.search(ruta) for p in RUTAS_PROTEGIDAS)


# ------------------------------------------------------------------------------------------------- gh
def _campos_base_main(tokens):
    return any(v == "base=main" for v in valores(tokens, ["-f", "-F"], ["--field", "--raw-field"]))


def _metodos(tokens):
    metodos = []
    for i, t in enumerate(tokens):
        if t in ("-X", "--method", "--request") and i + 1 < len(tokens):
            metodos.append(tokens[i + 1])
        elif t.startswith(("--method=", "--request=")):
            metodos.append(t.partition("=")[2])
        else:
            m = re.match(r"^-[A-Za-z]*X=?(.+)$", t)
            if m and not t.startswith("--"):
                metodos.append(m.group(1))
    return [m.upper() for m in metodos]


def _tiene_campos(tokens):
    for t in tokens:
        if t in ("-f", "-F", "--field", "--raw-field", "--input"):
            return True
        if t.startswith(("--field=", "--raw-field=", "--input=")):
            return True
        if t.startswith(("-f", "-F")) and not t.startswith("--"):
            return True
    return False


def regla_gh_api(tokens):
    texto = " ".join(tokens).lower()
    modos = [posicionales(tokens, VALOR_GH, m)[1:] for m in ("i", "ii", "iii")]
    todas = [p for pos in modos for p in pos]
    if "graphql" in todas:
        if "--input" in tokens or any(t.startswith("--input=") for t in tokens):
            bloquear("GraphQL con cuerpo que la guardia no ve")
        if any(re.match(r"^query=@", v) for v in valores(tokens, ["-f", "-F"], ["--field", "--raw-field"])) or any(
            re.search(r"(^|[=\s])query=@", t) for t in tokens
        ):
            bloquear("GraphQL con cuerpo que la guardia no ve")
        if "mutation" in texto and (
            any(w in texto for w in GRAPHQL_PELIGROSAS)
            or (("createpullrequest" in texto or "updatepullrequest" in texto) and "baserefname" in texto and "main" in texto)
        ):
            bloquear("mutación GraphQL de fusión, aprobación o protección")
        return
    metodos = _metodos(tokens)
    escribe = any(m in ESCRITURA or comodin(m) for m in metodos)
    solo_get = bool(metodos) and all(m == "GET" for m in metodos)
    if not escribe and not solo_get and _tiene_campos(tokens):
        escribe = True
    if not escribe:
        return
    if any(comodin(p) for p in modos[0]):
        bloquear("escritura en GitHub con ruta variable: escribe la ruta literal")
    for p in todas:
        if ruta_protegida(p):
            bloquear("escritura en GitHub sobre main, prod o la administración del repo")
        ruta = re.sub(r"^https?://api\.github\.com/", "", p.lower()).lstrip("/").split("?")[0]
        if RUTA_PULLS.match(ruta) and (_campos_base_main(tokens) or "--input" in tokens):
            bloquear("PR hacia main o cambio de base a main")


def _regla_workflow_run(tokens):
    pos = posicionales(tokens, VALOR_GH, "i")
    objetivo = pos[2] if len(pos) > 2 else ""
    objetivo = objetivo.lower().replace(".github/workflows/", "")
    campos = valores(tokens, ["-f", "-F"], ["--field", "--raw-field"])
    if objetivo in WORKFLOWS_DEV:
        return
    if objetivo in WORKFLOWS_MIGRAR and "--json" not in tokens:
        entornos = [c.partition("=")[2] for c in campos if c.startswith("entorno=")]
        if all(e == "dev" for e in entornos):
            return
    bloquear("lanzar un workflow fuera de la lista de dev (deploy-prod y migraciones de prod los lanza el desarrollador)")


def _evaluar_gh(pos, tokens, literal):
    if not pos:
        return
    if comodin(pos[0]):
        if literal or len(pos) > 1:
            bloquear(LISTO)
        return
    s = limpiar(pos[0])
    a = limpiar(pos[1]) if len(pos) > 1 else ""
    if s in ("pr", "secret", "variable", "workflow", "auth", "alias", "repo") and len(pos) > 1 and comodin(pos[1]):
        bloquear(LISTO)
    if s == "api":
        regla_gh_api(tokens)
    elif s == "pr":
        if a == "merge":
            bloquear("fusionar PR a mano (usa scripts/fusionar-dev.sh, que solo fusiona PRs del bot hacia dev)")
        if a == "review" and any(t in ("--approve", "-a") or t.startswith("--approve=") for t in tokens):
            bloquear("aprobar PRs")
        if a in ("create", "edit") and any(v == "main" or comodin(v) for v in valores(tokens, ["-B"], ["--base"])):
            bloquear("PR hacia main o cambio de base a main")
    elif s in ("secret", "variable") and a in ("set", "delete", "remove"):
        if any(v in ("prod", "production") or comodin(v) for v in valores(tokens, ["-e"], ["--env"])):
            bloquear("secretos o variables del entorno prod")
    elif s == "workflow":
        if a in ("enable", "disable"):
            bloquear("activar o desactivar workflows")
        if a == "run":
            _regla_workflow_run(tokens)
    elif s == "auth":
        if a in ("token", "switch", "login", "refresh", "git-credential", "setup-git"):
            bloquear("leer o cambiar tokens de gh")
        if a == "status" and any(t in ("--show-token", "-t") for t in tokens):
            bloquear("leer o cambiar tokens de gh")
    elif s == "alias" and a in ("set", "import"):
        bloquear("definir alias de gh")
    elif s == "repo" and a in ("edit", "rename", "delete", "archive", "unarchive"):
        bloquear("administrar el repositorio")


def regla_gh(tokens, literal=True):
    for modo in ("i", "ii", "iii"):
        _evaluar_gh(posicionales(tokens, VALOR_GH, modo), tokens, literal)


# ------------------------------------------------------------------------------------------------- git
def _clave_peligrosa(clave):
    clave = clave.lower()
    return clave.startswith(("alias.", "credential", "url.", "remote.")) or "push" in clave


def _git_subcomando(tokens, con_valores):
    """(config -c, subcomando, resto): salta las opciones globales de git."""
    configs = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("-c", "--config-env") and i + 1 < len(tokens):
            configs.append(tokens[i + 1])
            i += 2
        elif t.startswith("--config-env="):
            configs.append(t.partition("=")[2])
            i += 1
        elif t.startswith("-") and len(t) > 1:
            i += 2 if con_valores and t in VALOR_GIT else 1
        else:
            return configs, t, tokens[i + 1 :]
    return configs, "", []


def _regla_git_push(resto):
    pos = []
    i = 0
    while i < len(resto):
        t = resto[i]
        if t.startswith("--"):
            if t.startswith("--force") or t in ("--all", "--mirror"):
                bloquear("git push forzado o masivo")
            if t in ("--push-option", "--repo", "--receive-pack", "--exec"):
                i += 1
            if t == "--delete":
                if any(re.sub(r"^:|refs/heads/", "", x) in ("main", "dev") or comodin(x) for x in resto):
                    bloquear("borrar main o dev")
        elif t.startswith("-") and len(t) > 1:
            letras = t[1:]
            if letras.startswith("o"):
                i += 1 if len(t) == 2 else 0
            elif re.fullmatch(r"[A-Za-z]+", letras):
                if "f" in letras:
                    bloquear("git push forzado")
                if "d" in letras and any(x in ("main", "dev") for x in resto):
                    bloquear("borrar main o dev")
        else:
            pos.append(t)
        i += 1
    for ref in pos:
        if ref.startswith("+"):
            bloquear("git push forzado (refspec con +)")
        destino = ref.rsplit(":", 1)[-1].replace("refs/heads/", "")
        if destino in ("main", "dev"):
            bloquear("push a main o directo a dev (dev solo por PR con cierre-fase)")
        if comodin(ref):
            bloquear("git push con destino variable: escribe la rama literal")


def _evaluar_git(configs, sub, resto, literal):
    for kv in configs:
        if _clave_peligrosa(kv.partition("=")[0]):
            bloquear("configuración de git con alias, credenciales o push (R7)")
    if not sub:
        return
    if comodin(sub):
        if literal or resto:
            bloquear(LISTO)
        return
    sub = limpiar(sub)
    if sub.startswith("credential"):
        bloquear("leer credenciales de git de jaras97 (R7)")
    elif sub == "config":
        lectura = ("--get", "--get-all", "--get-regexp", "--list", "-l", "get", "list", "--get-urlmatch")
        if not any(t in lectura for t in resto):
            for t in resto:
                if not t.startswith("-") and _clave_peligrosa_config(t):
                    bloquear("configuración de git con alias, credenciales o push (R7)")
    elif sub == "push":
        _regla_git_push(resto)


def _clave_peligrosa_config(clave):
    clave = clave.lower()
    return clave.startswith(("alias.", "credential", "url.")) or "push" in clave or (
        clave.startswith("remote.") and clave.endswith(".url")
    )


def regla_git(tokens, literal=True):
    for con_valores in (True, False):
        configs, sub, resto = _git_subcomando(tokens, con_valores)
        _evaluar_git(configs, sub, resto, literal)


def bloquear_siempre_credencial(tokens, literal=True):
    bloquear("leer credenciales de git de jaras97 (R7)")


REGLAS = {
    "gh": regla_gh,
    "git": regla_git,
    "git-credential-osxkeychain": bloquear_siempre_credencial,
}


# ------------------------------------------------------------------------------------------------- análisis
def analizar_segmento(seg, profundidad):
    for token in seg:
        if re.search(r"[\s;|&(]", token):
            analizar(token, profundidad + 1)
    for i, token in enumerate(seg):
        resto = seg[i + 1 :]
        base = "" if ASIGNACION.match(token) else os.path.basename(token)
        if base in REGLAS:
            REGLAS[base](resto)
        if comodin(token):
            regla_gh(resto, literal=False)
            regla_git(resto, literal=False)


def analizar(texto, profundidad=0):
    if profundidad > MAX_PROFUNDIDAD:
        bloquear("comando demasiado anidado para evaluarlo")
    segmentos, contenidos = normalizar(texto)
    if profundidad and not contenidos and segmentos == [[texto]]:
        return  # el token ya es atómico (p. ej. '>&'): no hay nada nuevo que analizar
    for contenido in contenidos:
        analizar(contenido, profundidad + 1)
    for seg in segmentos:
        analizar_segmento(seg, profundidad)


def main():
    if sys.version_info < (3, 9):
        bloquear("la guardia necesita Python 3.9 o posterior")
    try:
        comando = leer_comando()
        if not comando.strip():
            return 0
        # CR-02: la excepción de ayuda vale solo si el comando entero es la ayuda.
        if re.fullmatch(r"\s*gh\s+pr\s+merge\s+(--help|-h)\s*", comando):
            return 0
        analizar(comando)
    except Exception:  # falla cerrado ante cualquier error interno
        bloquear("la guardia no pudo evaluar el comando")
    return 0


if __name__ == "__main__":
    sys.exit(main())
