"""Fábricas de vehículos, hojas de ruta y repartidores con licencia (fase 3.1, ola 0; ADR-029).

Funciones (no fixtures) para `tests/vehiculos/conftest.py`, `tests/hojas_ruta/conftest.py` y las pruebas de
los planes siguientes. Insertan directo en la base con la sesión de la prueba (sin pasar por servicios que
todavía no existen) y no confirman: todo vive en la transacción que se revierte. Con el contexto interno de
`sesion_lucg` la RLS `interno_*` de 0021 admite los INSERT.

Datos sintéticos: nombres «de prueba», números de licencia `LIC-PRUEBA-…` y placas `Z` + 2 letras + 3 dígitos
al azar (formato AAA000, nunca una placa real conocida). Fechas relativas a `hoy_bogota()`.
"""

import json
import random
import string
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.conectores.imile.normalizacion import normalizar_texto
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.fabricas import crear_actor, crear_usuario

__all__ = [
    "ActoresRutas",
    "RepartidorPrueba",
    "crear_actores_rutas",
    "crear_hoja",
    "crear_repartidor_con_usuario",
    "crear_vehiculo",
    "placa_libre",
    "placa_sintetica",
    "vehiculo_apto",
    "vehiculo_rtm_sin_fecha",
    "vehiculo_soat_vencido",
]

_AL_AZAR = random.Random()  # noqa: S311 (datos de prueba, no criptografía)


@dataclass(frozen=True)
class RepartidorPrueba:
    """Repartidor con usuario ACTIVO (`usuario_id`, el de la custodia) y ficha (`repartidor_id`, el de la
    hoja y de los conductores autorizados). Pitfall 12: no confundirlos."""

    usuario_id: uuid.UUID
    repartidor_id: uuid.UUID


@dataclass(frozen=True)
class ActoresRutas:
    """Usuarios reales de las pruebas de rutas y vehículos con sus vehículos aptos por defecto."""

    superadministrador: uuid.UUID
    coordinador: uuid.UUID
    bodega: uuid.UUID
    repartidor_a: RepartidorPrueba
    repartidor_b: RepartidorPrueba
    vehiculo_a: uuid.UUID  # apto, con repartidor A como conductor por defecto
    vehiculo_b: uuid.UUID  # apto, con repartidor B como conductor por defecto

    def __getitem__(self, rol: str) -> uuid.UUID:
        """Id de app.usuarios por rol: superadministrador, coordinador, bodega, repartidor (= A),
        repartidor_a o repartidor_b."""
        usuarios = {
            "superadministrador": self.superadministrador,
            "coordinador": self.coordinador,
            "bodega": self.bodega,
            "repartidor": self.repartidor_a.usuario_id,
            "repartidor_a": self.repartidor_a.usuario_id,
            "repartidor_b": self.repartidor_b.usuario_id,
        }
        return usuarios[rol]


def placa_sintetica() -> str:
    """Placa de prueba con formato AAA000: `Z`, dos letras y tres dígitos al azar."""
    letras = "".join(_AL_AZAR.choices(string.ascii_uppercase, k=2))
    return f"Z{letras}{_AL_AZAR.randrange(1000):03d}"


_PLACA_USADA = text("select exists (select 1 from app.vehiculos where placa = :p)")


def placa_libre(con: Session) -> str:
    """`placa_sintetica` que no esté ya en `app.vehiculos`. Las pruebas que confirman (exhaustivas de base,
    `cli_custodia`, concurrencia) dejan vehículos `Z…` en la base local; con miles de vehículos por corrida,
    una placa al azar repetida rompía de vez en cuando cualquier prueba con `vehiculos_placa` (la intermitente
    `test_permiso_por_tipo_y_rol[DESASIGNADO-administrador]` del plan 09)."""
    for _ in range(50):
        placa = placa_sintetica()
        if not con.execute(_PLACA_USADA, {"p": placa}).scalar_one():
            return placa
    raise RuntimeError("no se encontró una placa sintética libre")


def crear_repartidor_con_usuario(
    con: Session,
    *,
    categoria: str | None = "A2",
    vence: date | None = None,
    municipios: Sequence[str] = (),
    con_licencia: bool = True,
) -> RepartidorPrueba:
    """Usuario ACTIVO con rol repartidor y su ficha activa con el documento LICENCIA (categoría y vencimiento;
    por defecto A2 vigente un año). `categoria=None` deja la licencia sin categoría; `con_licencia=False`, la
    ficha sin documentos."""
    usuario = crear_usuario(con, ["repartidor"])
    nombre = f"Repartidor de prueba {uuid.uuid4().hex[:8]}"
    documentos: list[dict[str, Any]] = []
    if con_licencia:
        vence = vence if vence is not None else hoy_bogota() + timedelta(days=365)
        licencia: dict[str, Any] = {
            "tipo": "LICENCIA",
            "numero": f"LIC-PRUEBA-{uuid.uuid4().hex[:8].upper()}",
            "vence": vence.isoformat(),
        }
        if categoria is not None:
            licencia["categoria"] = categoria
        documentos.append(licencia)
    ficha = con.execute(
        text(
            "insert into app.repartidores (usuario_id, nombre, nombre_normalizado, vinculacion, activo,"
            " documentos, municipios)"
            " values (:u, :n, :nn, 'POR_ENTREGA', true, cast(:d as jsonb), :m) returning id"
        ),
        {
            "u": usuario,
            "n": nombre,
            "nn": normalizar_texto(nombre),
            "d": json.dumps(documentos),
            "m": list(municipios),
        },
    ).scalar_one()
    return RepartidorPrueba(usuario_id=usuario, repartidor_id=uuid.UUID(str(ficha)))


