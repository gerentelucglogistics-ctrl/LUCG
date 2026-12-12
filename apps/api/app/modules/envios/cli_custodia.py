"""Verificación de la custodia por bulto en dev (D-20 de 2.2): sembrar y comparar, sin endpoints de escritura.

Uso:
    APP_ENV=local uv run python -m app.modules.envios.cli_custodia sembrar --cuenta <uuid> \\
        --actor-interno <usuario> --actor-repartidor <usuario>
    APP_ENV=local uv run python -m app.modules.envios.cli_custodia comparar [--cuenta <uuid>] [--limite 20]
    just custodia-dev sembrar ...   (solo dev, con el token de Railway dev)

`sembrar` registra con `registrar_evento` (el mismo servicio de la API, nunca SQL; regla 3 y D-10) un envío
sintético de dos bultos (referencia `E2E-CUSTODIA-2-2`, bultos `-1` y `-2`): ENVIO_CREADO, recepción del
bulto 1 en la bodega principal (el envío queda CON_DIFERENCIA_RECEPCION), recepción del bulto 2, CLASIFICADO
(con la zona activa del municipio de la bodega principal, ADR-028) y ASIGNADO del envío y CUSTODIA_REPARTIDOR
del bulto 1 por el repartidor. Cada paso va en su transacción con el contexto del actor que lo registra (sus
roles reales, `app.usuario_sesion`). Los ids de evento son uuid5 de la cuenta y el paso: reejecutar es
duplicado (regla 4) y reanuda una siembra interrumpida. Imprime el id del envío y conteos.

`comparar` (solo lectura, `set transaction read only`, contexto de sistema) re-deriva con `derivar_envio` cada
envío de la base (o de una cuenta) y lo compara con la proyección guardada: estado, custodia y zona del envío
y estado y custodia de cada bulto, comparación exacta (D-05, D-15: los eventos IMILE viejos derivan BODEGA
con id nulo, igual que lo guardado). Imprime conteos y a lo sumo `--limite` ids distintos.

Regla 9, cerrada por defecto: se niega (código 3) antes de abrir conexión si APP_ENV no viene explícito en el
entorno del proceso con local, test o dev (sin APP_ENV no corre: el valor por defecto de la configuración no
cuenta), o si el host o la base de DATABASE_URL o algún argumento mencionan prod. La salida nunca lleva
nombres, correos ni payloads; un error se avisa con su código de dominio o solo con el nombre de su tipo
(el texto de un error de la base trae los parámetros).

Código de salida: 0 bien, 1 diferencias o error, 3 ambiente o argumento no permitido.
"""

import argparse
import os
import sys
import uuid
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import make_url, text
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.config import get_settings
from app.core.db import SessionLocal, fijar_contexto
from app.core.errors import ErrorDominio
from app.core.usuario_sesion import cargar_usuario
from app.modules.envios.derivacion import EventoAplicable, ProyeccionEnvio, derivar_envio
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento

AMBIENTES = frozenset({"local", "test", "dev"})
NAMESPACE_CUSTODIA_2_2 = uuid.UUID("5c1e2d2a-6b0e-4c55-9a52-2d2c0e2b2202")
REFERENCIA = "E2E-CUSTODIA-2-2"
TIPO_REFERENCIA = "e2e"
BULTOS = (f"{REFERENCIA}-1", f"{REFERENCIA}-2")
LOTE = 500

_T = TipoEvento


@dataclass(frozen=True)
class Paso:
    """Un evento de la siembra: `bulto` es el índice en BULTOS (None = del envío)."""

    nombre: str
    tipo: TipoEvento
    repartidor: bool = False
    bulto: int | None = None


PASOS: tuple[Paso, ...] = (
    Paso("creado", _T.ENVIO_CREADO),
    Paso("recepcion-1", _T.RECEPCION_ESCANEO, bulto=0),
    Paso("recepcion-2", _T.RECEPCION_ESCANEO, bulto=1),
    Paso("clasificado", _T.CLASIFICADO),
    Paso("asignado", _T.ASIGNADO),
    Paso("custodia-repartidor-1", _T.CUSTODIA_REPARTIDOR, repartidor=True, bulto=0),
)


