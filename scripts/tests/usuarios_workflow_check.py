"""Análisis estructural de .github/workflows/usuarios.yml (D-15, ADR-019; T-01.5-38, -40 y -43).

Se corre con PyYAML del entorno de la API:
    cd apps/api && uv run --frozen python -I ../../scripts/tests/usuarios_workflow_check.py [ruta]
Afirma un solo job en el entorno de la entrada, permisos de solo lectura, ninguna expresión ${{ }} dentro de
un run (inyección), el correo enmascarado en el primer paso, cada secreto solo en el env del paso que lo usa,
sin generate_link, y ejecuta el paso «Validar entradas» con bash para comprobar qué entradas rechaza.
Imprime «ok».
"""

import re
import subprocess
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[2]
RUTA = Path(sys.argv[1]) if len(sys.argv) > 1 else RAIZ / ".github/workflows/usuarios.yml"
EXPR = re.compile(r"\$\{\{")
SECRETO = re.compile(r"secrets\.([A-Z0-9_]+)")
# Secreto -> script que lo consume; el paso que lo lleva en env debe correr ese script.
USO_SECRETO = {
    "SUPABASE_SECRET_KEY": "provisionar-usuario.sh",
    "E2E_USER_ADMIN": "provisionar-usuario.sh",
    "SUPABASE_ACCESS_TOKEN": "provisionar-cuenta-imile.sh",
}

texto = RUTA.read_text(encoding="utf-8")
wf = yaml.safe_load(texto)
disparadores = wf.get("on", wf.get(True))  # PyYAML lee la clave `on` como True

assert "generate_link" not in texto, "usuarios.yml no debe usar generate_link (P-01.5-16)"
assert list(disparadores) == ["workflow_dispatch"], f"solo workflow_dispatch: {list(disparadores)}"
entradas = disparadores["workflow_dispatch"]["inputs"]
esperadas = {
    "entorno", "modo", "correo", "rol", "enlace", "usuario_e2e", "operador_razon_social", "operador_nit",
}
assert set(entradas) == esperadas, f"entradas: {sorted(entradas)}"
assert entradas["entorno"]["options"] == ["dev", "prod"] and entradas["entorno"]["default"] == "dev"
assert entradas["modo"]["options"] == ["usuario", "cuenta-imile"]
assert entradas["rol"]["options"] == ["coordinador", "superadministrador"]
assert entradas["enlace"]["type"] == "boolean" and entradas["usuario_e2e"]["type"] == "boolean"
assert entradas["usuario_e2e"]["default"] is False

assert wf.get("permissions") == {"contents": "read"}, f"permissions: {wf.get('permissions')}"
assert "env" not in wf, "sin env a nivel de workflow"
assert len(wf["jobs"]) == 1, f"un solo job: {list(wf['jobs'])}"
(job,) = wf["jobs"].values()
assert job.get("environment") == "${{ inputs.entorno }}", f"environment: {job.get('environment')}"
assert "env" not in job, "sin env a nivel de job: los secretos van solo en el paso que los usa"
pasos = job["steps"]

for i, paso in enumerate(pasos):
    nombre_paso = paso.get("name") or paso.get("uses")
    assert not EXPR.search(paso.get("run", "")), f"paso {i} ({nombre_paso}): ${{{{ }}}} en run (inyección)"

primero = pasos[0]
assert "add-mask" in primero.get("run", ""), "el primer paso debe enmascarar el correo"
assert primero.get("env", {}).get("CORREO") == "${{ inputs.correo }}", "el primer paso toma el correo de env"

vistos: dict[str, int] = {}
for i, paso in enumerate(pasos):
    for clave, valor in (paso.get("with") or {}).items():
        assert not SECRETO.search(str(valor)), f"paso {i}: secreto en with.{clave} (acción de terceros)"
    for valor in (paso.get("env") or {}).values():
        for nombre in SECRETO.findall(str(valor)):
            assert nombre in USO_SECRETO, f"paso {i}: secreto no previsto {nombre}"
            script = USO_SECRETO[nombre]
            assert script in paso.get("run", ""), f"paso {i}: {nombre} en un paso que no corre {script}"
            vistos[nombre] = vistos.get(nombre, 0) + 1
assert len(SECRETO.findall(texto)) == sum(vistos.values()), "hay secretos fuera del env de los pasos"
assert vistos.get("SUPABASE_SECRET_KEY") == 1, f"secretos: {vistos}"
assert vistos.get("SUPABASE_ACCESS_TOKEN") == 1, f"secretos: {vistos}"

runs = " ".join(p.get("run", "") for p in pasos)
assert "./scripts/provisionar-usuario.sh" in runs and "./scripts/provisionar-cuenta-imile.sh" in runs

# El paso «Validar entradas», ejecutado de verdad con bash.
(validar,) = [p for p in pasos if p.get("name") == "Validar entradas"]
assert set(validar["env"]) >= {"ENTORNO", "MODO", "CORREO", "USUARIO_E2E", "RAMA"}
CASOS = [  # (entorno, modo, correo, usuario_e2e, rama, código esperado)
    ("dev", "usuario", "persona@example.test", "false", "refs/heads/dev", 0),
    ("dev", "usuario", "", "true", "refs/heads/dev", 0),
    ("dev", "cuenta-imile", "", "false", "refs/heads/dev", 0),
    ("prod", "usuario", "persona@example.test", "false", "refs/heads/main", 0),
    ("prod", "cuenta-imile", "", "false", "refs/heads/main", 0),
    ("prod", "usuario", "", "true", "refs/heads/main", 1),  # usuario_e2e fuera de dev
    ("prod", "cuenta-imile", "", "true", "refs/heads/main", 1),
    ("dev", "usuario", "", "false", "refs/heads/dev", 1),  # sin correo ni usuario_e2e
    ("dev", "usuario", "persona@example.test", "true", "refs/heads/dev", 1),  # los dos
    ("dev", "usuario", "no-es-correo", "false", "refs/heads/dev", 1),
    ("dev", "usuario", "a@b.c; rm -rf /", "false", "refs/heads/dev", 1),
    ("prod", "usuario", "persona@example.test", "false", "refs/heads/dev", 1),  # prod solo desde main
]
for entorno, modo, correo, e2e, rama, esperado in CASOS:
    env = {"PATH": "/usr/bin:/bin", "ENTORNO": entorno, "MODO": modo, "CORREO": correo,
           "USUARIO_E2E": e2e, "RAMA": rama}
    # El script es el run del propio workflow del repo (entrada de confianza); bash con -e como en Actions.
    r = subprocess.run(  # noqa: S603
        ["/bin/bash", "-e", "-c", validar["run"]], env=env, capture_output=True, text=True, check=False
    )
    caso = f"{entorno}/{modo}/e2e={e2e}/{rama}"
    assert r.returncode == esperado, f"validar {caso}: esperado {esperado}, obtenido {r.returncode}"
    assert not correo or correo not in r.stdout + r.stderr, "la validación no imprime el correo"

print("ok")
