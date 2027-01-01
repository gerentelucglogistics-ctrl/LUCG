#!/usr/bin/env bash
# Regresión del paso «Contrato de API» (scripts/contrato-api.sh y su carpeta). Sin red y solo con bash y la biblioteca
# estándar de Python: el job `guardia` no tiene uv ni PyYAML.
set -uo pipefail
cd "$(dirname "$0")/../.."
fallos=0
fallar() { echo "FALLO $1"; fallos=$((fallos + 1)); }

# --- Parte estática: configuración, exclusiones y versión fijada (D-01, D-02, D-03, SC1) ---
python3 -I - <<'PY' || fallar "configuración, exclusiones o versión fijada"
import json
import pathlib
import re
import sys
import tomllib

fallas = []


def exigir(condicion, mensaje):
    if not condicion:
        fallas.append(mensaje)


def leer(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


texto = leer("scripts/contrato-api/schemathesis.toml")
cfg = tomllib.loads(texto)

# D-03: solo la fase fuzzing y sin ids tomados de respuestas, tampoco en coverage (la enciende CONTRATO_FASES).
# Comparación exacta: una fase nueva encendida falla.
SIN_IDS = {"extra-data-sources": {"responses": False}}
exigir(
    cfg.get("phases") == {"enabled": False, "fuzzing": {"enabled": True, **SIN_IDS}, "coverage": SIN_IDS},
    f"phases no es el esperado: {cfg.get('phases')}",
)

# D-01 y D-02: el conjunto exacto de exclusiones, por nombre.
ESPERADAS = {
    f"POST /api/v1{r}"
    for r in (
        "/diagnostico/error",
        "/cierres/imile/{periodo}/cerrar",
        "/liquidacion/periodos/{periodo}/cerrar",
        "/usuarios",
        "/cuentas/{cuenta_id}/usuarios",
        "/cuentas/{cuenta_id}/desactivar",
        "/cuentas/{cuenta_id}/reactivar",
        "/usuarios/{usuario_id}/desactivar",
        "/usuarios/{usuario_id}/reactivar",
        "/cuentas/{cuenta_id}/usuarios/{usuario_id}/desactivar",
        "/cuentas/{cuenta_id}/usuarios/{usuario_id}/reactivar",
        "/cuentas",
        "/repartidores",
        "/vehiculos",
        "/dispositivos",
        "/pqr",
        "/tarifas/general",
    )
}
operaciones = cfg.get("operations", [])
# Sin include-name-regex, include-path, include-method ni parecidos: excluirían rutas futuras en silencio.
exigir(
    all(set(o) == {"include-name", "enabled"} and o["enabled"] is False for o in operaciones),
    "cada [[operations]] solo puede llevar include-name y enabled = false",
)
nombres = [o.get("include-name") for o in operaciones]
exigir(all(isinstance(n, str) for n in nombres), "include-name debe ser un único nombre exacto")
exigir(len(nombres) == len(set(map(str, nombres))), "hay exclusiones repetidas")
exigir(set(map(str, nombres)) == ESPERADAS, f"exclusiones distintas de las 17 de D-02: {set(map(str, nombres)) ^ ESPERADAS}")

rutas = json.loads(leer("packages/api-client/openapi.json"))["paths"]
en_openapi = {f"{m.upper()} {p}" for p, v in rutas.items() for m in v}
for nombre in map(str, nombres):
    exigir(nombre in en_openapi, f"la exclusión no existe en openapi.json: {nombre}")

lineas = texto.splitlines()
for i, linea in enumerate(lineas):
    if linea.strip() == "[[operations]]":
        exigir(i > 0 and re.match(r"# Motivo: \S", lineas[i - 1]), f"línea {i + 1}: falta «# Motivo:» encima")

# SC1: versión exacta y archivos con hash.
grupos = tomllib.loads(leer("apps/api/pyproject.toml"))["dependency-groups"]
exigir(grupos.get("contrato") == ["schemathesis==4.36.5"], "el grupo contrato debe ser schemathesis==4.36.5")
paquetes = [p for p in tomllib.loads(leer("apps/api/uv.lock"))["package"] if "registry" in p.get("source", {})]
exigir([p["version"] for p in paquetes if p["name"] == "schemathesis"] == ["4.36.5"], "uv.lock no fija schemathesis 4.36.5")
# Todo archivo de cualquier paquete del índice lleva hash (incluidas las transitivas del grupo).
for paquete in paquetes:
    archivos = paquete.get("wheels", []) + ([paquete["sdist"]] if "sdist" in paquete else [])
    exigir(archivos and all(a.get("hash") for a in archivos), f"uv.lock: {paquete['name']} tiene archivos sin hash")

# SC1, SC2, D-04, D-07: el paso de e2e-dev llama al script y nada tapa su fallo.
bloques = re.split(r"(?m)^(?=      - )", leer(".github/workflows/e2e-dev.yml"))
contrato = [b for b in bloques if "name: Contrato de API (Schemathesis)" in b]
exigir(len(contrato) == 1, "e2e-dev.yml debe tener un solo paso de contrato")
lineas_paso = "".join(contrato).splitlines()
SI = "        if: ${{ !cancelled() && steps.humo.outcome == 'success' }}"
for linea in (SI, "        timeout-minutes: 7", "        run: bash scripts/contrato-api.sh dev"):
    exigir(linea in lineas_paso, f"paso de contrato: falta «{linea.strip()}»")
exigir(
    not any(("||" in x and x != SI) or "continue-on-error" in x for x in lineas_paso),
    "paso de contrato: algo tapa su fallo (|| o continue-on-error)",
)
exigir(any("name: Humo" in b and "        id: humo" in b.splitlines() for b in bloques), "el paso Humo no tiene id: humo")
for ruta in pathlib.Path(".github/workflows").glob("*.yml"):
    exigir("E2E_TOKEN_ADMIN" not in leer(ruta), f"{ruta}: E2E_TOKEN_ADMIN ya no se usa")

for f in fallas:
    print(" -", f, file=sys.stderr)
sys.exit(1 if fallas else 0)
PY

# --- resumen.py: decide el resultado con los reportes (D-04, D-05, D-07, SC3) ---
# Los ejemplos salen de una corrida real de 4.36.5 contra un servidor de juguete; los demás casos se derivan de ellos.
python3 -I - <<'PY' || fallar "resumen.py"
import base64
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

EJEMPLOS = pathlib.Path("scripts/tests/fixtures/contrato")
SEMILLA = "1234567890"
fallas = []
casos = 0
temporal = pathlib.Path(tempfile.mkdtemp())


def reporte(base):
    destino = temporal / f"caso{casos}-{len(list(temporal.iterdir()))}"
    shutil.copytree(EJEMPLOS / base, destino)
    return destino


def cambiar_json(directorio, cambio):
    ruta = next(directorio.glob("json-*.json"))
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    cambio(datos)
    ruta.write_text(json.dumps(datos), encoding="utf-8")


def cambiar_eventos(directorio, cambio):
    ruta = next(directorio.glob("ndjson-*.ndjson"))
    eventos = [json.loads(x) for x in ruta.read_text(encoding="utf-8").splitlines()]
    cambio(eventos)
    ruta.write_text("".join(json.dumps(e) + "\n" for e in eventos), encoding="utf-8")


def grabados(eventos):
    return [e["ScenarioFinished"]["recorder"] for e in eventos if "ScenarioFinished" in e]


def respuestas(estados):
    """Deja una sola operación, la lectura `GET /api/v1/ok`, con una interacción por cada estado dado."""

    def cambio(eventos):
        primero, *resto = grabados(eventos)
        for otro in resto:
            otro["interactions"] = {}
        primero["label"] = "GET /api/v1/ok"
        primero["interactions"] = {
            str(i): {"request": {"method": "GET", "uri": "http://x/api/v1/ok"}, "response": {"status_code": e}}
            for i, e in enumerate(estados)
        }

    return cambio


def correr(nombre, directorio, herramienta=1, sesion="ok", esperado=0, contiene=(), no_contiene=(), entorno=None,
           a_archivo=False):
    global casos
    casos += 1
    env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY" and not k.startswith("CONTRATO_")}
    env.update(entorno or {})
    destino = temporal / f"resumen-{casos}.md"
    if a_archivo:
        env["GITHUB_STEP_SUMMARY"] = str(destino)
    r = subprocess.run(
        [sys.executable, "-I", "scripts/contrato-api/resumen.py", str(directorio), str(herramienta), sesion, SEMILLA],
        capture_output=True, text=True, env=env,
    )
    salida = r.stdout + r.stderr
    resumen = destino.read_text(encoding="utf-8") if a_archivo and destino.exists() else salida
    if r.returncode != esperado:
        fallas.append(f"{nombre}: rc={r.returncode} (esperado {esperado})\n{salida}")
    for texto in contiene:
        if texto not in resumen:
            fallas.append(f"{nombre}: falta «{texto}»\n{resumen}")
    for texto in no_contiene:
        if texto in salida + resumen:
            fallas.append(f"{nombre}: sobra «{texto}»")
    return salida


correr("solo informativos", reporte("informativos"), esperado=0,
       contiene=("VERDE", "Undocumented status code: 1", "Schema-valid request rejected: 1",
                 "Operaciones probadas: 3", "seleccionadas: 3", "excluidas: 1", "Casos: 27", "Respuestas 5xx: 0",
                 "Respuestas 401: 0", "200 (1), 201 (3), 418 (1)", "Lecturas con 2xx: 1 de 2", "POST /api/v1/escritura: 3", f"Semilla: {SEMILLA}", "/sync/eventos"),
       no_contiene=("corrida filtrada", "Traceback"))
salida = correr("resumen a GITHUB_STEP_SUMMARY", reporte("informativos"), a_archivo=True, contiene=("VERDE", SEMILLA))
if "VERDE" not in salida or "Undocumented status code: 1" not in salida:
    fallas.append("en Actions el resumen no queda también en el log")
correr("corrida filtrada", reporte("informativos"), entorno={"CONTRATO_OPERACION": "GET /api/v1/ok"},
       contiene=("corrida filtrada",))

correr("500 real", reporte("error5xx"), esperado=1, a_archivo=True,
       contiene=("ROJO", SEMILLA, "peraciones", "excluidas", "Casos", "5xx", "GET /api/v1/falla",
                 f"CONTRATO_SEMILLA={SEMILLA} CONTRATO_OPERACION='GET /api/v1/falla' bash scripts/contrato-api.sh dev"),
       no_contiene=("cuerpo-de-respuesta", "CONTRATO_FASES"))
correr("500 en local con coverage", reporte("error5xx"), esperado=1,
       entorno={"CONTRATO_ENTORNO": "local", "CONTRATO_FASES": "coverage,fuzzing"},
       contiene=(f"CONTRATO_FASES=coverage,fuzzing CONTRATO_SEMILLA={SEMILLA}", "contrato-api.sh local"))

d = reporte("informativos")
cambiar_eventos(d, respuestas([503]))
correr("503 solo en el NDJSON", d, esperado=1, contiene=("Respuestas 5xx: 1", "GET /api/v1/"))
d = reporte("informativos")
cambiar_json(d, lambda j: j["failures"].append(
    {"type": "ContentTypeServerError", "title": "Otro título", "count": 1, "operations": ["GET /api/v1/ok"]}))
correr("error de servidor solo en el JSON", d, esperado=1,
       contiene=("CONTRATO_OPERACION='GET /api/v1/ok'",), no_contiene=("Otro título: 1",))

correr("petición agotada", reporte("agotada"), esperado=1,
       contiene=("ROJO", "sin respuesta", "GET /api/v1/lenta", "Network Error"))

for codigo in (2, 130):
    correr(f"herramienta {codigo}", reporte("informativos"), herramienta=codigo, esperado=1,
           contiene=(f"código {codigo}",))
for nombre, cambio in (
    ("incompleta", lambda j: j.update(complete=False)),
    ("interrumpida", lambda j: j.update(stop_reason="interrupted")),
    ("con errores", lambda j: j.update(errors=[{"title": "Schema Error", "count": 1}])),
    ("nada probado", lambda j: j["operations"].update(tested=0, selected=0)),
    ("sin probar una", lambda j: j["operations"].update(tested=2)),
    ("sin clave operations", lambda j: j.pop("operations")),
):
    d = reporte("informativos")
    cambiar_json(d, cambio)
    correr(nombre, d, esperado=1, contiene=("ROJO", SEMILLA))

# Corte por tiempo: con reportes a medias (última línea cortada) y sin reportes.
d = reporte("informativos")
ruta = next(d.glob("ndjson-*.ndjson"))
ruta.write_text("\n".join(ruta.read_text().splitlines()[:-1]) + '\n{"ScenarioFinished": {"rec', encoding="utf-8")
next(d.glob("json-*.json")).unlink()
correr("cortado por tiempo", d, herramienta=124, esperado=1,
       contiene=("cortado por tiempo", SEMILLA, "Casos: 5"))
vacio = temporal / "vacio"
vacio.mkdir()
correr("cortado sin reportes", vacio, herramienta=124, esperado=1, a_archivo=True,
       contiene=("cortado por tiempo", SEMILLA))
correr("directorio que no existe", temporal / "no-existe", esperado=1, contiene=(SEMILLA,))

for patron in ("json-*.json", "ndjson-*.ndjson"):
    d = reporte("informativos")
    next(d.glob(patron)).unlink()
    correr(f"falta {patron}", d, esperado=1, contiene=(SEMILLA,))
    d = reporte("informativos")
    original = next(d.glob(patron))
    shutil.copy(original, d / original.name.replace("2026", "2027"))
    correr(f"dos {patron}", d, esperado=1, contiene=(SEMILLA,))
    d = reporte("informativos")
    next(d.glob(patron)).write_text("{no es json", encoding="utf-8")
    correr(f"ilegible {patron}", d, esperado=1, contiene=("ROJO", SEMILLA), no_contiene=("Traceback",))

d = reporte("informativos")
cambiar_eventos(d, respuestas([401] * 2 + [200] * 98))
correr("2 % de 401", d, esperado=1, contiene=("Respuestas 401: 2",))
d = reporte("informativos")
cambiar_eventos(d, respuestas([401] + [200] * 99))
correr("1 % exacto de 401", d, esperado=0, contiene=("VERDE", "Respuestas 401: 1"))
# Un verde exige haber llegado a la API de verdad: todo rechazado no prueba nada (D-05).
for estado in (403, 404, 429):
    d = reporte("informativos")
    cambiar_eventos(d, respuestas([estado] * 50))
    correr(f"todo {estado}", d, esperado=1, contiene=("ROJO", "pocas lecturas respondieron 2xx: 0 de 1"))
d = reporte("informativos")
cambiar_eventos(d, respuestas([404] * 50))
correr("todo 404 en una corrida filtrada", d, entorno={"CONTRATO_OPERACION": "GET /api/v1/ok"}, contiene=("VERDE",))
d = reporte("informativos")
cambiar_eventos(d, respuestas([429] * 2 + [200] * 98))
correr("2 % de 429", d, esperado=1, contiene=("respuestas 429 (2 de 100)",))
d = reporte("informativos")
cambiar_eventos(d, lambda ev: [g.update(label="GET /api/v1/otra/{id}") for g in grabados(ev)])
correr("ninguna lectura sin id", d, esperado=1, contiene=("0 de 0",))
correr("sesión final rota", reporte("informativos"), sesion="/yo respondió 401", esperado=1,
       contiene=("ROJO", "/yo respondió 401"))


def inyeccion(eventos):
    cuerpo = base64.b64encode("::error::uno\n::error::dos \u00f1".encode() + b"x" * 2000).decode()
    primero = grabados(eventos)[0]
    primero["interactions"] = {
        "a": {
            "request": {"method": "POST", "uri": "http://x/api/v1/ok?q=1\n::error::tres", "body": {"$base64": cuerpo}},
            "response": {"status_code": 500, "content": {"$base64": base64.b64encode(b"privado").decode()}},
        }
    }


d = reporte("informativos")
cambiar_eventos(d, inyeccion)
salida = correr("petición con saltos de línea", d, esperado=1, a_archivo=True)
lineas = [x for x in salida.splitlines() if "::error::" in x]
if len(lineas) != 1 or not lineas[0].startswith("5xx POST /api/v1/ok") or not lineas[0].isascii() \
        or "uno\\n::error::dos \\u00f1" not in lineas[0] or len(lineas[0]) > 800 or "privado" in salida:
    fallas.append(f"inyección: la petición no sale escapada en una sola línea de hasta 500 caracteres\n{salida}")

shutil.rmtree(temporal)
for f in fallas:
    print(" -", f, file=sys.stderr)
print(f"resumen.py: {casos} casos", file=sys.stderr)
sys.exit(1 if fallas else 0)
PY

# --- contrato-api.sh: sesión propia, límite de tiempo y sin fugas (SC2, D-05, D-07) ---
# `curl` y `uv` falsos al frente del PATH. El `uv` falso se controla con variables UV_*, las únicas de la prueba que
# lanzar.py deja pasar.
S=scripts/contrato-api.sh
CORREO_PRUEBA="e2e.secreto@example.test"
CLAVE_PRUEBA="clave-e2e-secreta"
TOKEN_PRUEBA="token-falso-secreto"
CUERPO_PRUEBA="cuerpo-de-respuesta-privado"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin" "$tmp/temporales"

cat > "$tmp/bin/curl" <<'FALSO'
#!/usr/bin/env bash
url=""; destino=""; limite=""
echo "$*" >> "$FALSO_DIR/curl.args"
while [ $# -gt 0 ]; do
  case "$1" in
    -o) destino="$2"; shift 2 ;;
    --max-time) limite="$2"; shift 2 ;;
    -H|-d) case "$2" in @-) cat >> "$FALSO_DIR/curl.stdin"; echo >> "$FALSO_DIR/curl.stdin" ;; esac; shift 2 ;;
    -w|-X) shift 2 ;;
    http*) url="$1"; shift ;;
    *) shift ;;
  esac
