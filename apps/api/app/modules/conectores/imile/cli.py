"""Importa un archivo IMILE desde la línea de comandos (D-02 de 1.2).

Uso:
    uv run python -m app.modules.conectores.imile.cli <archivo.xlsx> --cuenta <uuid>
    just importar-imile <archivo.xlsx> <cuenta>

Usa el mismo servicio que el endpoint (`crear_importacion` y `procesar_importacion`), sin reglas propias, y
procesa en el acto (no encola). Toma la base y el Storage de las variables del entorno (local por defecto).
La salida solo trae el id, el estado y los conteos; nunca valores de celdas.

Idempotency-Key = sha256(sha256(archivo) + cuenta), la misma que `scripts/importar-dev.sh` (regla 4):
reejecutar con el mismo archivo y cuenta devuelve la misma importación (y reanuda la que quedó a medias).
Un error de dominio durante el proceso deja la importación FALLIDA con su código.

Código de salida: 0 COMPLETADA, 2 COMPLETADA_CON_ERRORES, 1 FALLIDA o error.
"""

import argparse
import hashlib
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
    conteos = " ".join(f"{k}={v}" for k, v in imp.conteos.model_dump().items())
    return f"importación {imp.id}: {imp.estado} total={imp.filas_total or 0} {conteos}"


def clave_idempotencia(datos: bytes, cuenta: uuid.UUID) -> str:
    """sha256 de «sha256(archivo)\\n» + cuenta, igual que importar-dev.sh (`cut` deja el salto de línea)."""
    return hashlib.sha256(f"{hashlib.sha256(datos).hexdigest()}\n{cuenta}".encode()).hexdigest()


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

    creada: servicio.ImportacionCreada | None = None
    try:
        with SessionLocal() as s:
            creada = servicio.crear_importacion(
                s,
                cuenta_id=args.cuenta,
                datos=datos,
                nombre_archivo=ruta.name,
                origen="CLI",
                principal=None,
                clave=clave_idempotencia(datos, args.cuenta),
            )
            imp = servicio.procesar_importacion(s, creada.importacion.id)
    except ErrorDominio as e:
        _aviso(e.codigo)
        if creada is not None:  # no queda en PROCESANDO
            with SessionLocal() as s:
                servicio.marcar_fallida(s, creada.importacion.id, e.codigo)
        return 1

    print(_resumen(imp))
    if imp.error:
        _aviso(imp.error)
    return _CODIGOS.get(imp.estado, 1)


if __name__ == "__main__":
    sys.exit(main())
