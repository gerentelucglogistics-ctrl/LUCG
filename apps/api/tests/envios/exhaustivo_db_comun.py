"""Base común de la exhaustiva contra Postgres (D-16, D-19 nivel 2; R12, R13, R14; T-2.2-34, T-2.2-34b).

Módulo auxiliar (no `test_*`): lo importan `test_exhaustivo_db_usuario.py` y `test_exhaustivo_db_cruzado.py`.

- `preparar_escenario` (cuerpo de la fixture de módulo `escenario` sobre `conexion_compartida`): una cuenta
  con contrato vigente, un actor real por cada uno de los 7 roles (los externos de esa cuenta; solo el
  repartidor con ficha activa: superadministrador y coordinador SIN ficha a propósito, D-11), un segundo
  repartidor con ficha (custodio de los orígenes de
  repartidor, así TRANSFERENCIA cambia de verdad de manos) y, por cada uno de los 21 estados y cada estado de
  recaudo previo que piden los RECAUDO_*, un envío de dos bultos llevado al origen con el servicio:
  ENVIO_CREADO (con recaudo) + la cadena de recaudo + CORRECCION del coordinador al estado con la custodia
  típica de `docs/dominio/estados.md`. Nunca un INSERT directo de eventos (Pitfall 8). El origen None no
  prepara envío: el caso manda `envio_nuevo` con una referencia única.
- Hojas de ruta (ADR-029 §3): una hoja ABIERTA de hoy por repartidor (`hoja` del de la fixture, `hoja_segundo`
  del segundo), con un vehículo apto del que es conductor autorizado. El oráculo sigue honesto: los orígenes
  de rutas tienen hoja vigente por eventos reales, ADR-029 §3. ASIGNADO se prepara con CORRECCION a
  DISPONIBLE_ASIGNACION y ASIGNADO real a `hoja`; EN_PODER_REPARTIDOR, con ASIGNADO real a `hoja_segundo` y
  CUSTODIA_REPARTIDOR real del segundo repartidor. Los demás orígenes, solo CORRECCION (hoja nula).
- `payloads_db`: los payloads de la exhaustiva pura con la zona y la hoja reales; sin hoja en los orígenes H5.
  Los eventos de 3.4 llevan el payload válido que exige el servicio (Pitfall 6): `observacion` en FALTANTE,
  `decision: REINTENTAR` en NOVEDAD_DECISION y la hoja de la fixture en INTENTO_FALLIDO y REPROGRAMADO.
- `resultado_esperado`: el resultado único de un caso, en el orden del servicio (permiso → CORRECCION con su
  regla propia → oráculo de transiciones.md del plan 04 → bodega, ADR-028 §3 → custodio D-11).
- `registrar_y_comprobar`: corre el caso en un SAVEPOINT revertido y comprueba «no inserta nada» o
  proyección == derivación con el destino del oráculo.
"""

import itertools
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.core.permisos import EXTERNOS, INTERNOS, permisos_de
from app.modules.envios.errores import (
    CorreccionSinPermiso,
    CustodioInvalido,
    EnPoderRepartidor,
    EventoSinPermiso,
    HojaDeOtroRepartidor,
    HojaInvalida,
    PayloadInvalido,
    TransicionInvalida,
    ZonaRequerida,
)
from app.modules.envios.estados import (
    MARCA_CONFLICTO,
    MARCA_SIN_LLEGADA,
    ActorTipo,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.permisos_evento import PERMISO_EVENTO
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    UBICACION,
    actor_para,
    bultos_detalle,
    comparar_con_derivacion,
    datos_envio,
    nuevo_evento,
    zona_de_catalogo,
)
from tests.envios.test_exhaustivo_puro import (
    _PAYLOADS,
    _RECAUDO_PREVIO,
    ENTREGA_PRUEBA,
    HOJA_PRUEBA,
    ORIGENES_SIN_HOJA,
    REPARTIDOR_PRUEBA,
    VEHICULO_PRUEBA,
    ZONA_PRUEBA,
    Esperado,
    esperado,
    tablas,
)
from tests.fabricas import crear_actor, crear_cuenta_imile, sesion_en
from tests.fabricas_rutas import crear_hoja, vehiculo_apto

E = EstadoOperativo
T = TipoEvento
A = ActorTipo

