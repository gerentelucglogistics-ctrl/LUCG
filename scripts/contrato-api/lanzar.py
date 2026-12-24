"""Corre la herramienta de contrato con límite de tiempo y entorno mínimo, en Linux y macOS (que no trae `timeout`).

    python3 -I lanzar.py <segundos> <comando> [argumentos...]

Sale con el código del comando, o con 124 si venció el límite. Al vencer manda SIGINT al grupo de procesos para que
la herramienta alcance a escribir sus reportes y, a los 5 s, SIGKILL. El proceso no hereda el resto del entorno del
job: ahí están las claves de los demás usuarios e2e y la herramienta no las necesita.
"""

import os
import signal
import subprocess
import sys
import time

VENCIDO = 124
GRACIA = 5.0
VARIABLES = ("PATH", "HOME", "BASE_URL_API", "E2E_TOKEN_CONTRATO")


def senalar(grupo: int, senal: int) -> bool:
    """Manda la señal al grupo; False si ya no queda nadie."""
    try:
        os.killpg(grupo, senal)
    except (ProcessLookupError, PermissionError):  # macOS responde EPERM si solo quedan procesos terminados
        return False
    return True


def cortar(proceso: subprocess.Popen) -> None:
    senalar(proceso.pid, signal.SIGINT)
    fin = time.monotonic() + GRACIA
    while time.monotonic() < fin:
        if proceso.poll() is not None and not senalar(proceso.pid, 0):
            return
        time.sleep(0.1)
    senalar(proceso.pid, signal.SIGKILL)
    proceso.wait()


def interrumpido(senal: int, _marco: object) -> None:
    sys.exit(128 + senal)


def main() -> int:
    limite, comando = float(sys.argv[1]), sys.argv[2:]
    entorno = {k: v for k, v in os.environ.items() if k in VARIABLES or k.startswith("UV_")}
    signal.signal(signal.SIGTERM, interrumpido)
    signal.signal(signal.SIGINT, interrumpido)
    # Grupo propio: la señal llega a uv y a todo lo que lance.
    proceso = subprocess.Popen(comando, env=entorno, start_new_session=True)
    try:
        codigo = proceso.wait(limite)
    except subprocess.TimeoutExpired:
        cortar(proceso)
        return VENCIDO
    except BaseException:
        cortar(proceso)
        raise
    return codigo if codigo >= 0 else 128 - codigo


if __name__ == "__main__":
    sys.exit(main())