def _aviso(mensaje: str) -> None:
    sys.stderr.write(f"custodia: {mensaje}\n")


def ambiente_permitido(argv: Sequence[str]) -> bool:
    """Regla 9, cerrada por defecto: APP_ENV explícito en el entorno del proceso (no el valor por defecto
    de la configuración ni el `.env`), en local, test o dev y igual al que lee la configuración; ni el host
    ni la base de DATABASE_URL ni ningún argumento mencionan prod."""
    explicito = os.environ.get("APP_ENV", "").strip().lower()
    settings = get_settings()
    if explicito not in AMBIENTES or settings.app_env.strip().lower() != explicito:
        return False
    try:
        url = make_url(settings.database_url)
    except ArgumentError:
        return False
    destino = f"{url.host or ''} {url.database or ''}".lower()
    return "prod" not in destino and not any("prod" in a.lower() for a in argv)


def id_evento(cuenta: uuid.UUID, paso: Paso) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE_CUSTODIA_2_2, f"{cuenta}/{paso.nombre}")


# --- sembrar ---------------------------------------------------------------------------------------


def _principal(usuario: uuid.UUID) -> Principal:
    """Principal interno con los roles reales del usuario; ValueError si no es un usuario interno activo."""
    fila = cargar_usuario(usuario)
    if fila is None or fila.estado != "ACTIVO" or fila.org_tipo != "lucg":
        raise ValueError("el actor debe ser un usuario interno activo")
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=fila.roles)


def _bodega_principal(s: Session) -> tuple[uuid.UUID, uuid.UUID]:
    """(bodega principal activa, zona del CLASIFICADO): la zona activa del municipio de la bodega, donde se
    recibe el envío sintético (que no tiene municipio); si la bodega no tiene municipio, la primera zona
    activa por código."""
    fila = s.execute(
        text(
            "select b.id, (select z.id from app.zonas z where z.activo"
            " order by z.municipio_codigo is not distinct from b.municipio_codigo desc, z.codigo"
            " limit 1) as zona"
            " from app.bodegas b where b.principal and b.activo"
        )
    ).one_or_none()
    if fila is None or fila.zona is None:
        raise ValueError("no hay bodega principal activa o no hay zonas activas")
    return uuid.UUID(str(fila.id)), uuid.UUID(str(fila.zona))


def _bulto_id(s: Session, envio_id: uuid.UUID, codigo: str) -> uuid.UUID:
    fila = s.execute(
        text("select id from app.bultos where envio_id = :e and codigo = :c"), {"e": envio_id, "c": codigo}
    ).scalar_one()
    return uuid.UUID(str(fila))


@dataclass(frozen=True)
class HojaSembrada:
    """Hoja de ruta de hoy (Bogotá) del repartidor sembrado: `repartidor_id` es la ficha (Pitfall 12)."""

    hoja_ruta_id: uuid.UUID
    vehiculo_id: uuid.UUID
    repartidor_id: uuid.UUID

    def payload(self, tipo: TipoEvento) -> dict[str, str]:
        """Payload de rutas de ADR-029 §3: ASIGNADO con hoja, vehículo y ficha; CUSTODIA_REPARTIDOR desde
        ASIGNADO con hoja y vehículo."""
        payload = {"hoja_ruta_id": str(self.hoja_ruta_id), "vehiculo_id": str(self.vehiculo_id)}
        if tipo is _T.ASIGNADO:
            payload["repartidor_id"] = str(self.repartidor_id)
        return payload


_HOJA_DE_HOY = text(
    "select id, vehiculo_id from app.hojas_ruta where repartidor_id = :r"
    " and fecha = (now() at time zone 'America/Bogota')::date"
)
_VEHICULO_AUTORIZADO = text(
    "select v.id from app.vehiculos v join app.vehiculo_conductores c on c.vehiculo_id = v.id"
    " where c.repartidor_id = :r and v.activo order by c.por_defecto desc, v.placa limit 1"
)


