"""Generación de cargos y cierre de periodo desde la línea de comandos (fase 1.4; D-03, D-16).

Uso:
    uv run python -m app.modules.liquidacion.cli_liquidacion generar --cuenta <uuid>
    uv run python -m app.modules.liquidacion.cli_liquidacion cerrar --periodo AAAA-MM --actor <uuid>
    just liquidar-cargos <cuenta>
    just cerrar-periodo <AAAA-MM> <actor>

Usan el mismo servicio que la API y el worker (`generar_cargos_cuenta`, `cierre_mes.cerrar_mes`), en el acto y
sin encolar. `cerrar` es el cierre de mes conjunto (fase 1.5, ADR-018): cierra el periodo y congela el reporte
IMILE de cada cuenta en la misma transacción; no queda una vía de cierre que no congele el reporte.
`cerrar` exige `--actor`, un usuario interno activo con rol de coordinador o superadministrador: queda en la
auditoría y en `cerrado_por` (R14). La salida solo trae conteos, periodo, estado, huella y el número de
reportes IMILE congelados (sin nombres de cuentas).

Código de salida: 0 bien, 1 error (argumentos, actor sin permiso, regla de dominio u otro error, que se avisa
solo con el nombre de su tipo, sin traza ni parámetros).
"""

import argparse
import sys
import uuid
from datetime import UTC, datetime

from app.core.db import SessionLocal, fijar_contexto
from app.modules.conectores.imile.cierre_mes import cerrar_mes
from app.modules.liquidacion.actor import actor_interno
from app.modules.liquidacion.calculo import FORMATO_PERIODO
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from app.modules.liquidacion.cli_comun import ejecutar


def _ahora() -> datetime:
    """Reloj del cierre; punto único para fijarlo en las pruebas."""
    return datetime.now(UTC)


def _periodo(valor: str) -> str:
    if not FORMATO_PERIODO.match(valor):
        raise argparse.ArgumentTypeError("periodo con formato AAAA-MM")
    return valor


def _generar(cuenta: uuid.UUID) -> str:
    with SessionLocal() as s:
        r = generar_cargos_cuenta(s, cuenta)
    return (
        f"cargos: generados={r.generados} sin_tarifa={r.sin_tarifa} no_liquidables={r.no_liquidables}"
        f" pendientes={r.pendientes} inconsistentes={r.inconsistentes}"
    )


def _cerrar(periodo: str, actor: uuid.UUID) -> str:
    with SessionLocal() as s:
        fijar_contexto(s, None)
        responsable = actor_interno(s, actor)
        cerrado = cerrar_mes(s, periodo, actor_id=responsable, ahora=_ahora())
        s.commit()
    return (
        f"liquidacion: periodo={cerrado.periodo} estado={cerrado.estado} huella={cerrado.huella}"
        f" reportes={len(cerrado.reportes)}"
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="liquidacion", description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    generar = sub.add_parser("generar", help="genera en el acto los cargos que faltan de la cuenta")
    generar.add_argument("--cuenta", required=True, type=uuid.UUID)
    cerrar = sub.add_parser("cerrar", help="cierra el periodo y congela el reporte IMILE del mes")
    cerrar.add_argument("--periodo", required=True, type=_periodo)
    cerrar.add_argument("--actor", required=True, type=uuid.UUID)
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 1

    def orden() -> int:
        linea = _generar(args.cuenta) if args.orden == "generar" else _cerrar(args.periodo, args.actor)
        sys.stdout.write(f"{linea}\n")
        return 0

    return ejecutar(orden)


if __name__ == "__main__":
    sys.exit(main())
