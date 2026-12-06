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

Terminada la importación (COMPLETADA o COMPLETADA_CON_ERRORES), recalcula en el acto los hallazgos de calidad
de los días afectados (D-11) e imprime `calidad: dias=N hallazgos=M`. Un error del recalculo se avisa con su
código (dominio) o solo con el nombre de su tipo (cualquier otro, p. ej. la base; nunca su texto, que trae
los parámetros) y no cambia el código de salida (lo repara `just recalcular-calidad` o el periódico).

Después genera en el acto los cargos de la cuenta (D-03 de 1.4, `generar_cargos_cuenta`) e imprime
`cargos: generados=N sin_tarifa=M pendientes=K`. Un error se avisa igual (código o nombre del tipo) y tampoco
cambia el código de salida (lo repara el periódico `reconciliar_cargos`).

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
from app.modules.conectores.imile.calidad_servicio import (
    cuenta_de_importacion,
    dias_afectados,
    recalcular_dia,
)
from app.modules.conectores.imile.esquemas import ImportacionOut
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta

_CODIGOS = {"COMPLETADA": 0, "COMPLETADA_CON_ERRORES": 2}
assert _CODIGOS.keys() == servicio.COMPLETADAS  # un estado completado nuevo necesita su código de salida


def _aviso(mensaje: str) -> None:
    print(f"imile: {mensaje}", file=sys.stderr)


def aviso_sin_recalcular(e: Exception) -> str:
    """Solo el nombre del tipo: str() de un error de SQLAlchemy trae la sentencia y sus parámetros."""
    return f"calidad sin recalcular ({type(e).__name__})"


def _resumen(imp: ImportacionOut) -> str:
    conteos = " ".join(f"{k}={v}" for k, v in imp.conteos.model_dump().items())
    return f"importación {imp.id}: {imp.estado} total={imp.filas_total or 0} {conteos}"


def clave_idempotencia(datos: bytes, cuenta: uuid.UUID) -> str:
    """sha256 de «sha256(archivo)\\n» + cuenta, igual que importar-dev.sh (`cut` deja el salto de línea)."""
    return hashlib.sha256(f"{hashlib.sha256(datos).hexdigest()}\n{cuenta}".encode()).hexdigest()


def _recalcular_calidad(importacion_id: uuid.UUID) -> None:
    """Recalcula en el acto los días que tocó la importación; solo conteos en la salida."""
    try:
        with SessionLocal() as s:
            cuenta, dias = dias_afectados(s, importacion_id)
            hallazgos = sum(recalcular_dia(s, cuenta, dia).hallazgos for dia in dias)
    except ErrorDominio as e:
        _aviso(e.codigo)
        return
    except Exception as e:  # p. ej. la base: no cambia el código de salida de la importación
        _aviso(aviso_sin_recalcular(e))
        return
    print(f"calidad: dias={len(dias)} hallazgos={hallazgos}")


def _generar_cargos(importacion_id: uuid.UUID) -> None:
    """Genera en el acto los cargos que faltan de la cuenta de la importación; solo conteos en la salida."""
    try:
        with SessionLocal() as s:
            cuenta = cuenta_de_importacion(s, importacion_id)
            r = generar_cargos_cuenta(s, cuenta)
    except ErrorDominio as e:
        _aviso(e.codigo)
        return
    except Exception as e:  # p. ej. la base: no cambia el código de salida de la importación
        _aviso(f"cargos sin generar ({type(e).__name__})")
        return
    print(f"cargos: generados={r.generados} sin_tarifa={r.sin_tarifa} pendientes={r.pendientes}")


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
    if imp.estado in servicio.COMPLETADAS:
        _recalcular_calidad(imp.id)
        _generar_cargos(imp.id)
    return _CODIGOS.get(imp.estado, 1)


if __name__ == "__main__":
    sys.exit(main())
