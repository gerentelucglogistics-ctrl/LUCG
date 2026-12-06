"""Carga de repartidores, equivalencias DA y tarifas desde un CSV privado (fase 1.4; D-07).

Uso:
    uv run python -m app.modules.liquidacion.cli_carga <csv> --cuenta <uuid> --actor <uuid>
    just cargar-repartidores <csv> <cuenta> <actor>

Cabecera obligatoria (UTF-8): nombre,tipo_documento,numero_documento,da,no_liquidable_motivo,tarifa,
tarifa_desde,tarifa_hasta,tarifa_municipio. Cada fila trae `nombre` (repartidor, con su DA y su tarifa
opcionales) o `da` + `no_liquidable_motivo` sin nombre (DA que no es repartidor, D-09). Varias filas del
mismo repartidor con DA distintos confirman varios DA (D-10).

Garantías:
- Mismo servicio que la API (`repartidores`, `equivalencias.confirmar_por_da`): auditoría con el `--actor`.
- Idempotente: el repartidor se busca por tipo y número de documento si vienen y, si no, por nombre
  normalizado; repetir la corrida solo da `sin_cambio`.
- Nunca reasigna: un DA ya confirmado con otro destino, una tarifa que se solapa o que afectaría cargos
  y un nombre ambiguo cuentan como conflicto (código 2) y se resuelven por la API, que sí deja reversos.
- D-06: el CSV real nunca vive en el repo (ruta dentro del repo → código 1) y la salida solo trae conteos:
  jamás nombres, DA, documentos ni valores del CSV.

Código de salida: 0 sin conflictos ni filas con error, 2 con alguno, 1 fatal.
"""

import argparse
import csv
import subprocess
import sys
import uuid
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.db import SessionLocal, fijar_contexto
from app.core.errors import ErrorDominio
from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.envios.consulta import entregas_por_da
from app.modules.liquidacion.actor import actor_interno
from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from app.modules.liquidacion.equivalencias import confirmar_por_da
from app.modules.liquidacion.errores import RepartidorDuplicado, TarifaAfectaCargos, TarifaSolapada
from app.modules.liquidacion.esquemas import RepartidorCambiosIn, RepartidorIn, TarifaIn
from app.modules.liquidacion.repartidores import (
    actualizar_repartidor,
    buscar_repartidor,
    crear_repartidor,
    crear_tarifa,
    listar_tarifas,
)

COLUMNAS = (
    "nombre",
    "tipo_documento",
    "numero_documento",
    "da",
    "no_liquidable_motivo",
    "tarifa",
    "tarifa_desde",
    "tarifa_hasta",
    "tarifa_municipio",
)
_DOCUMENTO = text("select documento from app.repartidores where id = :id")
Fila = dict[str, str | None]


def _aviso(mensaje: str) -> None:
    sys.stderr.write(f"liquidacion: {mensaje}\n")


def dentro_del_repo(ruta: Path) -> bool:
    """True si la ruta (existente o no) queda dentro del repositorio git.

    Copia de `scripts/imile_comun.dentro_del_repo` (las herramientas de `scripts` no son parte de la app; hay
    una prueba de paridad). Si git falta o no responde, falla cerrado: sin la raíz no se puede probar que la
    ruta esté fuera, así que se trata como dentro.
    """
    try:
        raiz = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=Path(__file__).resolve().parent,
        ).stdout.strip()
    except (subprocess.CalledProcessError, OSError):
        return True
    return Path(ruta).resolve().is_relative_to(Path(raiz).resolve())


class _FilaInvalida(Exception):
    """La fila no cumple el formato del CSV; nunca lleva valores."""


def _celda(fila: Fila, columna: str) -> str | None:
    valor = (fila.get(columna) or "").strip()
    return valor or None


def _fecha(valor: str | None) -> date | None:
    return None if valor is None else date.fromisoformat(valor)


