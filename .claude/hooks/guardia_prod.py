#!/usr/bin/env python3
# ruff: noqa: E501, UP036
# E501: las líneas largas son reglas y mensajes legibles de una sola pieza. UP036: el motor corre fuera de apps/api, con el
# python3 del PATH (puede ser 3.9), y debe fallar cerrado en vez de lanzar un error de sintaxis si el intérprete es más viejo.
"""Guardia del agente (hook PreToolUse de Bash), ADR-009 y D-04/D-07.

El agente (bot) fusiona a dev solo con scripts/fusionar-dev.sh y a main solo con scripts/promover-prod.sh (ADR-013); no aprueba
prod, no hace push a main ni administra el repo, y no lee las
credenciales de jaras97. Esta guardia evalúa el comando NORMALIZADO, no el texto crudo:

- une las continuaciones ``\\<salto>`` y trata cada salto de línea como separador de comandos;
- saca el contenido de ``$(...)`` y de backticks y lo analiza aparte (en la línea exterior queda el marcador ``$SUB``);
- tokeniza con shlex (quita comillas y escapes: ``m''erge``, ``"main"``, ``HEAD:de\\v``) y parte en segmentos por ``; & | ( )``;
- reglas por herramienta (gh, git, security, curl...) sobre los tokens, tolerantes a flags globales y valores pegados;
- cualquier token con ``$`` puede ser gh o git (comodín): falla cerrado;
- las rutas de la API de GitHub se comparan decodificadas (percent-encoding repetido, ``%2F``), en minúsculas y canónicas
  (``//``, ``.``, ``..``), en gh api y en curl/wget/http/xh; si no se estabiliza en 8 rondas, falla cerrado. En escrituras se
  bloquean las rutas que reescribe el cliente o el shell (globbing de curl, ``--request-target``, ``{branch}`` de gh, llaves,
  corchetes, ``*`` y ``?`` fuera de una consulta ``k=v``). Con GitHub en cualquier token se revisan todas las URL de la línea
  (IP con ``Host:``, ``--connect-to``, ``--url``, ``-:``/``--next`` por la unión) y fallan cerrado ``--variable``, ``-K``
  (también pegado o agrupado) y ``--config``. Sin ``-X``, ``-K``/``--config``/``--config=`` y ``-d``/``-F``/``-T`` agrupados
  (``-sd``, ``-sT``) cuentan como escritura. La URL que sigue a ``-d``/``-F``/``-f``/``--json``/``-H`` también se revisa
  (httpie, xh y wget no les dan valor). ``--expand-*`` y ``--url @`` fallan cerrado en toda escritura HTTP. ``base=`` y la rama
  de ``createPullRequest`` leídas de archivo o de una variable cuentan como main. Lista cerrada de lo cubierto: los mecanismos
  anteriores; no se ven (R1, W1/W2): la URL entera en una variable, un host que no se escribe literal en ningún token
  (``--resolve``/``--connect-to`` hacia una IP, ``-K``, ``~/.curlrc``, ``wget -i``, ``wget -e``/``--config`` sin mención de
  GitHub) ni el cuerpo de GraphQL armado en parte con variables.

Falla cerrado: entrada ilegible, error interno o comando que no se puede evaluar terminan con salida 2 (bloqueado).
Requiere Python >= 3.9 y solo usa la biblioteca estándar. No es una frontera de seguridad: código ejecutado desde archivos,
alias o funciones del shell no se ven (R1). Regresión: scripts/tests/guardia.test.sh
"""
import json
import os
import posixpath
import re
import shlex
import sys
from urllib.parse import unquote

