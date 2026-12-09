"""Aceptación tácita de actas con reloj inyectado, para la compuerta de la fase en dev (D-12, D-15 de 2.3).

Uso:
    APP_ENV=local uv run python -m app.modules.recepcion.cli aceptar [--ahora 2026-12-10T19:00:00-05:00]
    just recepcion-dev aceptar --ahora <ISO-8601 con zona>   (solo dev, con el token de Railway dev)

`aceptar` corre `actas.aceptar_vencidas` (el mismo servicio que el periódico `aceptar_actas`) con la hora
de `--ahora` (ISO-8601 con zona horaria) o, sin ella, con la hora real. Así la compuerta comprueba la
aceptación a las 24 h sin esperar un día. Imprime solo el conteo: nunca cuentas, correos ni contenido.

Regla 9, cerrada por defecto (T-2.3-56): usa la guardia de `envios.cli_custodia` (APP_ENV explícito en local,
test o dev; ni la URL de la base ni ningún argumento mencionan prod) y se niega con código 3 antes de abrir
conexión. Adelantar el reloj en prod aceptaría actas antes de tiempo.

Código de salida: 0 bien, 1 error, 2 argumento inválido, 3 ambiente o argumento no permitido.
"""

import argparse
import sys
from datetime import UTC, datetime

from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.modules.envios.cli_custodia import ambiente_permitido
from app.modules.recepcion import actas

_AHORA_INVALIDA = "--ahora debe ser una fecha y hora ISO-8601 con zona horaria"


def _aviso(mensaje: str) -> None:
    sys.stderr.write(f"recepcion: {mensaje}\n")


def _hora(valor: str | None) -> datetime | None:
    """La hora de `--ahora` (None si no es ISO-8601 con zona); sin `--ahora`, la hora real."""
    if valor is None:
        return datetime.now(UTC)
    try:
        hora = datetime.fromisoformat(valor)
    except ValueError:
        return None
    return hora if hora.tzinfo is not None else None


def aceptar(ahora: datetime) -> int:
    with SessionLocal() as s:
        aceptadas = actas.aceptar_vencidas(s, ahora=ahora)
    sys.stdout.write(f"actas aceptadas: {aceptadas}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    argumentos = sys.argv[1:] if argv is None else argv
    if not ambiente_permitido(argumentos):
        _aviso("solo corre en local, test o dev (regla 9)")
        return 3
    p = argparse.ArgumentParser(prog="recepcion", description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    a = sub.add_parser("aceptar", help="acepta las actas cuyo plazo venció a la hora indicada")
    a.add_argument("--ahora", help="ISO-8601 con zona horaria (por defecto, la hora real)")
    try:
        args = p.parse_args(argumentos)
    except SystemExit:
        return 2
    ahora = _hora(args.ahora)
    if ahora is None:
        _aviso(_AHORA_INVALIDA)
        return 2
    try:
        return aceptar(ahora)
    except ErrorDominio as e:
        _aviso(e.codigo)
    except Exception as e:  # el texto de un error de la base trae los parámetros: solo el tipo
        _aviso(f"operación interrumpida ({type(e).__name__})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