def _placa(ficha: uuid.UUID) -> str:
    """Placa sintética estable por ficha, formato AAA000 (`Z`, dos letras y tres dígitos), nunca una real."""
    n = uuid.uuid5(NAMESPACE_CUSTODIA_2_2, f"vehiculo/{ficha}").int
    letras = "".join(chr(ord("A") + (n >> (8 * i)) % 26) for i in range(2))
    return f"Z{letras}{n % 1000:03d}"


def _vehiculo_apto(s: Session, ficha: uuid.UUID, creador: uuid.UUID) -> uuid.UUID:
    """Un vehículo activo del que la ficha es conductor autorizado; si no hay, uno de LUCG con SOAT y RTM
    vigentes un año (sin aviso, D-15) y licencia A1, con la ficha como conductor autorizado."""
    vehiculo = s.execute(_VEHICULO_AUTORIZADO, {"r": ficha}).scalar_one_or_none()
    if vehiculo is None:
        placa = _placa(ficha)
        s.execute(
            text(
                "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo,"
                " categoria_licencia_requerida, soat_vence, rtm_vence, creado_por)"
                " values (:p, 'MOTO', 30, 'LUCG', 'A1', current_date + 365, current_date + 365, :u)"
                " on conflict (placa) do nothing"
            ),
            {"p": placa, "u": creador},
        )
        vehiculo = s.execute(text("select id from app.vehiculos where placa = :p"), {"p": placa}).scalar_one()
        s.execute(
            text(
                "insert into app.vehiculo_conductores (vehiculo_id, repartidor_id) values (:v, :r)"
                " on conflict do nothing"
            ),
            {"v": vehiculo, "r": ficha},
        )
    return uuid.UUID(str(vehiculo))


def _hoja_de_hoy(s: Session, repartidor: uuid.UUID, creador: uuid.UUID) -> HojaSembrada:
    """Obtiene o crea la hoja ABIERTA de hoy (Bogotá) del repartidor (por su usuario) con un vehículo apto
    (ADR-029 §3). Idempotente: una hoja por (ficha, fecha) y el vehículo por placa. ValueError sin ficha
    activa."""
    ficha = s.execute(
        text("select id from app.repartidores where usuario_id = :u and activo"), {"u": repartidor}
    ).scalar_one_or_none()
    if ficha is None:
        raise ValueError("el repartidor no tiene ficha activa")
    fila = s.execute(_HOJA_DE_HOY, {"r": ficha}).one_or_none()
    if fila is None:
        vehiculo = _vehiculo_apto(s, ficha, creador)
        s.execute(
            text(
                "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
                " values (:r, (now() at time zone 'America/Bogota')::date, :v, :u)"
            ),
            {"r": ficha, "v": vehiculo, "u": creador},
        )
        fila = s.execute(_HOJA_DE_HOY, {"r": ficha}).one()
    return HojaSembrada(uuid.UUID(str(fila.id)), uuid.UUID(str(fila.vehiculo_id)), uuid.UUID(str(ficha)))


def _payload(paso: Paso, zona: uuid.UUID, hoja: HojaSembrada) -> dict[str, Any]:
    # ADR-028: no reejecutar sembrar en dev; el envío E2E-CUSTODIA-2-2 conserva su CLASIFICADO sin zona
    # (Pitfall 4). ADR-029 §3: ASIGNADO y CUSTODIA_REPARTIDOR llevan la hoja del repartidor sembrado.
    if paso.tipo is _T.CLASIFICADO:
        return {"zona_id": str(zona)}
    if paso.tipo in (_T.ASIGNADO, _T.CUSTODIA_REPARTIDOR):
        return hoja.payload(paso.tipo)
    return {}