class _Carga:
    """Estado de una corrida: conteos y claves ya contadas (un repartidor con dos DA cuenta una vez)."""

    def __init__(self, s: Session, cuenta: uuid.UUID, actor: uuid.UUID) -> None:
        self.s = s
        self.cuenta = cuenta
        self.actor = actor
        self.conteos: Counter[str] = Counter()
        self.entregas = entregas_por_da(s, cuenta)
        self._repartidores: dict[str, uuid.UUID | None] = {}
        self._contados: set[tuple[str, ...]] = set()

    def _contar(self, conteos: Counter[str], clave: tuple[str, ...], tipo: str) -> None:
        if clave not in self._contados:
            self._contados.add(clave)
            conteos[tipo] += 1

    def _repartidor(self, fila: Fila, nombre: str, conteos: Counter[str]) -> uuid.UUID | None:
        """Busca o crea el repartidor de la fila; None si es ambiguo o duplicado (conflicto)."""
        datos = RepartidorIn(
            nombre=nombre,
            tipo_documento=_celda(fila, "tipo_documento"),
            numero_documento=_celda(fila, "numero_documento"),
        )
        clave = (
            f"doc:{datos.tipo_documento}:{datos.numero_documento}"
            if datos.numero_documento
            else f"nom:{normalizar_texto(datos.nombre)}"
        )
        if clave in self._repartidores:
            return self._repartidores[clave]
        encontrado = buscar_repartidor(
            self.s,
            tipo_documento=datos.tipo_documento,
            numero_documento=datos.numero_documento,
            nombre=datos.nombre,
        )
        if encontrado is None and datos.numero_documento:
            # Cargado antes sin documento: se completa en vez de duplicar (solo el único con ese nombre).
            por_nombre = buscar_repartidor(self.s, tipo_documento=None, numero_documento=None, nombre=nombre)
            if (
                isinstance(por_nombre, uuid.UUID)
                and self.s.execute(_DOCUMENTO, {"id": por_nombre}).scalar_one() is None
            ):
                encontrado = por_nombre
        self._repartidores[clave] = None
        if encontrado == "AMBIGUO":
            self._contar(conteos, ("rep", clave), "repartidores_conflictos")
            return None
        if encontrado is None:
            try:
                encontrado = crear_repartidor(self.s, datos, actor_id=self.actor).id
            except RepartidorDuplicado:
                self._contar(conteos, ("rep", clave), "repartidores_conflictos")
                return None
            self._contar(conteos, ("rep", clave), "repartidores_creados")
        elif datos.numero_documento and self.s.execute(_DOCUMENTO, {"id": encontrado}).scalar_one() is None:
            cambios = RepartidorCambiosIn(
                tipo_documento=datos.tipo_documento, numero_documento=datos.numero_documento
            )
            actualizar_repartidor(self.s, encontrado, cambios, actor_id=self.actor)
            self._contar(conteos, ("rep", clave), "repartidores_actualizados")
        else:
            self._contar(conteos, ("rep", clave), "repartidores_sin_cambio")
        self._repartidores[clave] = encontrado
        return encontrado

    def _da(
        self, da: str, repartidor_id: uuid.UUID | None, motivo: str | None, conteos: Counter[str]
    ) -> None:
        resultado = confirmar_por_da(
            self.s, self.cuenta, da, repartidor_id=repartidor_id, motivo=motivo, actor_id=self.actor
        )
        if resultado == "CONFLICTO":
            conteos["equivalencias_conflictos"] += 1
        elif resultado == "SIN_CAMBIO":
            conteos["equivalencias_sin_cambio"] += 1
        elif repartidor_id is None:
            conteos["equivalencias_no_liquidables"] += 1
        else:
            conteos["equivalencias_confirmadas"] += 1
        if normalizar_texto(da) not in self.entregas:
            conteos["da_sin_entregas"] += 1

    def _tarifa(self, repartidor_id: uuid.UUID, fila: Fila, conteos: Counter[str]) -> None:
        desde = _fecha(_celda(fila, "tarifa_desde"))
        if desde is None:
            raise _FilaInvalida
        datos = TarifaIn(
            valor=Decimal(_celda(fila, "tarifa") or ""),
            vigente_desde=desde,
            vigente_hasta=_fecha(_celda(fila, "tarifa_hasta")),
            municipio_codigo=_celda(fila, "tarifa_municipio"),
        )
        identidad = (datos.valor, desde, datos.vigente_hasta, datos.municipio_codigo)
        clave = ("tarifa", str(repartidor_id), *map(str, identidad))
        if clave in self._contados:
            return
        existentes = {
            (t.valor, t.vigente_desde, t.vigente_hasta, t.municipio_codigo)
            for t in listar_tarifas(self.s, repartidor_id)
        }
        if identidad in existentes:
            self._contar(conteos, clave, "tarifas_sin_cambio")
            return
        try:
            crear_tarifa(self.s, repartidor_id, datos, actor_id=self.actor)
        except (TarifaSolapada, TarifaAfectaCargos):
            self._contar(conteos, clave, "tarifas_conflictos")
            return
        self._contar(conteos, clave, "tarifas_creadas")

    def fila(self, fila: Fila) -> None:
        """Procesa una fila en su propio savepoint; sus conteos solo suman si la fila completa se aplicó."""
        nombre, da, motivo = _celda(fila, "nombre"), _celda(fila, "da"), _celda(fila, "no_liquidable_motivo")
        if nombre is None:  # solo vale un DA no liquidable: da + motivo, sin tarifa
            if da is None or motivo is None or _celda(fila, "tarifa") is not None:
                raise _FilaInvalida
        elif motivo is not None:  # un repartidor no lleva motivo de no liquidable
            raise _FilaInvalida
        conteos: Counter[str] = Counter()
        memoria = (dict(self._repartidores), set(self._contados))
        try:
            with self.s.begin_nested():
                repartidor_id = None if nombre is None else self._repartidor(fila, nombre, conteos)
                if da is not None and (nombre is None or repartidor_id is not None):
                    self._da(da, repartidor_id, motivo, conteos)
                if repartidor_id is not None and _celda(fila, "tarifa") is not None:
                    self._tarifa(repartidor_id, fila, conteos)
        except BaseException:
            self._repartidores, self._contados = memoria  # el savepoint deshizo lo que esas claves recordaban
            raise
        self.conteos.update(conteos)


