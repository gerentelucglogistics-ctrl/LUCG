"""Reporte del conteo al cierre: lógico, grupos y «se movió durante el conteo» (fase 2.5; D-07, D-09, D-11).

Conteos reales (abrir y leer por el servicio) sobre la bodega principal; los eventos van por
`registrar_evento`. `abierto_en` y la hora de los eventos usan clock_timestamp(), así que lo registrado antes
de abrir queda fuera de la ventana aunque todo corra en una sola transacción. Solo se miran los bultos de cada
prueba: la base puede tener otros bultos en bodega.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.bodega.bloqueos import retener
from app.modules.bodega.esquemas import RetencionIn
from app.modules.envios.derivacion import EventoAplicable
from app.modules.envios.errores import TransicionInvalida
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.inventario import conteos, reporte
from app.modules.inventario.contenido import ContenidoConteo
from app.modules.inventario.conteos import abrir_conteo
from app.modules.inventario.esquemas import AbrirConteoIn
from app.modules.inventario.lecturas import leer_en_conteo
from app.modules.inventario.reporte import bultos_movidos, calcular_reporte
from app.modules.recepcion.contenido import huella
from tests.envios.conftest import UBICACION, Actores, de_usuario, hoja_de, payload_bodega, payload_rutas
from tests.fabricas import CONTEXTO_COORDINADOR
from tests.fabricas_bodega import (
    EnvioBultos,
    crear_envio_bultos,
    crear_rotulo_repetido,
    crear_zona,
    envio_imile_legado,
    zona_de_municipio,
)
from tests.inventario.conftest import BODEGA_PRINCIPAL
from tests.recepcion.conftest import crear_cuenta_relacion

E = EstadoOperativo
T = TipoEvento
HORA = datetime(2026, 12, 11, 15, 0, tzinfo=UTC)


# --- ayudas ---------------------------------------------------------------------------------------------


def _abrir(s: Session, p: Principal, **filtros: uuid.UUID) -> uuid.UUID:
    datos = AbrirConteoIn(bodega_id=BODEGA_PRINCIPAL, **filtros)
    return abrir_conteo(s, p, datos=datos, clave=str(uuid.uuid4())).id


def _leer(s: Session, p: Principal, conteo_id: uuid.UUID, codigo: str) -> str:
    r = leer_en_conteo(
        s, p, conteo_id=conteo_id, codigo=codigo, hora_dispositivo=HORA, clave=str(uuid.uuid4())
    )
    return r.resultado


def _reporte(s: Session, conteo_id: uuid.UUID, actor: uuid.UUID) -> ContenidoConteo:
    fila = conteos._fila(s, conteo_id)
    cerrado_en = s.execute(text("select clock_timestamp()")).scalar_one()
    return calcular_reporte(s, fila, cerrado_en, cerrado_por=actor)


def _grupos(c: ContenidoConteo) -> dict[uuid.UUID, str]:
    return {r.bulto_id: r.grupo for r in c.renglones if r.bulto_id is not None}


def _evento(s: Session, actores: Actores, tipo: TipoEvento, e: EnvioBultos, **kw: Any) -> None:
    """Evento del actor real con el permiso del tipo; el contexto vuelve al interno sin usuario (abrir y leer
    lo dejan con el usuario de bodega). Sin payload: el de bodega y, en los eventos de rutas, la hoja de hoy
    del repartidor de `actores` (ADR-029 §3)."""
    s.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
    if "payload" in kw:
        payload = kw.pop("payload")
    else:
        hoja = hoja_de(s, actores["repartidor"])
        payload = payload_bodega(tipo, zona_de_municipio(s)) | payload_rutas(tipo, hoja)
    registrar_evento(s, de_usuario(actores, tipo, envio_id=e.envio_id, payload=payload, **kw))


def _uno(s: Session, cuenta: uuid.UUID, actores: Actores, estado: E = E.RECIBIDO_BODEGA) -> EnvioBultos:
    return crear_envio_bultos(s, cuenta, n=1, estado=estado, actores=actores)


# --- grupos ---------------------------------------------------------------------------------------------


def test_presente_no_encontrado_y_fuera_de_inventario(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    a = _uno(s, cuenta_directo, actores)
    b = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    c = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    _evento(s, actores, T.ASIGNADO, c)
    conteo = _abrir(s, bodega)
    assert _leer(s, bodega, conteo, a.codigos[0]) == "LEIDO"
    assert _leer(s, bodega, conteo, c.codigos[0]) == "LEIDO"

    contenido = _reporte(s, conteo, actores["coordinador"])
    grupos = _grupos(contenido)
    assert grupos[a.bultos[0]] == "PRESENTE"
    assert grupos[b.bultos[0]] == "NO_ENCONTRADO"
    assert grupos[c.bultos[0]] == "FUERA_DE_INVENTARIO"
    (fuera,) = [r for r in contenido.renglones if r.bulto_id == c.bultos[0]]
    assert (fuera.estado, fuera.custodia_tipo, fuera.custodia_id) == ("ASIGNADO", "BODEGA", UBICACION)
    assert fuera.guia_lucg and fuera.codigo_mostrado and fuera.cuenta_id == cuenta_directo
    assert set(contenido.totales) == {
        "PRESENTE",
        "NO_ENCONTRADO",
        "FUERA_DE_INVENTARIO",
        "NO_IDENTIFICADO",
        "MOVIDO",
        "FUERA_DEL_FILTRO",
    }
    assert contenido.totales["FUERA_DE_INVENTARIO"] >= 1 and contenido.totales["PRESENTE"] >= 1


def test_fuera_de_otra_bodega(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """Un bulto leído en la bodega principal pero bajo custodia de otra bodega es FUERA_DE_INVENTARIO."""
    s = sesion_lucg
    a = _uno(s, cuenta_directo, actores)
    s.execute(text("reset role"))  # lucg_api no escribe el catálogo de bodegas
    try:
        otra = s.execute(
            text("insert into app.bodegas (codigo, nombre) values (:c, 'Otra') returning id"),
            {"c": f"OTRA_{uuid.uuid4().hex[:6].upper()}"},
        ).scalar_one()
    finally:
        s.execute(text("set local role lucg_api"))
    # El conteo es de la otra bodega: el bulto de la principal leído allí está fuera de su inventario.
    conteo_otra = abrir_conteo(s, bodega, datos=AbrirConteoIn(bodega_id=otra), clave=str(uuid.uuid4())).id
    assert _leer(s, bodega, conteo_otra, a.codigos[0]) == "LEIDO"
    assert _grupos(_reporte(s, conteo_otra, actores["coordinador"]))[a.bultos[0]] == "FUERA_DE_INVENTARIO"


def test_imile_legado_sin_custodia_id_es_presente(
    sesion_lucg: Session, actores: Actores, cuenta_imile: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    codigo = f"IML{uuid.uuid4().hex[:10].upper()}"
    envio = envio_imile_legado(s, cuenta_imile, [codigo])
    bulto = s.execute(text("select id from app.bultos where envio_id = :e"), {"e": envio}).scalar_one()
    conteo = _abrir(s, bodega)
    assert _leer(s, bodega, conteo, codigo) == "LEIDO"
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[bulto] == "PRESENTE"


def test_no_identificado_con_veces(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    rotulo, _ = crear_rotulo_repetido(s, cuenta_directo, actores=actores)
    conteo = _abrir(s, bodega)
    desconocido = f"NADA{uuid.uuid4().hex[:8].upper()}"
    assert _leer(s, bodega, conteo, desconocido) == "NO_IDENTIFICADO"
    assert _leer(s, bodega, conteo, desconocido) == "NO_IDENTIFICADO"
    assert _leer(s, bodega, conteo, rotulo) == "AMBIGUO"
    contenido = _reporte(s, conteo, actores["coordinador"])
    sin_id = {r.codigo_leido: r.veces for r in contenido.renglones if r.grupo == "NO_IDENTIFICADO"}
    assert sin_id == {desconocido: 2, rotulo: 1}
    assert contenido.totales["NO_IDENTIFICADO"] == 2


# --- filtros (Pitfalls 6 y 10) --------------------------------------------------------------------------


def test_filtro_cuenta_fuera_del_filtro(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    otra = crear_cuenta_relacion(s, "DIRECTO")
    x = _uno(s, cuenta_directo, actores)
    y_leido = _uno(s, otra, actores)
    y_no_leido = _uno(s, otra, actores)
    conteo = _abrir(s, bodega, filtro_cuenta_id=cuenta_directo)
    _leer(s, bodega, conteo, y_leido.codigos[0])
    contenido = _reporte(s, conteo, actores["coordinador"])
    grupos = _grupos(contenido)
    assert grupos[x.bultos[0]] == "NO_ENCONTRADO"
    assert grupos[y_leido.bultos[0]] == "FUERA_DEL_FILTRO"
    assert y_no_leido.bultos[0] not in grupos
    assert contenido.conteo.filtro_cuenta_id == cuenta_directo and contenido.conteo.filtro_cuenta


def test_filtro_zona_unica_del_municipio(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """Envío sin zona (RECIBIDO_BODEGA) en un municipio con una sola zona activa: cuenta en esa zona."""
    s = sesion_lucg
    zona = zona_de_municipio(s)
    e = _uno(s, cuenta_directo, actores)
    assert s.execute(text("select zona_id from app.envios where id = :e"), {"e": e.envio_id}).scalar() is None
    conteo = _abrir(s, bodega, filtro_zona_id=zona)
    contenido = _reporte(s, conteo, actores["coordinador"])
    assert _grupos(contenido)[e.bultos[0]] == "NO_ENCONTRADO"
    (r,) = [r for r in contenido.renglones if r.bulto_id == e.bultos[0]]
    assert r.zona is not None


def test_filtro_zona_dos_zonas_en_el_municipio(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    zona = zona_de_municipio(s)
    crear_zona(s)
    e = _uno(s, cuenta_directo, actores)
    conteo = _abrir(s, bodega, filtro_zona_id=zona)
    assert e.bultos[0] not in _grupos(_reporte(s, conteo, actores["coordinador"]))


# --- movidos --------------------------------------------------------------------------------------------


def test_movido_recibido_en_la_ventana(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    conteo = _abrir(s, bodega)
    e = _uno(s, cuenta_directo, actores)  # RECEPCION_ESCANEO después de abrir
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "MOVIDO"


def test_movido_desbloqueado_sigue_no_encontrado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores, E.BLOQUEADO_BODEGA)
    conteo = _abrir(s, bodega)
    _evento(s, actores, T.DESBLOQUEADO, e)
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "NO_ENCONTRADO"


def test_movido_leido_y_asignado_no_es_fuera(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    conteo = _abrir(s, bodega)
    _leer(s, bodega, conteo, e.codigos[0])
    _evento(s, actores, T.ASIGNADO, e)
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "MOVIDO"


def test_movido_clasificado_sigue_no_encontrado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores)
    conteo = _abrir(s, bodega)
    _evento(s, actores, T.CLASIFICADO, e)
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "NO_ENCONTRADO"


def test_movido_bloqueado_desde_recibido_sigue_no_encontrado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """BLOQUEADO está en el prefiltro, pero RECIBIDO_BODEGA → BLOQUEADO_BODEGA no cambia la pertenencia."""
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores)
    conteo = _abrir(s, bodega)
    datos = RetencionIn.model_validate(
        {"envio_id": e.envio_id, "motivo": "RETENIDO_POR_CUENTA", "hora_dispositivo": HORA}
    )
    assert retener(s, bodega, datos=datos, clave=str(uuid.uuid4())).retenidos == 1
    estado = s.execute(text("select estado::text from app.bultos where id = :b"), {"b": e.bultos[0]})
    assert estado.scalar_one() == "BLOQUEADO_BODEGA"
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "NO_ENCONTRADO"


def test_movido_correccion_solo_zona_sigue_no_encontrado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    otra_zona = crear_zona(s)
    conteo = _abrir(s, bodega)
    _evento(s, actores, T.CORRECCION, e, payload={"motivo": "Zona equivocada", "zona_id": str(otra_zona)})
    zona = s.execute(text("select zona_id from app.envios where id = :e"), {"e": e.envio_id}).scalar_one()
    assert zona == otra_zona
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "NO_ENCONTRADO"


def test_movido_saliente_no_leido(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """En el grupo al abrir, ASIGNADO durante la ventana y todavía ASIGNADO al cierre: no desaparece."""
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    conteo = _abrir(s, bodega)
    _evento(s, actores, T.ASIGNADO, e)
    contenido = _reporte(s, conteo, actores["coordinador"])
    assert _grupos(contenido)[e.bultos[0]] == "MOVIDO"
    (r,) = [r for r in contenido.renglones if r.bulto_id == e.bultos[0]]
    assert r.estado == "ASIGNADO" and r.guia_lucg


def test_movido_saliente_ajeno_no_aparece(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    """ASIGNADO desde antes de abrir y ENTREGADO (por CORRECCION) en la ventana: nunca estuvo en el grupo."""
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    _evento(s, actores, T.ASIGNADO, e)
    conteo = _abrir(s, bodega)
    payload = {"motivo": "Entregado", "estado_destino": "ENTREGADO", "custodia": {"tipo": "DESTINATARIO"}}
    _evento(s, actores, T.CORRECCION, e, payload=payload)
    assert e.bultos[0] not in _grupos(_reporte(s, conteo, actores["coordinador"]))


def test_movido_saliente_otra_cuenta_no_aparece(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    otra = crear_cuenta_relacion(s, "DIRECTO")
    y = _uno(s, otra, actores, E.DISPONIBLE_ASIGNACION)
    conteo = _abrir(s, bodega, filtro_cuenta_id=cuenta_directo)
    _evento(s, actores, T.ASIGNADO, y)
    assert y.bultos[0] not in _grupos(_reporte(s, conteo, actores["coordinador"]))


def test_movido_sale_y_vuelve(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores, E.DISPONIBLE_ASIGNACION)
    conteo = _abrir(s, bodega)
    _evento(s, actores, T.ASIGNADO, e)
    _evento(s, actores, T.DESASIGNADO, e)
    estado = s.execute(text("select estado::text from app.bultos where id = :b"), {"b": e.bultos[0]})
    assert estado.scalar_one() == "DISPONIBLE_ASIGNACION"
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "MOVIDO"


def test_movido_derivacion_falla_queda_no_encontrado(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    bodega: Principal,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Si los eventos del envío no derivan, sus bultos no se tratan como movidos y se avisa a Sentry."""
    s = sesion_lucg
    conteo = _abrir(s, bodega)
    e = _uno(s, cuenta_directo, actores)  # recibido en la ventana: sería MOVIDO
    avisos: list[str] = []

    def falla(*_: Any, **__: Any) -> frozenset[uuid.UUID]:
        raise TransicionInvalida(None, T.ASIGNADO, ActorTipo.USUARIO)

    monkeypatch.setattr(reporte, "bultos_movidos", falla)
    monkeypatch.setattr(reporte.sentry_sdk, "capture_message", lambda m, **_: avisos.append(m))
    assert _grupos(_reporte(s, conteo, actores["coordinador"]))[e.bultos[0]] == "NO_ENCONTRADO"
    assert avisos and all("envío" in a for a in avisos)