#: Los 7 roles, en orden fijo (internos y externos de `app.core.permisos`).
ROLES: tuple[str, ...] = (
    "superadministrador",
    "coordinador",
    "bodega",
    "repartidor",
    "administrador",
    "operador",
    "consulta",
)
assert set(ROLES) == INTERNOS | EXTERNOS

#: Los 22 orígenes del nivel 1: None (envío nuevo, el evento lleva `envio_nuevo`) + los 21 estados.
ORIGENES: tuple[EstadoOperativo | None, ...] = (None, *E)
#: Tipos con actor USUARIO: los que tienen permiso (29). Los demás son solo de CONECTOR o SISTEMA.
TIPOS_USUARIO: tuple[TipoEvento, ...] = tuple(PERMISO_EVENTO)
TIPOS_SIN_USUARIO: tuple[TipoEvento, ...] = tuple(t for t in T if t not in PERMISO_EVENTO)
#: Tipos del envío (no de un bulto): con `bulto_id` son PayloadInvalido (`derivacion._del_envio`).
TIPOS_DE_ENVIO = frozenset({T.RECAUDO_COBRADO, T.RECAUDO_LEGALIZADO, T.RECAUDO_GIRADO, T.CARGO_GENERADO})
#: Tipos de bodega con payload obligatorio en el servicio (ADR-028).
TIPOS_BODEGA = frozenset({T.CLASIFICADO, T.BLOQUEADO, T.DESBLOQUEADO})

MOTIVO = "Prueba exhaustiva contra Postgres"
ESTADOS_MD = Path(__file__).resolve().parents[4] / "docs" / "dominio" / "estados.md"
_CADENA_RECAUDO: dict[EstadoRecaudo, tuple[TipoEvento, ...]] = {
    EstadoRecaudo.PENDIENTE: (),
    EstadoRecaudo.COBRADO: (T.RECAUDO_COBRADO,),
    EstadoRecaudo.LEGALIZADO: (T.RECAUDO_COBRADO, T.RECAUDO_LEGALIZADO),
}


def id_origen(origen: EstadoOperativo | None) -> str:
    return origen.value if origen else "nuevo"


@cache
def custodia_tipica() -> dict[EstadoOperativo, TipoCustodia]:
    """Columna «custodia típica» de `docs/dominio/estados.md` por estado."""
    for cab, filas in tablas(ESTADOS_MD.read_text(encoding="utf-8")):
        if "custodia típica" in cab:
            i = cab.index("custodia típica")
            return {E(f[0]): TipoCustodia(f[i]) for f in filas}
    raise AssertionError("estados.md perdió la columna «custodia típica»")


# --- escenario del módulo ------------------------------------------------------------------------------


def payload_de(tipo: TipoEvento, zona: uuid.UUID) -> dict[str, Any]:
    """Payload de bodega de la exhaustiva pura (CLASIFICADO, BLOQUEADO, DESBLOQUEADO) con la zona real.

    CLASIFICADO confirma la diferencia de recepción (D-05): así la fila CON_DIFERENCIA_RECEPCION · CLASIFICADO
    sigue VALIDA y DIFERENCIA_SIN_CONFIRMAR no aparece en la exhaustiva (la cubre test_validar_bodega.py).
    La zona es la misma de la preparación: ZONA_DISTINTA tampoco aparece.
    """
    assert tipo in TIPOS_BODEGA, tipo
    (base,) = _PAYLOADS[tipo]
    payload = {k: str(zona) if v == ZONA_PRUEBA else v for k, v in base.items()}
    if tipo is T.CLASIFICADO:
        payload["confirma_diferencia"] = True
    return payload


@dataclass(frozen=True)
class HojaEscenario:
    """Hoja de ruta real del escenario; `repartidor_ficha_id` es `repartidores.id` (Pitfall 12)."""

    hoja_id: uuid.UUID
    vehiculo_id: uuid.UUID
    repartidor_ficha_id: uuid.UUID


@dataclass(frozen=True)
class Escenario:
    cuenta: uuid.UUID
    actores: dict[str, uuid.UUID]  # rol → usuario real
    segundo_repartidor: uuid.UUID
    envios: dict[tuple[EstadoOperativo, EstadoRecaudo], uuid.UUID]
    zona: uuid.UUID  # zona activa real: la de la preparación y la de los payloads de bodega
    hoja: HojaEscenario  # del repartidor de la fixture: orígenes ASIGNADO y payloads de rutas
    hoja_segundo: HojaEscenario  # del segundo repartidor: origen EN_PODER_REPARTIDOR

    def envio(self, origen: EstadoOperativo, tipo: TipoEvento) -> uuid.UUID:
        """Envío del origen con el recaudo previo que exige el tipo (D-15 de 0.2), PENDIENTE si no."""
        return self.envios[(origen, _RECAUDO_PREVIO.get(tipo, EstadoRecaudo.PENDIENTE))]

    def rol_de(self, actor: uuid.UUID) -> str:
        return next(rol for rol, i in self.actores.items() if i == actor)