done
ruta="${url#*://*/}"; ruta="/${ruta%%\?*}"
echo "$ruta" >> "$FALSO_DIR/curl.log"
[ "$limite" = "10" ] || echo "$ruta" >> "$FALSO_DIR/curl.sin-limite"
responder() { printf '%s' "$2" > "$destino"; printf '%s' "$1"; }
case "$ruta" in
  /api/v1/health) responder 200 "{\"env\":\"$FALSO_ENV\"}" ;;
  /auth/v1/token) responder "$FALSO_LOGIN" "$FALSO_SESION" ;;
  /api/v1/yo)
    n=$(grep -c '^/api/v1/yo$' "$FALSO_DIR/curl.log")
    if [ "$n" = "1" ]; then codigo="$FALSO_YO_ANTES"; else codigo="$FALSO_YO_DESPUES"; fi
    responder "$codigo" "{\"roles\":[\"$FALSO_ROL\"],\"detail\":\"$FALSO_CUERPO\"}" ;;
  *) responder 404 '{}' ;;
esac
FALSO

cat > "$tmp/bin/uv" <<'FALSO'
#!/usr/bin/env bash
printf '%s\n' "$@" > "$UV_FALSO_DIR/uv.args"
env > "$UV_FALSO_DIR/uv.env"
pwd > "$UV_FALSO_DIR/uv.pwd"
destino=""
while [ $# -gt 0 ]; do
  case "$1" in --report-dir) destino="$2"; shift 2 ;; *) shift ;; esac
