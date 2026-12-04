"""Importa un archivo IMILE desde la línea de comandos (D-02 de 1.2).

Uso:
    uv run python -m app.modules.conectores.imile.cli <archivo.xlsx> --cuenta <uuid>
    just importar-imile <archivo.xlsx> <cuenta>

Usa el mismo servicio que el endpoint (`crear_importacion` y `procesar_importacion`), sin reglas propias, y
procesa en el acto (no encola). Toma la base y el Storage de las variables del entorno (local por defecto).
La salida solo trae el id, el estado y los conteos; nunca valores de celdas.

Código de salida: 0 COMPLETADA, 2 COMPLETADA_CON_ERRORES, 1 FALLIDA o error.
"""

import argparse
import sys
import uuid
from pathlib import Path

from app.core.db import SessionLocal
from app.core.errors import ErrorDominio
from app.modules.conectores.imile import servicio
from app.modules.conectores.imile.esquemas import ImportacionOut

_CODIGOS = {"COMPLETADA": 0, "COMPLETADA_CON_ERRORES": 2}


def _aviso(mensaje: str) -> None:
    print(f"imile: {mensaje}", file=sys.stderr)


def _resumen(imp: ImportacionOut) -> str:
    c = imp.conteos
    return (
        f"importación {imp.id}: {imp.estado} total={imp.filas_total or 0}"
        f" creadas={c.creadas} aplicadas={c.aplicadas} repetidas={c.repetidas}"
        f" conflictos={c.conflictos} errores={c.errores}"
        f" sin_llegada_registrada={c.sin_llegada_registrada} fuera_cobertura={c.fuera_cobertura}"
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="importar-imile", description=__doc__)
    p.add_argument("archivo")
    p.add_argument("--cuenta", required=True, type=uuid.UUID)
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 1

    ruta = Path(args.archivo)
    try:
        datos = ruta.read_bytes()
    except OSError:
        _aviso("no se pudo leer el archivo")
        return 1

    try:
        with SessionLocal() as s:
            creada = servicio.crear_importacion(
                s,
                cuenta_id=args.cuenta,
                datos=datos,
                nombre_archivo=ruta.name,
                origen="CLI",
                principal=None,
                clave=None,
            )
            imp = servicio.procesar_importacion(s, creada.importacion.id)
    except ErrorDominio as e:
        _aviso(e.codigo)
        return 1

    print(_resumen(imp))
    if imp.error:
        _aviso(imp.error)
    return _CODIGOS.get(imp.estado, 1)


if __name__ == "__main__":
    sys.exit(main())
