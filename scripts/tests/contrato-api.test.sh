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

# D-03: solo la fase fuzzing y sin ids tomados de respuestas. Comparación exacta: una fase nueva encendida falla.
exigir(
    cfg.get("phases") == {"enabled": False, "fuzzing": {"enabled": True, "extra-data-sources": {"responses": False}}},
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
exigir(set(map(str, nombres)) == ESPERADAS, f"exclusiones distintas de las 15 de D-02: {set(map(str, nombres)) ^ ESPERADAS}")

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
    """Cambia las interacciones de la primera operación por una por cada estado dado."""

    def cambio(eventos):
        primero, *resto = grabados(eventos)
        for otro in resto:
            otro["interactions"] = {}
        primero["interactions"] = {
            str(i): {"request": {"method": "GET", "uri": "http://x/api/v1/ok"}, "response": {"status_code": e}}
            for i, e in enumerate(estados)
        }

    return cambio


def correr(nombre, directorio, herramienta=1, sesion="ok", esperado=0, contiene=(), no_contiene=(), entorno=None,
           a_archivo=False):
    global casos
    casos += 1
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_STEP_SUMMARY", "CONTRATO_OPERACION")}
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
                 "Respuestas 401: 0", "POST /api/v1/escritura: 3", f"Semilla: {SEMILLA}", "/sync/eventos"),
       no_contiene=("corrida filtrada", "Traceback"))
correr("resumen a GITHUB_STEP_SUMMARY", reporte("informativos"), a_archivo=True, contiene=("VERDE", SEMILLA))
correr("corrida filtrada", reporte("informativos"), entorno={"CONTRATO_OPERACION": "GET /api/v1/ok"},
       contiene=("corrida filtrada",))

correr("500 real", reporte("error5xx"), esperado=1, a_archivo=True,
       contiene=("ROJO", SEMILLA, "peraciones", "excluidas", "Casos", "5xx", "GET /api/v1/falla",
                 f"CONTRATO_SEMILLA={SEMILLA} CONTRATO_OPERACION='GET /api/v1/falla'"),
       no_contiene=("cuerpo-de-respuesta",))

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

if [ "$fallos" -ne 0 ]; then
  echo "contrato-api: ${fallos} FALLO"
  exit 1
fi
echo "contrato-api: OK"