done
case "$UV_FALSO_MODO" in
  limpio) mkdir -p "$destino"; cp "$UV_FALSO_EJEMPLOS"/informativos/* "$destino"; exit 1 ;;
  muere) exit 137 ;;
  sin_grupo) echo "error: no se pudo instalar el grupo"; exit 1 ;;
  habla) echo "::error::salida de la herramienta Bearer $E2E_TOKEN_CONTRATO"; exit 2 ;;
  lento)
    trap '' INT
    sleep 60 &
    echo "$$ $!" > "$UV_FALSO_DIR/uv.pids"
    wait ;;
esac
FALSO
chmod +x "$tmp/bin/curl" "$tmp/bin/uv"

total=0
SESION_BUENA="{\"access_token\":\"$TOKEN_PRUEBA\",\"expires_in\":3600}"

# correr VARIABLES... -- ENTORNO: ejecuta el script con un caso sano por defecto; cada caso cambia lo suyo.
correr() {
  local cambios=()
  while [ "$1" != "--" ]; do cambios+=("$1"); shift; done
  shift
  rm -f "$tmp"/curl.* "$tmp"/uv.*
  : > "$tmp/curl.log"; : > "$tmp/resumen.md"
  env -u CONTRATO_SEMILLA -u CONTRATO_OPERACION -u CONTRATO_LIMITE -u CONTRATO_FASES \
    PATH="$tmp/bin:$PATH" TMPDIR="$tmp/temporales" GITHUB_ACTIONS="" GITHUB_STEP_SUMMARY="$tmp/resumen.md" \
    FALSO_DIR="$tmp" FALSO_ENV=dev FALSO_LOGIN=200 FALSO_SESION="$SESION_BUENA" FALSO_YO_ANTES=200 \
    FALSO_YO_DESPUES=200 FALSO_ROL=superadministrador FALSO_CUERPO="$CUERPO_PRUEBA" \
    UV_FALSO_DIR="$tmp" UV_FALSO_MODO=limpio UV_FALSO_EJEMPLOS="$PWD/scripts/tests/fixtures/contrato" \
    BASE_URL_API="https://api.dev.example.test" E2E_SUPABASE_URL="https://dev.example.test" \
    E2E_SUPABASE_PUBLISHABLE_KEY="clave-publicable-falsa" E2E_USER_ADMIN="$CORREO_PRUEBA" \
    E2E_PASS_ADMIN="$CLAVE_PRUEBA" \
    ${cambios[@]+"${cambios[@]}"} bash "$S" "$@" > "$tmp/out" 2>&1
}

# caso DESCRIPCION RC_ESPERADO RC_OBTENIDO: además, ningún secreto a la vista y el temporal borrado.
caso() {
  total=$((total + 1))
  local archivo
  for archivo in out resumen.md uv.args curl.args; do
    [ -f "$tmp/$archivo" ] || continue
    if grep -v '^::add-mask::' "$tmp/$archivo" | grep -qF -e "$CORREO_PRUEBA" -e "$CLAVE_PRUEBA" \
        -e "$TOKEN_PRUEBA" -e "$CUERPO_PRUEBA"; then
      fallar "$archivo contiene el correo, la clave, el token o el cuerpo de una respuesta: $1"
    fi
  done
  [ -z "$(ls -A "$tmp/temporales")" ] || fallar "quedó el directorio temporal: $1"
  [ ! -f "$tmp/curl.sin-limite" ] || fallar "curl sin --max-time 10: $1"
  [ "$3" = "$2" ] || { fallar "rc=$3 (esperado $2): $1"; cat "$tmp/out"; }
}
sin_peticiones() { [ ! -s "$tmp/curl.log" ] || fallar "hizo peticiones: $1"; }
sin_login() { ! grep -q '^/auth/' "$tmp/curl.log" || fallar "inició sesión: $1"; }
sin_uv() { [ ! -f "$tmp/uv.args" ] || fallar "lanzó la herramienta: $1"; }
dice() { grep -qF -e "$1" "$tmp/out" "$tmp/resumen.md" || { fallar "falta «$1»: $2"; cat "$tmp/out"; }; }
arg_de() { grep -A1 -x -e "$1" "$tmp/uv.args" | tail -1; }

for entorno in prod "" produccion; do
  correr -- "$entorno"; caso "entorno '$entorno'" 1 $?; sin_peticiones "entorno '$entorno'"; sin_uv "$entorno"
done
for url in https://api.dev.example.test http://localhost.example.test http://127.0.0.1@example.test; do
  correr BASE_URL_API="$url" FALSO_ENV=local -- local; caso "local contra $url" 1 $?; sin_peticiones "$url"
done
for variable in BASE_URL_API E2E_SUPABASE_URL E2E_SUPABASE_PUBLISHABLE_KEY E2E_USER_ADMIN E2E_PASS_ADMIN; do
  correr "$variable=" -- dev; caso "sin $variable" 1 $?; sin_peticiones "sin $variable"
done

correr FALSO_ENV=prod -- dev; caso "health dice prod" 1 $?; sin_login "health prod"
correr FALSO_ENV=local -- dev; caso "health no dice dev" 1 $?; sin_login "health local pidiendo dev"
correr FALSO_ENV=prod BASE_URL_API=http://localhost:8000 -- local; caso "local con health prod" 1 $?; sin_login "local prod"

correr FALSO_LOGIN=400 -- dev; caso "login 400" 1 $?; sin_uv "login 400"; dice "HTTP 400" "login 400"
dice "no se probó" "login 400 en el resumen"
correr FALSO_SESION='{"expires_in":3600}' -- dev; caso "sin access_token" 1 $?; sin_uv "sin access_token"
correr FALSO_SESION="{\"access_token\":\"$TOKEN_PRUEBA\",\"expires_in\":599}" -- dev
caso "token que vence pronto" 1 $?; sin_uv "expires_in 599"
correr FALSO_YO_ANTES=401 -- dev; caso "/yo 401 antes" 1 $?; sin_uv "/yo 401"
correr FALSO_ROL=coordinador -- dev; caso "/yo sin superadministrador" 1 $?; sin_uv "/yo coordinador"

correr FALSO_YO_DESPUES=401 -- dev; caso "/yo 401 después" 1 $?; dice "la sesión final no sirve" "/yo 401 después"
correr -- dev; caso "corrida limpia y sesión buena" 0 $?; dice "VERDE" "corrida limpia"
grep -qx "Authorization: Bearer $TOKEN_PRUEBA" "$tmp/curl.stdin" || fallar "/yo no llevó el token"
[ "$(tr '\n' ' ' < "$tmp/curl.log")" = "/api/v1/health /auth/v1/token /api/v1/yo /api/v1/yo " ] \
  || fallar "orden de peticiones: $(cat "$tmp/curl.log")"
grep -qx "E2E_TOKEN_CONTRATO=$TOKEN_PRUEBA" "$tmp/uv.env" || fallar "la herramienta no recibió el token por entorno"
grep -qx "BASE_URL_API=https://api.dev.example.test" "$tmp/uv.env" || fallar "la herramienta no recibió BASE_URL_API"
! grep -qE '^(E2E_PASS_ADMIN|E2E_USER_ADMIN|E2E_SUPABASE|FALSO_|GITHUB_)' "$tmp/uv.env" \
  || fallar "la herramienta heredó variables de más"
grep -qx ".*/scripts/contrato-api" "$tmp/uv.pwd" || fallar "no corrió desde scripts/contrato-api"
for arg in run --isolated --frozen --only-group contrato schemathesis https://api.dev.example.test/openapi.json \
    json,ndjson --no-color; do
  grep -qx -e "$arg" "$tmp/uv.args" || fallar "falta el argumento $arg"