def _leer(ruta: Path) -> list[Fila] | None:
    """Filas del CSV, o None si no se puede leer o la cabecera no trae las columnas."""
    try:
        with ruta.open(encoding="utf-8-sig", newline="") as f:
            lector = csv.DictReader(f)
            if not set(COLUMNAS) <= set(lector.fieldnames or ()):
                return None
            return [dict(r) for r in lector]
    except (OSError, UnicodeDecodeError, csv.Error):
        return None


def _procesar(s: Session, filas: list[Fila], cuenta: uuid.UUID, actor: uuid.UUID) -> Counter[str]:
    carga = _Carga(s, cuenta, actor)
    for n, fila in enumerate(filas, start=2):
        try:
            carga.fila(fila)
        except (_FilaInvalida, ValueError, ArithmeticError, ErrorDominio, IntegrityError) as e:
            carga.conteos["filas_con_error"] += 1
            _aviso(f"fila {n} inválida ({getattr(e, 'codigo', type(e).__name__)})")
    return carga.conteos


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="cargar-repartidores", description=__doc__)
    p.add_argument("csv")
    p.add_argument("--cuenta", required=True, type=uuid.UUID)
    p.add_argument("--actor", required=True, type=uuid.UUID)
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 1
    ruta = Path(args.csv)
    if dentro_del_repo(ruta):
        _aviso("el CSV no puede estar dentro del repositorio: use una carpeta privada")
        return 1
    filas = _leer(ruta)
    if filas is None:
        _aviso("no se pudo leer el CSV o falta una columna de la cabecera")
        return 1

    try:
        with SessionLocal() as s:
            fijar_contexto(s, None)
            actor = actor_interno(s, args.actor)
            c = _procesar(s, filas, args.cuenta, actor)
            s.commit()
            r = generar_cargos_cuenta(s, args.cuenta)
    except ErrorDominio as e:
        _aviso(e.codigo)
        return 1
    except Exception as e:  # sin traza: el texto de un error de la base trae los parámetros
        _aviso(f"carga interrumpida ({type(e).__name__})")
        return 1

    sys.stdout.write(
        f"liquidacion: repartidores creados={c['repartidores_creados']}"
        f" actualizados={c['repartidores_actualizados']} sin_cambio={c['repartidores_sin_cambio']}"
        f" conflictos={c['repartidores_conflictos']}\n"
        f"liquidacion: equivalencias confirmadas={c['equivalencias_confirmadas']}"
        f" no_liquidables={c['equivalencias_no_liquidables']} sin_cambio={c['equivalencias_sin_cambio']}"
        f" conflictos={c['equivalencias_conflictos']} da_sin_entregas={c['da_sin_entregas']}\n"
        f"liquidacion: tarifas creadas={c['tarifas_creadas']} sin_cambio={c['tarifas_sin_cambio']}"
        f" conflictos={c['tarifas_conflictos']}\n"
        f"liquidacion: filas_con_error={c['filas_con_error']}\n"
        f"cargos: generados={r.generados} sin_tarifa={r.sin_tarifa} pendientes={r.pendientes}\n"
    )
    conflictos = sum(v for k, v in c.items() if k.endswith("_conflictos")) + c["filas_con_error"]
    return 2 if conflictos else 0


if __name__ == "__main__":
    sys.exit(main())