# --- bultos_movidos (pura) ------------------------------------------------------------------------------

_BULTO = uuid.UUID(int=11)
_T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def _ev(tipo: TipoEvento, minutos: int, **kw: Any) -> EventoAplicable:
    return EventoAplicable(
        id=uuid.UUID(int=1000 + minutos),
        tipo=tipo,
        actor_tipo=ActorTipo.USUARIO,
        hora_servidor=_T0 + timedelta(minutes=minutos),
        actor_id=uuid.UUID(int=7),
        **kw,
    )


_EVENTOS = [
    _ev(T.ENVIO_CREADO, 0),
    _ev(T.RECEPCION_ESCANEO, 10, ubicacion_id=UBICACION),
    _ev(T.CLASIFICADO, 20, payload={"zona_id": str(uuid.UUID(int=301))}),
    _ev(T.ASIGNADO, 40),
]


def _movidos_entre(desde: int, hasta: int) -> frozenset[uuid.UUID]:
    return bultos_movidos(
        [(_BULTO, "B1")],
        _EVENTOS,
        candidatos=frozenset({_BULTO}),
        bodega=UBICACION,
        principal=UBICACION,
        desde=_T0 + timedelta(minutes=desde),
        hasta=_T0 + timedelta(minutes=hasta),
        monto_recaudo=None,
    )