def _custodia_del_origen(
    origen: EstadoOperativo, segundo: uuid.UUID
) -> tuple[TipoCustodia, uuid.UUID | None]:
    tipo = custodia_tipica()[origen]
    return tipo, {TipoCustodia.BODEGA: UBICACION, TipoCustodia.REPARTIDOR: segundo}.get(tipo)


def _hoja_de(s: Session, usuario: uuid.UUID) -> HojaEscenario:
    """Vehículo apto con la ficha del usuario como conductor autorizado y su hoja ABIERTA de hoy (Bogotá)."""
    ficha = s.execute(
        text("select id from app.repartidores where usuario_id = :u"), {"u": usuario}
    ).scalar_one()
    vehiculo = vehiculo_apto(s, conductores=[ficha])
    hoja = crear_hoja(s, repartidor_id=ficha, vehiculo_id=vehiculo, fecha=hoy_bogota(), creada_por=usuario)
    return HojaEscenario(hoja, vehiculo, ficha)


def _payload_asignado(hoja: HojaEscenario) -> dict[str, str]:
    return {
        "hoja_ruta_id": str(hoja.hoja_id),
        "vehiculo_id": str(hoja.vehiculo_id),
        "repartidor_id": str(hoja.repartidor_ficha_id),
    }


#: Orígenes de rutas que se preparan por eventos reales con hoja (ADR-029 §3), no solo por CORRECCION.
_ORIGENES_EN_HOJA = frozenset({E.ASIGNADO, E.EN_PODER_REPARTIDOR})


