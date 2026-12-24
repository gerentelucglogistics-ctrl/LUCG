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

if [ "$fallos" -ne 0 ]; then
  echo "contrato-api: ${fallos} FALLO"
  exit 1
fi
echo "contrato-api: OK"