def test_movido_puro_ventana() -> None:
    assert _movidos_entre(15, 30) == frozenset()  # solo CLASIFICADO: no cambia la pertenencia
    assert _movidos_entre(5, 30) == {_BULTO}  # la recepción en la ventana lo mete al grupo
    assert _movidos_entre(30, 50) == {_BULTO}  # el ASIGNADO lo saca
    assert _movidos_entre(41, 50) == frozenset()  # el ASIGNADO quedó antes de la ventana
    no_candidato = bultos_movidos(
        [(_BULTO, "B1")],
        _EVENTOS,
        candidatos=frozenset(),
        bodega=UBICACION,
        principal=UBICACION,
        desde=_T0,
        hasta=_T0 + timedelta(hours=1),
        monto_recaudo=None,
    )
    assert no_candidato == frozenset()


# --- contenido y huella ---------------------------------------------------------------------------------


def test_huella_no_depende_del_orden_y_contenido_cerrado(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = crear_envio_bultos(s, cuenta_directo, n=3, actores=actores)
    conteo = _abrir(s, bodega)
    for codigo in reversed(e.codigos[1:]):
        _leer(s, bodega, conteo, codigo)
    contenido = _reporte(s, conteo, actores["coordinador"])
    datos = contenido.model_dump(mode="json")
    al_reves = {**datos, "renglones": list(reversed(datos["renglones"]))}
    otro = ContenidoConteo.model_validate(al_reves).model_dump(mode="json")
    assert otro == datos and huella(otro) == huella(datos)
    with pytest.raises(ValidationError):
        ContenidoConteo.model_validate({**datos, "extra": 1})
    renglon = {**datos["renglones"][0], "telefono": "300"}
    with pytest.raises(ValidationError):
        ContenidoConteo.model_validate({**datos, "renglones": [renglon]})


def test_contenido_sin_datos_del_destinatario(
    sesion_lucg: Session, actores: Actores, cuenta_directo: uuid.UUID, bodega: Principal
) -> None:
    s = sesion_lucg
    e = _uno(s, cuenta_directo, actores)
    conteo = _abrir(s, bodega)
    _leer(s, bodega, conteo, e.codigos[0])
    contenido = _reporte(s, conteo, actores["coordinador"])
    claves = set(contenido.conteo.model_dump()) | {k for r in contenido.renglones for k in r.model_dump()}
    assert not claves & {"nombre_destinatario", "telefono", "direccion"}
    assert contenido.conteo.cerrado_por == actores["coordinador"]
    assert contenido.conteo.abierto_por_nombre and contenido.conteo.cerrado_por_nombre