def crear_vehiculo(
    con: Session,
    *,
    soat_vence: date | None,
    rtm_vence: date | None,
    placa: str | None = None,
    tipo: str = "MOTO",
    categoria: str = "A1",
    capacidad: int = 30,
    activo: bool = True,
    conductores: Sequence[uuid.UUID] = (),
    por_defecto: uuid.UUID | None = None,
) -> uuid.UUID:
    """Vehículo de LUCG con sus conductores autorizados (ids de `repartidores`). `por_defecto` se agrega a los
    autorizados si no estaba (por construcción, el por defecto siempre es autorizado)."""
    vehiculo = con.execute(
        text(
            "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo,"
            " categoria_licencia_requerida, soat_vence, rtm_vence, activo)"
            " values (:p, :t, :c, 'LUCG', :cat, :s, :r, :a) returning id"
        ),
        {
            "p": placa or placa_libre(con),
            "t": tipo,
            "c": capacidad,
            "cat": categoria,
            "s": soat_vence,
            "r": rtm_vence,
            "a": activo,
        },
    ).scalar_one()
    autorizados = list(dict.fromkeys([*conductores, *([por_defecto] if por_defecto else [])]))
    for repartidor in autorizados:
        con.execute(
            text(
                "insert into app.vehiculo_conductores (vehiculo_id, repartidor_id, por_defecto)"
                " values (:v, :r, :d)"
            ),
            {"v": vehiculo, "r": repartidor, "d": repartidor == por_defecto},
        )
    return uuid.UUID(str(vehiculo))


def _vigente() -> date:
    return hoy_bogota() + timedelta(days=365)


def vehiculo_apto(con: Session, **cambios: Any) -> uuid.UUID:
    """SOAT y RTM vigentes un año (sin aviso), activo, categoría A1."""
    return crear_vehiculo(con, **{"soat_vence": _vigente(), "rtm_vence": _vigente(), **cambios})


def vehiculo_soat_vencido(con: Session, **cambios: Any) -> uuid.UUID:
    """SOAT vencido ayer (Bogotá); RTM vigente."""
    soat = hoy_bogota() - timedelta(days=1)
    return crear_vehiculo(con, **{"soat_vence": soat, "rtm_vence": _vigente(), **cambios})


def vehiculo_rtm_sin_fecha(con: Session, **cambios: Any) -> uuid.UUID:
    """RTM sin fecha (bloquea la hoja, D-15); SOAT vigente."""
    return crear_vehiculo(con, **{"soat_vence": _vigente(), "rtm_vence": None, **cambios})


def crear_hoja(
    con: Session,
    *,
    repartidor_id: uuid.UUID,
    vehiculo_id: uuid.UUID,
    fecha: date | None = None,
    estado: str = "ABIERTA",
    creada_por: uuid.UUID | None = None,
) -> uuid.UUID:
    """Hoja de ruta (por defecto de hoy en Bogotá). EN_CURSO y CERRADA nacen con la salida registrada y
    CERRADA también con el regreso (las restricciones `hojas_ruta_salida` y `hojas_ruta_regreso` lo exigen);
    el trigger de transiciones solo vigila los UPDATE."""
    creador = creada_por or uuid.uuid4()
    con_salida = estado != "ABIERTA"
    con_regreso = estado == "CERRADA"
    ahora = datetime.now(UTC)
    hoja = con.execute(
        text(
            "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, estado, creada_por,"
            " salida_autorizada_por, salida_en, regreso_recibido_por, regreso_en)"
            " values (:r, :f, :v, :e, :c, :sa, :se, :rr, :re) returning id"
        ),
        {
            "r": repartidor_id,
            "f": fecha or hoy_bogota(),
            "v": vehiculo_id,
            "e": estado,
            "c": creador,
            "sa": creador if con_salida else None,
            "se": ahora if con_salida else None,
            "rr": creador if con_regreso else None,
            "re": ahora if con_regreso else None,
        },
    ).scalar_one()
    return uuid.UUID(str(hoja))


def crear_actores_rutas(con: Session) -> ActoresRutas:
    """Superadministrador, coordinador y bodega, repartidores A y B (usuario, ficha y licencia A2 vigente) y
    un vehículo apto por repartidor con él como conductor por defecto."""
    a = crear_repartidor_con_usuario(con)
    b = crear_repartidor_con_usuario(con)
    return ActoresRutas(
        superadministrador=crear_actor(con, "superadministrador"),
        coordinador=crear_actor(con, "coordinador"),
        bodega=crear_actor(con, "bodega"),
        repartidor_a=a,
        repartidor_b=b,
        vehiculo_a=vehiculo_apto(con, por_defecto=a.repartidor_id),
        vehiculo_b=vehiculo_apto(con, por_defecto=b.repartidor_id),
    )