def sembrar(cuenta: uuid.UUID, interno: uuid.UUID, repartidor: uuid.UUID) -> int:
    """Registra los PASOS con el servicio. Antes, con el contexto del actor interno, obtiene o crea la hoja
    ABIERTA de hoy del repartidor y un vehículo apto (ADR-029 §3): en una cuenta nueva de prueba la crea; en
    dev no se reejecuta (ADR-028: el envío E2E-CUSTODIA-2-2 de dev conserva sus eventos sin hoja)."""
    try:
        principales = {False: _principal(interno), True: _principal(repartidor)}
        with SessionLocal() as s, s.begin():
            fijar_contexto(s, principales[False])
            bodega, zona = _bodega_principal(s)
            hoja = _hoja_de_hoy(s, repartidor, interno)
    except ValueError as e:
        _aviso(str(e))
        return 1

    envio_id: uuid.UUID | None = None
    registrados = duplicados = 0
    for paso in PASOS:
        principal = principales[paso.repartidor]
        with SessionLocal() as s, s.begin():
            fijar_contexto(s, principal)
            bulto_id = None
            if paso.bulto is not None:
                assert envio_id is not None  # el primer paso crea el envío
                bulto_id = _bulto_id(s, envio_id, BULTOS[paso.bulto])
            ev = EventoNuevo(
                id=id_evento(cuenta, paso),
                envio_id=envio_id,
                bulto_id=bulto_id,
                tipo=paso.tipo,
                actor_tipo=ActorTipo.USUARIO,
                actor_id=uuid.UUID(principal.user_id),
                ubicacion_id=bodega if paso.tipo is _T.RECEPCION_ESCANEO else None,
                payload=_payload(paso, zona, hoja),
            )
            nuevo = None
            if envio_id is None:
                nuevo = DatosEnvioNuevo(
                    cuenta_id=cuenta, referencias=[(TIPO_REFERENCIA, REFERENCIA)], bultos=list(BULTOS)
                )
            r = registrar_evento(s, ev, envio_nuevo=nuevo)
        envio_id = r.envio_id
        duplicados += r.duplicado
        registrados += not r.duplicado
    print(f"envío {envio_id}: {registrados} registrados, {duplicados} duplicados")
    return 0


# --- comparar --------------------------------------------------------------------------------------

EnvioGuardado = tuple[str | None, str, uuid.UUID | None]  # (estado, custodia_tipo, custodia_id)
# (estado, custodia_tipo, custodia_id, hoja_ruta_id): la hoja vigente es parte de la proyección (ADR-029 §2).
BultoGuardado = tuple[str | None, str, uuid.UUID | None, uuid.UUID | None]


@dataclass(frozen=True)
class Guardado:
    """Proyección guardada de un envío: la fila de `app.envios` (con su zona) y la de cada bulto por id."""

    envio: EnvioGuardado
    bultos: dict[uuid.UUID, BultoGuardado]
    zona_id: uuid.UUID | None = None


def _valor(e: Any) -> str | None:
    return None if e is None else str(e.value)


def difiere(guardado: Guardado, derivada: ProyeccionEnvio) -> bool:
    """Estado, custodia y zona del envío y estado, custodia y hoja vigente de cada bulto, comparación exacta
    (D-05; la zona es parte de la proyección desde 0020, ADR-028 §1; la hoja desde 0021, ADR-029 §2)."""
    p = derivada.como_proyeccion()
    envio: EnvioGuardado = (_valor(p.estado), p.custodia_tipo.value, p.custodia_id)
    bultos: dict[uuid.UUID, BultoGuardado] = {
        b.id: (_valor(b.estado), b.custodia_tipo.value, b.custodia_id, b.hoja_ruta_id)
        for b in derivada.bultos
    }
    return (guardado.envio, guardado.zona_id, guardado.bultos) != (envio, derivada.zona_id, bultos)


def _por_envio(s: Session, sql: str, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Any]]:
    grupos: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for f in s.execute(text(sql), {"ids": ids}).mappings():
        grupos[f["envio_id"]].append(f)
    return grupos


_ENVIOS = (
    "select id, monto_recaudo, estado_operativo::text as estado, custodia_tipo::text as custodia_tipo,"
    " custodia_id, zona_id from app.envios where id > :desde"
    " and (cast(:c as uuid) is null or cuenta_id = cast(:c as uuid)) order by id limit :n"
)
_BULTOS = (
    "select envio_id, id, codigo, estado::text as estado, custodia_tipo::text as custodia_tipo, custodia_id,"
    " hoja_ruta_id from app.bultos where envio_id = any(:ids)"
)
_EVENTOS = (
    "select envio_id, id, tipo::text as tipo, actor_tipo::text as actor_tipo, hora_servidor, actor_id,"
    " ubicacion_id, payload, bulto_id from app.eventos where envio_id = any(:ids)"
)