done
[ "$(arg_de --project)" = "$PWD/apps/api" ] || fallar "--project no es la ruta absoluta de apps/api"
! grep -qE -e '^--(phases|include-name|header)$' "$tmp/uv.args" || fallar "argumentos de más en la corrida sana"
semilla=$(arg_de --seed)
[[ "$semilla" =~ ^[0-9]{10}$ ]] || fallar "la semilla no es un número de diez dígitos: $semilla"
dice "Semilla de la corrida: $semilla" "semilla antes de la corrida"
grep -qF "Semilla: $semilla" "$tmp/resumen.md" || fallar "el resumen no lleva la semilla usada"

correr CONTRATO_SEMILLA=42 CONTRATO_OPERACION="GET /api/v1/ok" -- dev; caso "semilla y operación dadas" 0 $?
[ "$(arg_de --seed)" = "42" ] || fallar "no usó CONTRATO_SEMILLA"
[ "$(arg_de --include-name)" = "GET /api/v1/ok" ] || fallar "no usó CONTRATO_OPERACION"
dice "corrida filtrada" "operación dada"
for fases in fuzzing coverage,fuzzing; do
  correr CONTRATO_FASES="$fases" BASE_URL_API=http://127.0.0.1:8000 FALSO_ENV=local -- local
  caso "local con $fases" 0 $?; [ "$(arg_de --phases)" = "$fases" ] || fallar "no pasó --phases $fases"
