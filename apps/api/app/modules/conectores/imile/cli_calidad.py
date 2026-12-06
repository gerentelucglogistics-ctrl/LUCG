"""Recalcula a mano los hallazgos de calidad IMILE de una cuenta (D-11, disparador a mano).

Uso:
    uv run python -m app.modules.conectores.imile.cli_calidad --cuenta <uuid> \\
        [--desde AAAA-MM-DD --hasta AAAA-MM-DD]
    just recalcular-calidad <cuenta> [--desde AAAA-MM-DD --hasta AAAA-MM-DD]

Usa el mismo servicio que el worker (`recalcular_dia`) y recalcula en el acto, sin encolar (D-02 de 1.2),
cada día de Bogotá con entregas IMILE de la cuenta dentro del rango (incluido). Es el respaldo del encadenado
tras la importación y del periódico `revisar_calidad`. La salida solo trae conteos por día; nunca guías, DA,
coordenadas ni firmantes.

Código de salida: 0 bien, 1 error (argumentos, reglas de calidad inválidas en el contrato u otro error, que
se avisa solo con el nombre de su tipo, sin traza ni parámetros).
"""

import argparse
import sys
import uuid
from datetime import date

from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.modules.conectores.imile.calidad_servicio import dias_con_entregas, recalcular_dia
from app.modules.conectores.imile.cli import _aviso, aviso_sin_recalcular


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="recalcular-calidad", description=__doc__)
    p.add_argument("--cuenta", required=True, type=uuid.UUID)
    p.add_argument("--desde", type=date.fromisoformat)
    p.add_argument("--hasta", type=date.fromisoformat)
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 1
    if args.desde is not None and args.hasta is not None and args.desde > args.hasta:
        _aviso("--desde posterior a --hasta")
        return 1

    total = 0
    try:
        with SessionLocal() as s:
            dias = dias_con_entregas(s, args.cuenta, desde=args.desde, hasta=args.hasta)
            for dia in dias:
                r = recalcular_dia(s, args.cuenta, dia)
                total += r.hallazgos
                print(f"calidad {dia.isoformat()}: entregas={r.entregas} hallazgos={r.hallazgos}")
    except ErrorDominio as e:
        _aviso(e.codigo)
        return 1
    except Exception as e:  # sin traza: el texto de un error de la base trae los parámetros
        _aviso(aviso_sin_recalcular(e))
        return 1

    print(f"calidad: dias={len(dias)} hallazgos={total}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