def _iguales(cuenta: uuid.UUID | None) -> Iterator[tuple[uuid.UUID, bool]]:
    """(envío, igual a su derivación) de cada envío, por lotes, en una transacción de solo lectura."""
    with SessionLocal() as s, s.begin():
        s.execute(text("set transaction read only"))
        fijar_contexto(s, None)
        desde = uuid.UUID(int=0)
        while True:
            envios = s.execute(text(_ENVIOS), {"desde": desde, "c": cuenta, "n": LOTE}).mappings().all()
            if not envios:
                return
            ids = [e["id"] for e in envios]
            bultos, eventos = _por_envio(s, _BULTOS, ids), _por_envio(s, _EVENTOS, ids)
            for e in envios:
                yield e["id"], _igual(e, bultos[e["id"]], eventos[e["id"]])
            desde = ids[-1]


def _igual(envio: Any, bultos: list[Any], eventos: list[Any]) -> bool:
    guardado = Guardado(
        (envio["estado"], envio["custodia_tipo"], envio["custodia_id"]),
        {b["id"]: (b["estado"], b["custodia_tipo"], b["custodia_id"], b["hoja_ruta_id"]) for b in bultos},
        envio["zona_id"],
    )
    aplicables = [
        EventoAplicable(
            id=v["id"],
            tipo=TipoEvento(v["tipo"]),
            actor_tipo=ActorTipo(v["actor_tipo"]),
            hora_servidor=v["hora_servidor"],
            actor_id=v["actor_id"],
            ubicacion_id=v["ubicacion_id"],
            payload=v["payload"],
            bulto_id=v["bulto_id"],
        )
        for v in eventos
    ]
    try:
        derivada = derivar_envio(
            [(b["id"], b["codigo"]) for b in bultos], aplicables, monto_recaudo=envio["monto_recaudo"]
        )
    except (ErrorDominio, ValueError):  # no deriva (transición inválida, envío sin bultos): es distinto
        return False
    return not difiere(guardado, derivada)


def comparar(cuenta: uuid.UUID | None, limite: int) -> int:
    revisados = 0
    distintos: list[uuid.UUID] = []
    for envio_id, igual in _iguales(cuenta):
        revisados += 1
        if not igual:
            distintos.append(envio_id)
    print(f"revisados: {revisados}, iguales: {revisados - len(distintos)}, distintos: {len(distintos)}")
    for envio_id in distintos[:limite]:
        print(f"distinto: {envio_id}")
    return 1 if distintos else 0


# --- entrada ---------------------------------------------------------------------------------------


def _ejecutar(orden: Callable[[], int]) -> int:
    try:
        return orden()
    except ErrorDominio as e:
        _aviso(e.codigo)
    except Exception as e:  # el texto de un error de la base trae los parámetros: solo el tipo
        _aviso(f"operación interrumpida ({type(e).__name__})")
    return 1


def main(argv: list[str] | None = None) -> int:
    argumentos = sys.argv[1:] if argv is None else argv
    if not ambiente_permitido(argumentos):
        _aviso("solo corre en local, test o dev (regla 9)")
        return 3
    p = argparse.ArgumentParser(prog="custodia", description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    s = sub.add_parser("sembrar", help="registra el envío sintético de dos bultos con el servicio")
    s.add_argument("--cuenta", required=True, type=uuid.UUID)
    s.add_argument("--actor-interno", required=True, type=uuid.UUID)
    s.add_argument("--actor-repartidor", required=True, type=uuid.UUID)
    c = sub.add_parser("comparar", help="re-deriva cada envío y lo compara con la proyección (solo lectura)")
    c.add_argument("--cuenta", type=uuid.UUID)
    c.add_argument("--limite", type=int, default=20)
    try:
        args = p.parse_args(argumentos)
    except SystemExit:
        return 1
    if args.orden == "sembrar":
        return _ejecutar(lambda: sembrar(args.cuenta, args.actor_interno, args.actor_repartidor))
    return _ejecutar(lambda: comparar(args.cuenta, max(args.limite, 0)))


if __name__ == "__main__":
    sys.exit(main())