done
for variable in CONTRATO_FASES=fuzzing CONTRATO_SEMILLA=abc CONTRATO_LIMITE=361 CONTRATO_LIMITE=0 CONTRATO_LIMITE=x; do
  correr "$variable" -- dev; caso "$variable en dev" 1 $?; sin_peticiones "$variable"; sin_uv "$variable"
done
correr CONTRATO_FASES=stateful BASE_URL_API=http://localhost:8000 FALSO_ENV=local -- local
caso "stateful en local" 1 $?; sin_uv "stateful"

correr UV_FALSO_MODO=muere -- dev; caso "la herramienta muere sin reporte" 1 $?
dice "Semilla: $(arg_de --seed)" "muere sin reporte"
correr UV_FALSO_MODO=sin_grupo -- dev; caso "sale con 1 sin dejar reporte" 1 $?
dice "no se pudo instalar el grupo" "sin reporte muestra la salida"
correr UV_FALSO_MODO=habla -- dev; caso "salida de la herramienta que sale con 2" 1 $?
dice "salida de la herramienta" "muestra las últimas líneas"
! grep -q '^::error::' "$tmp/out" || fallar "la salida de la herramienta puede abrir comandos de workflow"
TOKEN_LARGO="$TOKEN_PRUEBA$(printf 'x%.0s' {1..400})"
correr UV_FALSO_MODO=habla FALSO_SESION="{\"access_token\":\"$TOKEN_LARGO\",\"expires_in\":3600}" -- dev
caso "token más largo que el corte de línea" 1 $?; dice "Bearer ***" "token largo tapado"