def _llevar_al_origen(
    s: Session, esc_parcial: dict[str, Any], origen: EstadoOperativo, recaudo: EstadoRecaudo
) -> uuid.UUID:
    """Envío de dos bultos con recaudo, la cadena de recaudo y CORRECCION al origen, todo por el servicio.

    ASIGNADO y EN_PODER_REPARTIDOR: CORRECCION a DISPONIBLE_ASIGNACION y luego ASIGNADO real (y, para
    EN_PODER_REPARTIDOR, CUSTODIA_REPARTIDOR real del segundo repartidor) con la hoja que corresponde."""
    coordinador = esc_parcial["actores"]["coordinador"]
    guia = f"EXH{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        s,
        nuevo_evento(T.ENVIO_CREADO, A.USUARIO, actor_id=coordinador),
        envio_nuevo=datos_envio(
            esc_parcial["cuenta"], guia, bultos=[guia, f"{guia}-2"], monto_recaudo=Decimal("1000")
        ),
    )
    for tipo in _CADENA_RECAUDO[recaudo]:
        registrar_evento(s, nuevo_evento(tipo, A.USUARIO, actor_id=coordinador, envio_id=r.envio_id))
    ct, cid = _custodia_del_origen(origen, esc_parcial["segundo"])
    en_hoja = origen in _ORIGENES_EN_HOJA
    corregido = E.DISPONIBLE_ASIGNACION if en_hoja else origen
    cc, ccid = _custodia_del_origen(corregido, esc_parcial["segundo"])
    custodia: dict[str, str] = {"tipo": cc.value} | ({} if ccid is None else {"id": str(ccid)})
    payload = {
        "motivo": MOTIVO,
        "estado_destino": corregido.value,
        "custodia": custodia,
        "zona_id": str(esc_parcial["zona"]),
    }
    registrar_evento(
        s, nuevo_evento(T.CORRECCION, A.USUARIO, actor_id=coordinador, envio_id=r.envio_id, payload=payload)
    )
    if en_hoja:
        hoja: HojaEscenario = esc_parcial["hoja" if origen is E.ASIGNADO else "hoja_segundo"]
        asignado = _payload_asignado(hoja)
        registrar_evento(
            s,
            nuevo_evento(T.ASIGNADO, A.USUARIO, actor_id=coordinador, envio_id=r.envio_id, payload=asignado),
        )
        if origen is E.EN_PODER_REPARTIDOR:
            recibe = {k: asignado[k] for k in ("hoja_ruta_id", "vehiculo_id")}
            ev = nuevo_evento(
                T.CUSTODIA_REPARTIDOR,
                A.USUARIO,
                actor_id=esc_parcial["segundo"],
                envio_id=r.envio_id,
                payload=recibe,
            )
            registrar_evento(s, ev)
    detalle = bultos_detalle(s, r.envio_id)
    guardados = [(b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in detalle]
    assert guardados == [(origen.value, ct.value, cid)] * 2, f"no se preparó {origen}"
    hoja_vigente = hoja.hoja_id if en_hoja else None
    assert [b["hoja_ruta_id"] for b in detalle] == [hoja_vigente] * 2, f"hoja de {origen}"
    return r.envio_id


def preparar_escenario(conexion_compartida: Connection) -> Escenario:
    """Cuerpo de la fixture de módulo `escenario` que define cada archivo de prueba."""
    with sesion_en(conexion_compartida) as s:
        cuenta = crear_cuenta_imile(s, "Exhaustiva")
        actores = {rol: crear_actor(s, rol, cuenta_id=cuenta) for rol in ROLES}
        segundo = crear_actor(s, "repartidor")
        zona = zona_de_catalogo(s)
        hoja, hoja_segundo = _hoja_de(s, actores["repartidor"]), _hoja_de(s, segundo)
        parcial = {
            "cuenta": cuenta,
            "actores": actores,
            "segundo": segundo,
            "zona": zona,
            "hoja": hoja,
            "hoja_segundo": hoja_segundo,
        }
        envios = {
            (origen, recaudo): _llevar_al_origen(s, parcial, origen, recaudo)
            for origen, recaudo in itertools.product(E, _CADENA_RECAUDO)
        }
        s.commit()  # libera el savepoint de la sesión; la transacción del módulo se revierte al final
    return Escenario(cuenta, actores, segundo, envios, zona, hoja, hoja_segundo)


# --- resultado esperado ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Resultado:
    """Error esperado o, si no hay error, el oráculo (VALIDA, SIN_CAMBIO o CONFLICTO) con sus destinos."""

    error: type[ErrorDominio] | None = None
    oraculo: Esperado | None = None


def destino_correccion(origen: EstadoOperativo | None) -> EstadoOperativo:
    """RECIBIDO_BODEGA salvo que el origen ya lo sea (entonces DISPONIBLE_ASIGNACION); la custodia del payload
    es la BODEGA principal, así D-11 no interviene."""
    return E.DISPONIBLE_ASIGNACION if origen is E.RECIBIDO_BODEGA else E.RECIBIDO_BODEGA


def payload_correccion(origen: EstadoOperativo | None) -> dict[str, Any]:
    return {
        "motivo": MOTIVO,
        "estado_destino": destino_correccion(origen).value,
        "custodia": {"tipo": TipoCustodia.BODEGA.value, "id": str(UBICACION)},
    }


#: Orígenes y tipos cuya hoja debe ser del actor (ADR-029 §3): recibir un ASIGNADO y transferirse un bulto.
_CON_HOJA_DEL_ACTOR = frozenset(
    {(E.ASIGNADO, T.CUSTODIA_REPARTIDOR), (E.EN_PODER_REPARTIDOR, T.TRANSFERENCIA)}
)
#: Iniciar ruta, entregar y registrar la novedad: hoja vigente EN_CURSO del actor y bulto en su poder (D-02
#: de 3.3; D-01 de 3.4).
_EN_RUTA = frozenset({T.RUTA_INICIADA, T.INTENTO_EXITOSO, T.INTENTO_FALLIDO})


def resultado_esperado(
    origen: EstadoOperativo | None,
    tipo: TipoEvento,
    actor: ActorTipo,
    rol: str | None,
    *,
    por_bulto: bool = False,
) -> Resultado:
    """Resultado único del caso, en el orden de revisión de `registrar_evento` (plan 08).

    1. Actor USUARIO: tipo fuera de PERMISO_EVENTO o permiso fuera de `permisos_de([rol])` → EventoSinPermiso
       (CORRECCION → CorreccionSinPermiso). El externo actúa sobre su cuenta (D-08 no interviene) y el payload
       del SINIESTRO es válido (D-09 no interviene).
    1b. CORRECCION (fuera del oráculo del plan 04): fila `* · CORRECCION · USUARIO · (corregido)` de
       transiciones.md, solo USUARIO y solo sobre un envío existente (`derivacion._corregir`) → si no,
       TransicionInvalida; si sí, VALIDA hacia `destino_correccion` con custodia BODEGA (la del payload).
    2. Oráculo `esperado` de transiciones.md (plan 04): INVALIDA → TransicionInvalida; SIN_CAMBIO; CONFLICTO
       del CONECTOR; VALIDA con destinos.
    2b. Bodega (ADR-028 §3, `_validar_bodega`): con los payloads de `payload_de` (zona activa, la misma de
       la preparación; motivo OTRO con observación; diferencia confirmada) solo puede aparecer ZONA_REQUERIDA:
       un evento VALIDA que no es CORRECCION ni trae zona (CLASIFICADO, DESBLOQUEADO) y deja algún bulto en
       DISPONIBLE_ASIGNACION de un envío sin zona. Los envíos preparados ya tienen zona (su CORRECCION la
       trae), así que solo el origen None (envío nuevo) podría darla; hoy ninguna fila desde None llega a
       DISPONIBLE_ASIGNACION y la regla queda escrita para cuando la matriz cambie.
    2c. Rutas (ADR-029 §3, `_validar_rutas`), antes que el custodio: los envíos ASIGNADO y
       EN_PODER_REPARTIDOR llegan con hoja vigente por eventos reales y `payloads_db` manda la hoja del
       repartidor de la fixture, así la etapa solo rechaza por actor: CUSTODIA_REPARTIDOR desde ASIGNADO y
       TRANSFERENCIA desde EN_PODER_REPARTIDOR con un rol distinto de `repartidor` → HojaDeOtroRepartidor.
       Desde PENDIENTE_RECOGIDA y GUIA_CREADA (H5, sin hoja) no hay etapa de rutas, ni en el CONFLICTO del
       conector (no aplica a ningún bulto; `_validar_rutas` mira los bultos afectados).
    2d. Ruta, entrega y novedad (D-02 de 3.3, D-01 de 3.4, `_validar_en_ruta`): RUTA_INICIADA,
       INTENTO_EXITOSO e INTENTO_FALLIDO exigen la hoja vigente del bulto, del actor. EN_PODER_REPARTIDOR
       llega en la hoja del segundo repartidor → HojaDeOtroRepartidor para todo rol; los demás orígenes
       (EN_RUTA, ENTREGADO_PARCIAL, CON_NOVEDAD, REPROGRAMADO) se preparan por CORRECCION, sin hoja vigente →
       HojaInvalida. El camino válido con hoja EN_CURSO y custodia del actor lo cubren
       `test_rutas_entrega.py`, `test_rutas_novedad.py` y `test_permisos_evento.py`.
    2e. REPROGRAMADO (D-08 de 3.4, `_validar_reprogramado`): su único origen, CON_NOVEDAD, se prepara por
       CORRECCION sin hoja vigente → HojaInvalida para todo rol con permiso (lo válido, en
       `test_rutas_novedad.py`).
    2f. ASIGNADO desde un origen preparado con custodia REPARTIDOR (REPROGRAMADO, custodia típica de
       estados.md) → EnPoderRepartidor (CR-02 de la revisión de 3.4): vuelve primero a bodega.
    3. D-11: si el evento deja custodia REPARTIDOR (fila con custodia REPARTIDOR o TRANSFERENCIA entre
       repartidores), el custodio es el actor (D-12) y debe tener ficha activa: solo el repartidor de la
       fixture → si no, CustodioInvalido. BODEGA pasa siempre (el evento lleva `ubicacion_id = UBICACION`).
    """
    # 0. D-05 de 3.3: INTENTO_PARCIAL de USUARIO sin bulto_id, antes del permiso y de la matriz.
    if actor is A.USUARIO and tipo is T.INTENTO_PARCIAL and not por_bulto:
        return Resultado(PayloadInvalido)
    if actor is A.USUARIO:
        assert rol is not None
        permiso = PERMISO_EVENTO.get(tipo)
        if permiso is None or permiso not in permisos_de([rol]):
            return Resultado(CorreccionSinPermiso if tipo is T.CORRECCION else EventoSinPermiso)
    if tipo is T.CORRECCION:
        if actor is not A.USUARIO or origen is None:
            return Resultado(TransicionInvalida)
        destino = (destino_correccion(origen), TipoCustodia.BODEGA.value)
        return Resultado(oraculo=Esperado("VALIDA", frozenset({destino})))
    o = esperado(origen, tipo, actor)
    if o.tipo == "INVALIDA":
        return Resultado(TransicionInvalida)
    a_disponible = o.tipo == "VALIDA" and any(h is E.DISPONIBLE_ASIGNACION for h, _ in o.destinos)
    if a_disponible and origen is None and tipo not in (T.CLASIFICADO, T.DESBLOQUEADO):
        return Resultado(ZonaRequerida)
    # ADR-029 §3: rutas antes que custodio (2c); un CONFLICTO del conector no aplica a ningún bulto.
    if (origen, tipo) in _CON_HOJA_DEL_ACTOR and o.tipo != "CONFLICTO" and rol != "repartidor":
        return Resultado(HojaDeOtroRepartidor)
    if tipo in _EN_RUTA and o.tipo != "CONFLICTO":  # 2d
        return Resultado(HojaDeOtroRepartidor if origen in _ORIGENES_EN_HOJA else HojaInvalida)
    if tipo is T.REPROGRAMADO and o.tipo == "VALIDA":  # 2e
        return Resultado(HojaInvalida)
    # 2f (CR-02 de la revisión de 3.4): nunca se asigna desde la custodia de un repartidor.
    if tipo is T.ASIGNADO and o.tipo == "VALIDA" and origen is not None:
        if custodia_tipica()[origen] is TipoCustodia.REPARTIDOR:
            return Resultado(EnPoderRepartidor)
    deja_repartidor = (o.tipo == "VALIDA" and any(c == "REPARTIDOR" for _, c in o.destinos)) or (
        o.tipo == "SIN_CAMBIO" and o.mueve_custodia
    )
    if deja_repartidor and rol != "repartidor":
        return Resultado(CustodioInvalido)
    return Resultado(oraculo=o)


def resultado_dirigido(origen: EstadoOperativo, tipo: TipoEvento, rol: str) -> Resultado:
    """El mismo evento con `bulto_id`: tras el permiso, un tipo del envío con bulto es PayloadInvalido."""
    r = resultado_esperado(origen, tipo, A.USUARIO, rol, por_bulto=True)
    if r.error in (EventoSinPermiso, CorreccionSinPermiso):
        return r
    if tipo in TIPOS_DE_ENVIO:
        return Resultado(PayloadInvalido)
    return r


# --- ejecución y comprobación de un caso -----------------------------------------------------------------

_FOTO = text(
    "select (select count(*) from app.eventos where cuenta_id = :c),"
    " (select count(*) from app.envios where cuenta_id = :c),"
    " (select count(*) from app.bultos where cuenta_id = :c),"
    " (select count(*) from app.auditoria),"
    " (select to_jsonb(e)::text from app.envios e where e.id = :e),"
    " (select jsonb_agg(to_jsonb(b) order by b.codigo, b.id)::text from app.bultos b where b.envio_id = :e)"
)


def foto(s: Session, cuenta: uuid.UUID, envio_id: uuid.UUID | None) -> tuple[Any, ...]:
    """Conteos de eventos, envíos y bultos de la cuenta, auditoría, y la fila del envío y de sus bultos."""
    return tuple(s.execute(_FOTO, {"c": cuenta, "e": envio_id}).one())


def _custodia_destino(
    literal: str, previo: dict[str, Any] | None, actor_id: uuid.UUID | None
) -> tuple[str, uuid.UUID | None]:
    """D-12: «(igual)» conserva la del bulto, REPARTIDOR = actor, BODEGA = ubicación, otra = sin id."""
    if literal == "(igual)":
        assert previo is not None
        return previo["custodia_tipo"], previo["custodia_id"]
    return literal, {"REPARTIDOR": actor_id, "BODEGA": UBICACION}.get(literal)


def payloads_db(
    esc: Escenario, origen: EstadoOperativo | None, tipo: TipoEvento, rol: str | None
) -> list[dict[str, Any]]:
    """Payloads del caso: CORRECCION y bodega con la zona real; los de rutas de la exhaustiva pura con la hoja
    real (ADR-029 §3) y sin hoja en los orígenes H5.

    Todo rol manda la hoja del repartidor de la fixture (`esc.hoja`, la vigente de los envíos ASIGNADO) y la
    TRANSFERENCIA lleva `entrega_repartidor_id` = segundo repartidor (custodio de EN_PODER_REPARTIDOR, su
    `usuarios.id`); `rol` no cambia el payload:
    así la regla de rutas rechaza por actor, no por payload. Los eventos de 3.4 llevan su payload válido
    (`_PAYLOADS_3_4`, Pitfall 6): el rechazo lo decide la matriz, la hoja o el actor, nunca la forma.
    """
    del rol  # mismo payload para todo rol (ver docstring)
    if tipo is T.CORRECCION:
        return [payload_correccion(origen)]
    if tipo in TIPOS_BODEGA:
        return [payload_de(tipo, esc.zona)]
    if origen is not None and (origen, tipo) in ORIGENES_SIN_HOJA:
        return [{}]
    if tipo in _PAYLOADS_3_4:
        return [_PAYLOADS_3_4[tipo](esc.hoja)]
    reales = {
        HOJA_PRUEBA: str(esc.hoja.hoja_id),
        VEHICULO_PRUEBA: str(esc.hoja.vehiculo_id),
        REPARTIDOR_PRUEBA: str(esc.hoja.repartidor_ficha_id),
        ENTREGA_PRUEBA: str(esc.segundo_repartidor),
    }
    return [
        {k: reales.get(v, v) if isinstance(v, str) else v for k, v in base.items()}
        for base in _PAYLOADS.get(tipo, [{}])
    ]


def _payload_novedad(h: HojaEscenario) -> dict[str, Any]:
    return {"hoja_ruta_id": str(h.hoja_id), "vehiculo_id": str(h.vehiculo_id), "causa": "AUSENTE"}


#: Payloads válidos de los eventos de 3.4 (D-01, D-08, D-11, D-15): la observación del faltante, una
#: decisión del catálogo, la hoja de la fixture (con vehículo y causa) en la novedad y en la reprogramación.
_PAYLOADS_3_4: dict[TipoEvento, Callable[[HojaEscenario], dict[str, Any]]] = {
    T.FALTANTE: lambda _h: {"observacion": "prueba exhaustiva"},
    T.NOVEDAD_DECISION: lambda _h: {"decision": "REINTENTAR"},
    T.INTENTO_FALLIDO: _payload_novedad,
    T.REPROGRAMADO: lambda h: {"hoja_ruta_id": str(h.hoja_id)},
}


def registrar_y_comprobar(
    s: Session,
    esc: Escenario,
    origen: EstadoOperativo | None,
    tipo: TipoEvento,
    actor: ActorTipo,
    rol: str | None,
    *,
    dirigido: bool = False,
) -> None:
    """Un caso (con cada payload mínimo del tipo), cada uno en un SAVEPOINT que se revierte."""
    caso = f"{id_origen(origen)} · {tipo.value} · {actor.value} · {rol}{' · por bulto' if dirigido else ''}"
    if dirigido:
        assert origen is not None and rol is not None
        r = resultado_dirigido(origen, tipo, rol)
    else:
        r = resultado_esperado(origen, tipo, actor, rol)
    actor_id = esc.actores[rol] if actor is A.USUARIO and rol is not None else None
    alcanzados: set[EstadoOperativo] = set()
    for payload in payloads_db(esc, origen, tipo, rol):
        savepoint = s.begin_nested()
        try:
            alcanzado = _un_caso(s, esc, origen, tipo, actor, actor_id, payload, r, dirigido, caso)
            if alcanzado is not None:
                alcanzados.add(alcanzado)
        finally:
            savepoint.rollback()
    if r.oraculo is not None and r.oraculo.tipo == "VALIDA":
        assert alcanzados == {hacia for hacia, _ in r.oraculo.destinos}, f"{caso}: faltan destinos"


def _un_caso(
    s: Session,
    esc: Escenario,
    origen: EstadoOperativo | None,
    tipo: TipoEvento,
    actor: ActorTipo,
    actor_id: uuid.UUID | None,
    payload: dict[str, Any],
    r: Resultado,
    dirigido: bool,
    caso: str,
) -> EstadoOperativo | None:
    envio_id = None if origen is None else esc.envio(origen, tipo)
    previos = [] if envio_id is None else bultos_detalle(s, envio_id)
    nuevo = None
    if origen is None:
        guia = f"NVO{uuid.uuid4().hex[:10].upper()}"
        nuevo = datos_envio(esc.cuenta, guia, bultos=[guia, f"{guia}-2"])
    ev = nuevo_evento(
        tipo,
        actor,
        actor_id=actor_id,
        envio_id=envio_id,
        bulto_id=previos[0]["id"] if dirigido else None,
        ubicacion_id=UBICACION,
        payload=payload,
    )
    antes = foto(s, esc.cuenta, envio_id)

    if r.error is not None:
        with pytest.raises(r.error):
            registrar_evento(s, ev, envio_nuevo=nuevo)
            pytest.fail(f"{caso}: debía dar {r.error.__name__}")
        assert foto(s, esc.cuenta, envio_id) == antes, f"{caso}: el rechazo insertó algo"
        return None

    try:
        res = registrar_evento(s, ev, envio_nuevo=nuevo)
    except ErrorDominio as e:
        pytest.fail(f"{caso}: se esperaba {r.oraculo} y dio {type(e).__name__}: {e}")
    assert res.envio_creado is (origen is None), caso
    despues = foto(s, esc.cuenta, res.envio_id)
    es_correccion = int(tipo is T.CORRECCION)
    assert despues[:4] == (
        antes[0] + 1,
        antes[1] + int(origen is None),
        antes[2] + 2 * int(origen is None),
        antes[3] + es_correccion,
    ), caso
    comparar_con_derivacion(s, res.envio_id)  # D-05: bultos y envío == derivar_envio de lo guardado
    return _comprobar_destino(s, res.envio_id, ev.id, previos, r, origen, actor_id, dirigido, caso)


def _comprobar_destino(
    s: Session,
    envio_id: uuid.UUID,
    evento_id: uuid.UUID,
    previos: list[dict[str, Any]],
    r: Resultado,
    origen: EstadoOperativo | None,
    actor_id: uuid.UUID | None,
    dirigido: bool,
    caso: str,
) -> EstadoOperativo | None:
    o = r.oraculo
    assert o is not None
    bultos = bultos_detalle(s, envio_id)
    marcas = set(s.execute(text("select marcas from app.envios where id = :e"), {"e": envio_id}).scalar_one())
    conflicto = s.execute(
        text("select payload -> '_servidor' ->> 'conflicto' from app.eventos where id = :i"), {"i": evento_id}
    ).scalar_one()
    terna = [(b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in bultos]
    terna_previa = [(b["estado"], b["custodia_tipo"], b["custodia_id"]) for b in previos]
    # Con bulto_id solo cambia el primero; el resto queda como estaba.
    if dirigido:
        assert terna[1:] == terna_previa[1:], f"{caso}: cambió un bulto no dirigido"
    objetivos = bultos[:1] if dirigido else bultos

    if o.tipo == "CONFLICTO":
        assert terna == terna_previa, f"{caso}: el conflicto cambió bultos"
        assert MARCA_CONFLICTO in marcas and conflicto is not None, caso
        return None
    assert conflicto is None, caso
    if o.tipo == "SIN_CAMBIO":
        for b, p in zip(objetivos, previos, strict=False):
            custodia = (
                ("REPARTIDOR", actor_id) if o.mueve_custodia else (p["custodia_tipo"], p["custodia_id"])
            )
            assert (b["estado"], b["custodia_tipo"], b["custodia_id"]) == (p["estado"], *custodia), caso
        return None

    destinos = dict(o.destinos)
    estados = {b["estado"] for b in objetivos}
    assert len(estados) == 1, f"{caso}: los bultos quedaron en {estados}"
    hacia = E(estados.pop())
    assert hacia in destinos, f"{caso}: llegó a {hacia}"
    for i, b in enumerate(objetivos):
        previo = previos[i] if previos else None
        custodia = _custodia_destino(destinos[hacia], previo, actor_id)
        assert (b["custodia_tipo"], b["custodia_id"]) == custodia, f"{caso}: custodia {b['custodia_tipo']}"
    if origen is None and hacia is E.ENTREGADO:
        assert MARCA_SIN_LLEGADA in marcas, caso
    return hacia


def rol_de_actor_para(esc: Escenario, tipo: TipoEvento) -> str:
    """El rol del actor de `actor_para` (primer rol interno con el permiso del tipo)."""
    return esc.rol_de(actor_para(esc.actores, tipo))


def recorrer(
    s: Session,
    esc: Escenario,
    origen: EstadoOperativo | None,
    casos: Iterable[tuple[TipoEvento, ActorTipo, str | None]],
) -> int:
    """Corre cada (tipo, actor, rol) sobre el origen, sin bulto_id, y devuelve cuántos recorrió."""
    n = 0
    for tipo, actor, rol in casos:
        registrar_y_comprobar(s, esc, origen, tipo, actor, rol)
        n += 1
    return n