MENSAJE = "Bloqueado: {}. Dev se fusiona con scripts/fusionar-dev.sh y main con scripts/promover-prod.sh; prod lo aprueba jaras97."
MAX_PROFUNDIDAD = 4
MAX_DECODIFICAR = 8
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
RUTAS_PROTEGIDAS = re.compile(
    "|".join(
        (
        r"pulls/\d+/(merge|reviews)",
        r"actions/runs/\d+/(pending_deployments|rerun|rerun-failed-jobs|deployment_protection_rule|approve)",
        r"actions/workflows/[^/]+/(dispatches|enable|disable)",
        r"actions/permissions",
        r"/keys(/|$)",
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
    )
)
RUTA_PULLS = re.compile(r"^repos/[^/]+/[^/]+/pulls(/\d+)?$")
CONSULTA = re.compile(r"^[a-z0-9_.~%+-]+=[^&#?*{}\[\]]*(&[a-z0-9_.~%+-]+=[^&#?*{}\[\]]*)*$")
GRAPHQL_PELIGROSAS = (
    "mergepullrequest", "enablepullrequestautomerge", "approvedeployments", "rejectdeployments", "mergebranch", "updateref",
    "updaterefs", "createcommitonbranch", "createref", "deleteref", "branchprotectionrule", "ruleset", "environment",
    "addpullrequestreview", "submitpullrequestreview", "dismisspullrequestreview", "updaterepository",
)
WORKFLOWS_DEV = frozenset(
    ("ci.yml", "ci", "e2e-dev.yml", "pruebas en dev", "deploy-dev.yml", "despliegue a dev", "salud.yml", "salud diaria")
)
WORKFLOWS_MIGRAR = frozenset(("migrate.yml", "migraciones"))
WORKFLOWS_USUARIOS = frozenset(("usuarios.yml", "usuarios"))  # ADR-019: solo dev y con entorno=dev explícito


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
                else:
                    # Agrupado (-dB main, -be prod): letras sin valor antes de la del flag; el resto o el siguiente es el valor.
                    m = re.match(r"^-([A-Za-z]+?)" + re.escape(c[1:]) + r"(.*)$", t)
                    if m:
                        if m.group(2):
                            salida.append(m.group(2).lstrip("="))
                        elif siguiente is not None:
                            salida.append(siguiente)
    return [v.lower().replace("refs/heads/", "") for v in salida]


def _decodificadas(texto):
    """Formas en minúsculas de texto: la cruda y cada ronda de unquote. None si no se estabiliza en MAX_DECODIFICAR (falla cerrado)."""
    actual = texto.lower()
    formas = [actual]
    for _ in range(MAX_DECODIFICAR):
        siguiente = unquote(actual).lower()
        if siguiente == actual:
            return formas
        formas.append(siguiente)
        actual = siguiente
    return None


def _sin_autoridad(forma):
    forma = re.sub(r"^[a-z][a-z0-9+.-]*://[^/]*", "", forma)
    return re.sub(r"^(api|uploads)\.github\.com(:\d+)?", "", forma).lstrip("/")


def variantes_ruta(ruta):
    """Formas de la ruta de la API a comparar (sin esquema ni host): cruda, decodificadas y canónica. None si no se estabiliza.

    Las secuencias mal formadas (%zz, %6) se dejan como están: GitHub tampoco puede convertirlas en letras y bloquearlas
    frenaría cuerpos como body='90%'.
    """
    formas = _decodificadas(re.split(r"[?#]", ruta, maxsplit=1)[0])
    if formas is None:
        return None
    formas = [_sin_autoridad(f) for f in formas]
    canonica = posixpath.normpath(formas[-1]).lstrip("/")
    if canonica != ".":
        formas.append(canonica)
    return formas


def ruta_protegida(ruta):
    """True si la ruta de la API de GitHub es una de las que el agente nunca escribe (comparada decodificada y canónica)."""
    formas = variantes_ruta(ruta)
    return formas is None or any(RUTAS_PROTEGIDAS.search(f) for f in formas)


def ruta_reescrita(ruta, marcadores_gh=False):
    """True si el cliente o el shell pueden cambiar la ruta antes de enviarla: llaves, corchetes, * y ? fuera de una consulta k=v."""
    formas = _decodificadas(ruta)
    if formas is None:
        return True
    for forma in formas:
        if marcadores_gh:
            forma = forma.replace("{owner}", "").replace("{repo}", "").replace("{branch}", "main")
        if re.search(r"[{}\[\]*]", forma):
            return True
        if "?" in forma and not CONSULTA.match(forma.partition("?")[2].split("#", 1)[0]):
            return True
    return False


# ------------------------------------------------------------------------------------------------- gh
def _campos_base_main(tokens):
    """base=main, o una base que la guardia no ve (gh la lee de un archivo con @, de {branch} o de una variable)."""
    for v in valores(tokens, ["-f", "-F"], ["--field", "--raw-field"]):
        base = v[5:]
        if v == "base=main" or (v.startswith("base=") and (base.startswith("@") or base == "{branch}" or comodin(base))):
            return True
    return False


def _metodos(tokens):
    """Métodos HTTP de -X/--method/--request en todas sus formas (-X v, -Xv, -X=v, -sX v, -sXPUT, --method=v), en mayúsculas."""
    metodos = []
    for i, t in enumerate(tokens):
        siguiente = tokens[i + 1] if i + 1 < len(tokens) else ""
        if t in ("--method", "--request"):
            metodos.append(siguiente)
        elif t.startswith(("--method=", "--request=")):
            metodos.append(t.partition("=")[2])
        elif not t.startswith("--"):
            m = re.match(r"^-[A-Za-z]*X(.*)$", t)
            if m:
                metodos.append(m.group(1).lstrip("=") or siguiente)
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


def es_graphql(ruta):
    """True si la ruta (cruda, decodificada o canónica, con o sin host) es el endpoint de GraphQL."""
    return ruta.lower() == "graphql" or "graphql" in (variantes_ruta(ruta) or ())


def _mutacion_peligrosa(texto, base_oculta):
    return "mutation" in texto and (
        any(w in texto for w in GRAPHQL_PELIGROSAS)
        or (
            ("createpullrequest" in texto or "updatepullrequest" in texto)
            and "baserefname" in texto
            and ("main" in texto or base_oculta)
        )
    )


def _con_input(tokens):
    return any(t == "--input" or t.startswith("--input=") for t in tokens)


def regla_gh_api(tokens):
    texto = " ".join(tokens).lower().replace("{branch}", "main")
    modos = [posicionales(tokens, VALOR_GH, m)[1:] for m in ("i", "ii", "iii")]
    todas = [p for pos in modos for p in pos]
    if any(es_graphql(p) for p in todas):
        if _con_input(tokens):
            bloquear("GraphQL con cuerpo que la guardia no ve")
        campos = valores(tokens, ["-f", "-F"], ["--field", "--raw-field"])
        if any(v.startswith("query=@") for v in campos) or any(re.search(r"(^|[=\s])query=@", t) for t in tokens):
            bloquear("GraphQL con cuerpo que la guardia no ve")
        if any(v.startswith("query=") and comodin(v) and "{" not in v for v in campos + [t.lower() for t in tokens]):
            bloquear("GraphQL con cuerpo que la guardia no ve")
        base_oculta = any(
            not v.startswith("query=") and (v.partition("=")[2].startswith("@") or comodin(v.partition("=")[2])) for v in campos
        )
        if _mutacion_peligrosa(texto, base_oculta):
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
    if any(ruta_reescrita(p, marcadores_gh=True) for p in modos[0]):
        bloquear("escritura en GitHub con una ruta que reescriben gh o el shell: escribe la ruta literal")
    for p in todas:
        if ruta_protegida(p) or ruta_protegida(p.replace("{branch}", "main")):
            bloquear("escritura en GitHub sobre main, prod o la administración del repo")
        if any(RUTA_PULLS.match(v) for v in variantes_ruta(p) or ()) and (_campos_base_main(tokens) or _con_input(tokens)):
            bloquear("PR hacia main o cambio de base a main")


def _regla_workflow_run(tokens):
    pos = posicionales(tokens, VALOR_GH, "i")
    objetivo = pos[2] if len(pos) > 2 else ""
    objetivo = objetivo.lower().replace(".github/workflows/", "")
    campos = valores(tokens, ["-f", "-F"], ["--field", "--raw-field"])
    if objetivo in WORKFLOWS_DEV:
        return
    entornos = [c.partition("=")[2] for c in campos if c.startswith("entorno=")]
    solo_dev = "--json" not in tokens and all(e == "dev" for e in entornos)
    if objetivo in WORKFLOWS_MIGRAR and solo_dev:
        return
    if objetivo in WORKFLOWS_USUARIOS and solo_dev and entornos:  # usuarios exige entorno=dev explícito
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
        if a == "review" and any(t.startswith("--approve") or _corto_con(t, "a") for t in tokens):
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
        if a == "status" and any(t.startswith("--show-token") or _corto_con(t, "t") for t in tokens):
            bloquear("leer o cambiar tokens de gh")
    elif s == "alias" and a in ("set", "import"):
        bloquear("definir alias de gh")
    elif s == "repo" and a in ("edit", "rename", "delete", "archive", "unarchive"):
        bloquear("administrar el repositorio")


def _corto_con(token, letra):
    """True si token es un grupo de flags cortos (-a, -ab, -at) que incluye la letra."""
    return bool(re.fullmatch(r"-[A-Za-z]+", token)) and letra in token[1:]


def regla_gh(tokens, literal=True):
    for modo in ("i", "ii", "iii"):
        _evaluar_gh(posicionales(tokens, VALOR_GH, modo), tokens, literal)


# ------------------------------------------------------------------------------------------------- git
def _clave_peligrosa(clave, solo_url_remota=False):
    """alias, credenciales, url.*, push o remotos: con -c cualquier remote.*; con git config solo remote.*.url."""
    clave = clave.lower()
    remota = clave.startswith("remote.") and (not solo_url_remota or clave.endswith(".url"))
    return clave.startswith(("alias.", "credential", "url.")) or "push" in clave or remota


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
        destino = re.sub(r"^(refs/)?heads/", "", ref.rsplit(":", 1)[-1])
        if destino in ("main", "dev"):
            bloquear("push a main o directo a dev (dev solo por PR con cierre-fase)")
        if comodin(ref):
            bloquear("git push con destino variable: escribe la rama literal")
        if ":" not in ref and ref.upper() in ("HEAD", "@"):
            bloquear("git push de HEAD sin destino: escribe la rama literal (src:dst o el nombre de la rama)")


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
        pos = [t for t in resto if not t.startswith("-")]
        lectura = any(t in ("--get", "--get-all", "--get-regexp", "--list", "-l", "--get-urlmatch") for t in resto) or pos[:1] in (
            ["get"],
            ["list"],
        )
        if not lectura:
            for t in pos:
                if _clave_peligrosa(t, solo_url_remota=True):
                    bloquear("configuración de git con alias, credenciales o push (R7)")
    elif sub == "push":
        _regla_git_push(resto)


def regla_git(tokens, literal=True):
    for con_valores in (True, False):
        configs, sub, resto = _git_subcomando(tokens, con_valores)
        _evaluar_git(configs, sub, resto, literal)


def bloquear_siempre_credencial(_tokens):
    bloquear("leer credenciales de git de jaras97 (R7)")


# ------------------------------------------------------------------------------------------------- http, llavero, entorno, infraestructura
BODY_HTTP = ("-d", "--data", "-F", "--form", "--json", "-T", "--upload-file", "--post-data", "--post-file", "--body-data", "--body-file")
CORTO_ESCRIBE = re.compile(r"^-[A-Za-z0-9:#]*[dFTK]")
CORTO_K = re.compile(r"^-[A-Za-z0-9:#]*K")
VARIABLES_HTTP = ("--variable", "-K", "--config")
FORMA_URL = re.compile(r"^([a-z][a-z0-9+.-]*://|[a-z0-9{}\[\]-]+(\.[a-z0-9{}\[\]-]+)+(:\d+)?(/|$))")
URL_OCULTA = "escritura HTTP con una URL que la guardia no ve: escribe la URL literal"
ITEM_HTTPIE = re.compile(r"^[A-Za-z_][\w.\[\]-]*(=|:=|@)")
VAR_PROTEGIDA = re.compile(r"^(GH_CONFIG_DIR|GIT_CONFIG_(COUNT|KEY_\d+|VALUE_\d+|PARAMETERS|GLOBAL|SYSTEM|NOSYSTEM))$")


def _http_escribe(tokens):
    if any(m in ESCRITURA or comodin(m) for m in _metodos(tokens)):
        return True
    for t in tokens:
        if t.upper() in ESCRITURA or t.startswith(BODY_HTTP) or t in ("-K", "--config") or t.startswith("--config=") or CORTO_ESCRIBE.match(t) or ITEM_HTTPIE.match(t):
            return True
    return False


def es_url_github(token):
    """True si api.github.com o uploads.github.com aparece en el token (decodificado, sin mayúsculas ni globbing en el host)."""
    formas = _decodificadas(token)
    if formas is None:
        return True
    formas += [re.sub(r"[{}\[\]]", "", f) for f in formas]
    return any("api.github.com" in f or "uploads.github.com" in f for f in formas)


def _urls_http(tokens):
    """Valores de --url y cada token que no es flag y tiene forma de URL (no se salta el valor de -d/-F/-f/--json/-H)."""
    urls = valores(tokens, [], ["--url"])
    for i, t in enumerate(tokens):
        if t.startswith("-") or (i and tokens[i - 1] == "--url"):
            continue
        formas = _decodificadas(t)
        if formas is None or any(FORMA_URL.match(f) for f in formas):
            urls.append(t)
    return urls


def _escribe_httpie(tokens):
    """httpie/xh mandan POST si hay cuerpo (stdin, --raw, < archivo) aunque no haya método ni items: sin GET explícito, escribe."""
    return _http_escribe(tokens) or not any(t.upper() in ("GET", "HEAD", "OPTIONS") for t in tokens)


def regla_httpie(tokens):
    regla_http(tokens, _escribe_httpie(tokens))


def regla_http(tokens, escribe=None):
    if not (_http_escribe(tokens) if escribe is None else escribe):
        return
    if any(t.startswith("--expand-") for t in tokens) or any(v.startswith("@") for v in valores(tokens, [], ["--url"])):
        bloquear(URL_OCULTA)
    if not any(es_url_github(t) for t in tokens):
        return
    if any(t in VARIABLES_HTTP or t.startswith(("--variable=", "--config=")) or CORTO_K.match(t) for t in tokens):
        bloquear(URL_OCULTA)
    destinos = _urls_http(tokens) + valores(tokens, [], ["--request-target", "--expand-request-target"])
    if any(comodin(d) or ruta_reescrita(d) or ruta_protegida(d) for d in destinos):
        bloquear("escritura en GitHub sobre main, prod o la administración del repo")
    texto = " ".join(tokens).lower()
    cuerpo_oculto = any(t.startswith("@") or "=@" in t or comodin(t) for t in tokens) or "<" in tokens or "-" in tokens
    if any(es_graphql(d) for d in destinos) and (
        _mutacion_peligrosa(texto, cuerpo_oculto) or ("mutation" not in texto and "query" not in texto)
    ):
        bloquear("mutación GraphQL de fusión, aprobación o protección (o con cuerpo que la guardia no ve)")
    if any(RUTA_PULLS.match(v) for d in destinos for v in variantes_ruta(d) or ()) and (
        "main" in texto or cuerpo_oculto
    ):
        bloquear("PR hacia main o cambio de base a main")


def regla_security(tokens):
    if any(t in ("-i", "--interactive") or _corto_con(t, "i") for t in tokens):
        bloquear("security interactivo: la guardia no ve la acción")
    accion = next((t for t in tokens if not t.startswith("-")), "")
    if accion in ("dump-keychain", "export", "find-internet-password"):
        bloquear("leer credenciales de gh del llavero")
    if accion == "find-generic-password":
        servicios = valores(tokens, ["-s"], ["--service"])
        etiquetas = valores(tokens, ["-l"], ["--label"])
        cuentas = valores(tokens, ["-a"], ["--account"])
        if (
            not servicios
            or any(s.startswith("gh:") or "github.com" in s or comodin(s) for s in servicios)
            or any("jaras97" in a for a in cuentas)
            or any(e.startswith("gh:") or "github.com" in e for e in etiquetas)
        ):
            bloquear("leer credenciales de gh del llavero")


def regla_infra(tokens):
    if (
        any(t == "--prod" or t.startswith("--prod=") for t in tokens)
        or any(v in ("prod", "production") for v in valores(tokens, ["-e"], ["--environment"]))
        or any("production" in t.lower() or "produccion" in t.lower() for t in tokens)
    ):
        bloquear("comando de infraestructura contra prod")


def regla_vercel(tokens):
    if [limpiar(p) for p in posicionales(tokens, frozenset(), "ii")][:1] in (["promote"], ["rollback"]):
        bloquear("promover o revertir un despliegue de Vercel (afecta producción)")
    regla_infra(tokens)


def regla_supabase(tokens):
    regla_infra(tokens)
    pos = [limpiar(p) for p in posicionales(tokens, frozenset(), "ii")]
    if pos[:2] == ["db", "push"] and "--local" not in tokens:
        bloquear("supabase db push va al proyecto enlazado por defecto: usa --local (las remotas las aplica migrate.yml, D-16)")
    if pos[:1] == ["link"]:
        bloquear("enlazar un proyecto alojado (solo CI)")
    remoto = any(t in ("--remote", "--linked", "--db-url") or t.startswith("--db-url=") for t in tokens)
    if remoto and (pos[:2] in (["db", "reset"], ["db", "push"]) or (pos[:1] == ["migration"] and pos[1:2] in (["up"], ["repair"], ["list"]))):
        bloquear("base remota: las migraciones remotas solo las aplica migrate.yml (D-16)")


def regla_entorno(seg):
    """R7 vía configuración: no cambiar ni quitar GH_CONFIG_DIR/GIT_CONFIG_* ni limpiar el entorno (D-02a)."""
    motivo = "cambiar la identidad de gh o git del agente (D-02a)"
    for i, t in enumerate(seg):
        if ASIGNACION.match(t) and VAR_PROTEGIDA.match(t.partition("=")[0]):
            bloquear(motivo)
        base = "" if ASIGNACION.match(t) else os.path.basename(t)
        if base == "unset" and any(VAR_PROTEGIDA.match(x) for x in seg[i + 1 :]):
            bloquear(motivo)
        if base == "env":
            args = seg[i + 1 :]
            for j, a in enumerate(args):
                if not a.startswith("-") and not ASIGNACION.match(a):
                    break
                nombre = None
                if a in ("-i", "--ignore-environment", "-"):
                    bloquear(motivo)
                if re.fullmatch(r"-[A-Za-z]+", a) and "i" in a:
                    bloquear(motivo)
                if a in ("-u", "--unset"):
                    nombre = args[j + 1] if j + 1 < len(args) else ""
                elif a.startswith("--unset="):
                    nombre = a.partition("=")[2]
                elif a.startswith("-u") and not a.startswith("--"):
                    nombre = a[2:]
                if nombre is not None and VAR_PROTEGIDA.match(nombre):
                    bloquear(motivo)


REGLAS = {
    "gh": regla_gh,
    "git": regla_git,
    "git-credential-osxkeychain": bloquear_siempre_credencial,
    "curl": regla_http,
    "wget": regla_http,
    "http": regla_httpie,
    "https": regla_httpie,
    "xh": regla_httpie,
    "xhs": regla_httpie,
    "security": regla_security,
    "dump-keychain": bloquear_siempre_credencial,
    "find-internet-password": bloquear_siempre_credencial,
    "find-generic-password": lambda resto: regla_security(["find-generic-password", *resto]),
    "vercel": regla_vercel,
    "railway": regla_infra,
    "fly": regla_infra,
    "flyctl": regla_infra,
    "supabase": regla_supabase,
}


# ------------------------------------------------------------------------------------------------- análisis
def analizar_segmento(seg, profundidad):
    regla_entorno(seg)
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