inicio=$SECONDS
correr UV_FALSO_MODO=lento CONTRATO_LIMITE=1 -- dev; caso "corte por tiempo" 1 $?
[ $((SECONDS - inicio)) -lt 20 ] || fallar "el corte tardó $((SECONDS - inicio)) s"
dice "cortado por tiempo" "corte"
grep -qF "Semilla: $(arg_de --seed)" "$tmp/resumen.md" || fallar "el resumen del corte no lleva la semilla"
[ -s "$tmp/uv.pids" ] || fallar "la herramienta lenta no llegó a arrancar"
for pid in $(cat "$tmp/uv.pids"); do
  ! kill -0 "$pid" 2>/dev/null || { fallar "quedó vivo el proceso $pid"; kill -9 "$pid"; }
done

correr GITHUB_ACTIONS=true -- dev; caso "en Actions" 0 $?
[ "$(grep -m1 -F "$TOKEN_PRUEBA" "$tmp/out")" = "::add-mask::$TOKEN_PRUEBA" ] \
  && [ "$(cat "$tmp/out" "$tmp/resumen.md" | grep -cF "$TOKEN_PRUEBA")" = "1" ] \
  || fallar "add-mask no es la primera y única línea con el token"
correr -- dev; ! grep -q 'add-mask' "$tmp/out" || fallar "fuera de Actions imprime el token con add-mask"

! grep -qE -e '--header|GITHUB_ENV|GITHUB_OUTPUT' "$S" || fallar "el script usa --header, GITHUB_ENV o GITHUB_OUTPUT"
! grep -F 'lanzar.py' "$S" | grep -qF '|| true' || fallar "la corrida ignora el código de salida"
! grep -nE '(^|[ (;|&"])g?timeout ' "$S" scripts/contrato-api/lanzar.py \
  || fallar "se llama a timeout/gtimeout (no existe en macOS)"
echo "contrato-api.sh: ${total} casos" >&2

if [ "$fallos" -ne 0 ]; then
  echo "contrato-api: ${fallos} FALLO"
  exit 1
fi
echo "contrato-api: OK"
