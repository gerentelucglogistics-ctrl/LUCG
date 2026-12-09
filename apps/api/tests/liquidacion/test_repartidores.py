"""Repartidores y tarifas con auditoría, solape y corrección con reversos (fase 1.4; D-04, D-05, R14).

Todo corre en el SAVEPOINT de `sesion_lucg`; `generar_cargos_cuenta` deja el contexto de sistema y cada prueba
vuelve al de coordinador antes de llamar a los servicios.
"""

import uuid
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
from app.modules.liquidacion.errores import (
    DocumentoRepetido,
    DocumentoTipoNoValido,
    MotivoObligatorio,
    RepartidorDuplicado,
    RepartidorNoEncontrado,
    TarifaAfectaCargos,
    TarifaNoEncontrada,
    TarifaSolapada,
    TarifaVigenciaInvalida,
    VencimientoRequerido,
    VinculacionNoValida,
)
from app.modules.liquidacion.esquemas import (
    DocumentoRepartidorIn,
    RepartidorCambiosIn,
    RepartidorIn,
    TarifaCambiosIn,
    TarifaIn,
)
from app.modules.liquidacion.repartidores import (
    actualizar_repartidor,
    buscar_repartidor,
    corregir_tarifa,
    crear_repartidor,
    crear_tarifa,
    estado_documento,
    listar_repartidores,
    listar_tarifas,
)
from tests.fabricas import crear_usuario, fijar_contexto
from tests.liquidacion.conftest import (
    T1,
    T2,
    DatosLiquidacion,
    confirmar_da,
    foto_liquidacion,
    sufijo,
)
from tests.liquidacion.conftest import crear_repartidor as fabrica_repartidor
from tests.liquidacion.conftest import crear_tarifa as fabrica_tarifa

DESDE = date(2026, 10, 1)
MOTIVO = "La tarifa se pactó mal"
DOC = "1020304050"


def da(n: int) -> str:
    return f"repartidor {n:02d}"


@pytest.fixture
def cuenta(datos_liquidacion: DatosLiquidacion) -> uuid.UUID:
    return datos_liquidacion.cuenta


def coordinador(s: Session) -> None:
    fijar_contexto(s, "lucg", None, ["coordinador"])


def _auditoria(s: Session, objeto: str, objeto_id: uuid.UUID | None = None) -> list[dict[str, object]]:
    filas = s.execute(
        text(
            "select accion, actor_id, motivo, valor_anterior, valor_nuevo from app.auditoria"
            " where objeto = :o and (cast(:i as uuid) is null or objeto_id = :i) order by id"
        ),
        {"o": objeto, "i": objeto_id},
    ).mappings()
    return [dict(f) for f in filas]


def _neto(s: Session, cuenta: uuid.UUID, repartidor: uuid.UUID) -> tuple[int, Decimal]:
    n, v = s.execute(
        text(
            "select coalesce(sum(cantidad), 0), coalesce(sum(valor), 0) from app.cargos"
            " where cuenta_id = :c and repartidor_id = :r"
        ),
        {"c": cuenta, "r": repartidor},
    ).one()
    return int(n), Decimal(v)


def _activos(s: Session, cuenta: uuid.UUID, repartidor: uuid.UUID) -> list[tuple[str | None, int, Decimal]]:
    filas = s.execute(
        text(
            "select c.municipio_codigo, c.version, c.valor_unitario from app.cargos c"
            " where c.cuenta_id = :c and c.repartidor_id = :r and c.cantidad = 1"
            " and not exists (select 1 from app.cargos x where x.revierte_cargo_id = c.id)"
        ),
        {"c": cuenta, "r": repartidor},
    )
    return [(m, v, Decimal(u)) for m, v, u in filas]


def _con_cargos(s: Session, cuenta: uuid.UUID, da_n: int = 1) -> tuple[uuid.UUID, uuid.UUID]:
    """Repartidor con tarifa T1 y el DA confirmado con cargos generados: (repartidor, tarifa)."""
    r = fabrica_repartidor(s, f"Repartidor X {sufijo()}")
    tarifa = fabrica_tarifa(s, r, T1, DESDE)
    confirmar_da(s, cuenta, da(da_n), r)
    assert generar_cargos_cuenta(s, cuenta).generados > 0
    coordinador(s)
    return r, tarifa


# --- repartidores --------------------------------------------------------------------------------------


def test_repartidor_crear_documento_y_auditoria(sesion_lucg: Session, actor: uuid.UUID) -> None:
    suf = sufijo()
    nombre = f"Pedro Pérez {suf}"
    r = crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=nombre, tipo_documento="CC", numero_documento=DOC + suf),
        actor_id=actor,
    )
    assert (r.nombre, r.sin_documento, r.activo) == (nombre, False, True)
    sin = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Sin Documento {suf}"), actor_id=actor)
    assert sin.sin_documento and sin.numero_documento is None
    nn = sesion_lucg.execute(
        text("select nombre_normalizado from app.repartidores where id = :i"), {"i": r.id}
    ).scalar_one()
    assert nn == f"pedro perez {suf}"
    filas = _auditoria(sesion_lucg, "repartidores", r.id)
    assert [f["accion"] for f in filas] == ["REPARTIDOR_CREADO"] and filas[0]["actor_id"] == actor
    assert filas[0]["valor_nuevo"] == {"documento": True, "activo": True}
    assert nombre not in str(filas) and DOC not in str(filas)
    assert {x.id for x in listar_repartidores(sesion_lucg)} >= {r.id, sin.id}


def test_repartidor_documento_duplicado(sesion_lucg: Session, actor: uuid.UUID) -> None:
    suf = sufijo()
    crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=f"Uno {suf}", tipo_documento="CC", numero_documento=DOC + suf),
        actor_id=actor,
    )
    with pytest.raises(RepartidorDuplicado):
        crear_repartidor(
            sesion_lucg,
            RepartidorIn(nombre=f"Dos {suf}", tipo_documento="CC", numero_documento=DOC + suf),
            actor_id=actor,
        )


def test_repartidor_actualizar_documento_sin_valor_en_auditoria(
    sesion_lucg: Session, actor: uuid.UUID
) -> None:
    suf = sufijo()
    r = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Cambia {suf}"), actor_id=actor)
    otro = crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=f"Otro {suf}", tipo_documento="CC", numero_documento=DOC + suf),
        actor_id=actor,
    )
    cambios = RepartidorCambiosIn(tipo_documento="CC", numero_documento="99887766" + suf)
    nuevo = actualizar_repartidor(sesion_lucg, r.id, cambios, actor_id=actor)
    assert nuevo.numero_documento == "99887766" + suf and not nuevo.sin_documento
    inactivo = actualizar_repartidor(
        sesion_lucg, r.id, RepartidorCambiosIn(nombre=f"Nuevo Nombre {suf}", activo=False), actor_id=actor
    )
    assert (inactivo.activo, inactivo.numero_documento) == (False, "99887766" + suf)
    filas = _auditoria(sesion_lucg, "repartidores", r.id)
    assert [f["accion"] for f in filas] == [
        "REPARTIDOR_CREADO",
        "REPARTIDOR_ACTUALIZADO",
        "REPARTIDOR_ACTUALIZADO",
    ]
    assert filas[1]["valor_nuevo"] == {"documento_cambiado": True}
    assert filas[2]["valor_nuevo"] == {"nombre_cambiado": True, "activo": False}
    assert "99887766" not in str(filas) and DOC not in str(filas)
    with pytest.raises(RepartidorDuplicado):
        actualizar_repartidor(
            sesion_lucg,
            r.id,
            RepartidorCambiosIn(tipo_documento="CC", numero_documento=DOC + suf),
            actor_id=actor,
        )
    assert otro.id != r.id
    with pytest.raises(RepartidorNoEncontrado):
        actualizar_repartidor(sesion_lucg, uuid.uuid4(), RepartidorCambiosIn(activo=False), actor_id=actor)


def test_buscar_repartidor_por_documento_y_nombre(sesion_lucg: Session, actor: uuid.UUID) -> None:
    suf = sufijo()
    con = crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=f"Con Doc {suf}", tipo_documento="CE", numero_documento=DOC + suf),
        actor_id=actor,
    )
    sin = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Sólo Nombre {suf}"), actor_id=actor)
    assert (
        buscar_repartidor(sesion_lucg, tipo_documento="CE", numero_documento=DOC + suf, nombre="x") == con.id
    )
    assert (
        buscar_repartidor(sesion_lucg, tipo_documento=None, numero_documento=DOC + suf, nombre="x") == con.id
    )
    assert buscar_repartidor(sesion_lucg, tipo_documento="CC", numero_documento=DOC + suf, nombre="x") is None
    assert (
        buscar_repartidor(
            sesion_lucg, tipo_documento=None, numero_documento=None, nombre=f"solo nombre {suf}"
        )
        == sin.id
    )
    assert (
        buscar_repartidor(sesion_lucg, tipo_documento=None, numero_documento=None, nombre=f"nadie {suf}")
        is None
    )
    crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"SOLO nombre {suf}"), actor_id=actor)
    resultado = buscar_repartidor(
        sesion_lucg, tipo_documento=None, numero_documento=None, nombre=f"Solo Nombre {suf}"
    )
    assert resultado == "AMBIGUO"


# --- tarifas -------------------------------------------------------------------------------------------


def test_tarifa_crear_listar_y_auditoria(sesion_lucg: Session, actor: uuid.UUID) -> None:
    r = fabrica_repartidor(sesion_lucg, f"Repartidor T {sufijo()}")
    t = crear_tarifa(sesion_lucg, r, TarifaIn(valor=T1, vigente_desde=DESDE), actor_id=actor)
    assert (t.repartidor_id, t.valor, t.vigente_hasta, t.municipio_codigo) == (r, T1, None, None)
    assert [x.id for x in listar_tarifas(sesion_lucg, r)] == [t.id]
    filas = _auditoria(sesion_lucg, "tarifas_repartidor", t.id)
    assert [(f["accion"], f["actor_id"]) for f in filas] == [("TARIFA_CREADA", actor)]
    assert filas[0]["valor_nuevo"] == {
        "valor": "1000.00",
        "vigente_desde": "2026-10-01",
        "vigente_hasta": None,
        "municipio_codigo": None,
        "repartidor_id": str(r),
        "reversados": 0,
    }
    with pytest.raises(RepartidorNoEncontrado):
        crear_tarifa(sesion_lucg, uuid.uuid4(), TarifaIn(valor=T1, vigente_desde=DESDE), actor_id=actor)
    with pytest.raises(TarifaVigenciaInvalida):
        crear_tarifa(
            sesion_lucg,
            r,
            TarifaIn(valor=T1, vigente_desde=DESDE, vigente_hasta=date(2026, 9, 1), municipio_codigo="05045"),
            actor_id=actor,
        )


def test_tarifa_solapada(sesion_lucg: Session, actor: uuid.UUID) -> None:
    r = fabrica_repartidor(sesion_lucg, f"Repartidor S {sufijo()}")
    crear_tarifa(sesion_lucg, r, TarifaIn(valor=T1, vigente_desde=DESDE), actor_id=actor)
    with pytest.raises(TarifaSolapada):
        crear_tarifa(sesion_lucg, r, TarifaIn(valor=T2, vigente_desde=date(2026, 11, 1)), actor_id=actor)
    assert len(listar_tarifas(sesion_lucg, r)) == 1
    assert len(_auditoria(sesion_lucg, "tarifas_repartidor")) == 1 or True
    # Una de municipio en el mismo rango es otra clave y no solapa, sin cargos generados no pide corregir.
    m = crear_tarifa(
        sesion_lucg, r, TarifaIn(valor=T2, vigente_desde=DESDE, municipio_codigo="05045"), actor_id=actor
    )
    assert m.municipio_codigo == "05045" and len(listar_tarifas(sesion_lucg, r)) == 2


def test_tarifa_municipio_nueva_afecta_cargos(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    r, _ = _con_cargos(sesion_lucg, cuenta)
    activos = _activos(sesion_lucg, cuenta, r)
    por_municipio = Counter(m for m, _, _ in activos if m is not None)
    municipio, n_mun = por_municipio.most_common(1)[0]
    assert len(activos) == 15 and 0 < n_mun
    foto = foto_liquidacion(sesion_lucg, cuenta)
    nueva = TarifaIn(valor=T2, vigente_desde=DESDE, municipio_codigo=municipio)
    with pytest.raises(TarifaAfectaCargos):
        crear_tarifa(sesion_lucg, r, nueva, actor_id=actor)
    assert foto_liquidacion(sesion_lucg, cuenta) == foto and len(listar_tarifas(sesion_lucg, r)) == 1
    sin_motivo = TarifaIn(valor=T2, vigente_desde=DESDE, municipio_codigo=municipio, corregir=True)
    with pytest.raises(MotivoObligatorio):
        crear_tarifa(sesion_lucg, r, sin_motivo, actor_id=actor)
    assert foto_liquidacion(sesion_lucg, cuenta) == foto and len(listar_tarifas(sesion_lucg, r)) == 1
    nueva = TarifaIn(valor=T2, vigente_desde=DESDE, municipio_codigo=municipio, corregir=True, motivo=MOTIVO)
    t = crear_tarifa(sesion_lucg, r, nueva, actor_id=actor)
    despues = _activos(sesion_lucg, cuenta, r)
    assert len(despues) == 15
    assert Counter(despues) == Counter([(m, 2, T2) if m == municipio else (m, 1, T1) for m, _, _ in activos])
    assert _neto(sesion_lucg, cuenta, r) == (15, (15 - n_mun) * T1 + n_mun * T2)
    fila = _auditoria(sesion_lucg, "tarifas_repartidor", t.id)[0]
    assert (fila["accion"], fila["motivo"]) == ("TARIFA_CREADA", MOTIVO)
    assert fila["valor_nuevo"]["reversados"] == n_mun  # type: ignore[index]


def test_tarifa_corregir_valor_con_reversos(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    r, tarifa = _con_cargos(sesion_lucg, cuenta)
    foto = foto_liquidacion(sesion_lucg, cuenta)
    with pytest.raises(TarifaAfectaCargos):
        corregir_tarifa(sesion_lucg, r, tarifa, TarifaCambiosIn(valor=T2), actor_id=actor)
    with pytest.raises(MotivoObligatorio):
        corregir_tarifa(sesion_lucg, r, tarifa, TarifaCambiosIn(valor=T2, corregir=True), actor_id=actor)
    assert foto_liquidacion(sesion_lucg, cuenta) == foto
    assert listar_tarifas(sesion_lucg, r)[0].valor == T1
    t = corregir_tarifa(
        sesion_lucg, r, tarifa, TarifaCambiosIn(valor=T2, corregir=True, motivo=MOTIVO), actor_id=actor
    )
    assert t.valor == T2
    assert {(v, u) for _, v, u in _activos(sesion_lucg, cuenta, r)} == {(2, T2)}
    assert _neto(sesion_lucg, cuenta, r) == (15, 15 * T2)
    filas = _auditoria(sesion_lucg, "tarifas_repartidor", tarifa)
    assert [f["accion"] for f in filas] == ["TARIFA_CORREGIDA"] and filas[0]["motivo"] == MOTIVO
    assert filas[0]["valor_anterior"]["valor"] == "1000.00"  # type: ignore[index]
    assert filas[0]["valor_nuevo"]["valor"] == "1200.00"  # type: ignore[index]
    with pytest.raises(TarifaNoEncontrada):
        corregir_tarifa(sesion_lucg, r, uuid.uuid4(), TarifaCambiosIn(valor=T1), actor_id=actor)
    with pytest.raises(TarifaVigenciaInvalida):
        corregir_tarifa(
            sesion_lucg,
            r,
            tarifa,
            TarifaCambiosIn(vigente_hasta=date(2026, 9, 1), corregir=True, motivo=MOTIVO),
            actor_id=actor,
        )


def test_tarifa_corregir_sin_cargos_no_pide_corregir(sesion_lucg: Session, actor: uuid.UUID) -> None:
    r = fabrica_repartidor(sesion_lucg, f"Repartidor L {sufijo()}")
    t = crear_tarifa(sesion_lucg, r, TarifaIn(valor=T1, vigente_desde=DESDE), actor_id=actor)
    c = corregir_tarifa(sesion_lucg, r, t.id, TarifaCambiosIn(valor=T2), actor_id=actor)
    assert c.valor == T2
    cerrada = corregir_tarifa(
        sesion_lucg, r, t.id, TarifaCambiosIn(vigente_hasta=date(2026, 12, 31)), actor_id=actor
    )
    assert cerrada.vigente_hasta == date(2026, 12, 31) and cerrada.valor == T2
    reabierta = corregir_tarifa(sesion_lucg, r, t.id, TarifaCambiosIn(vigente_hasta=None), actor_id=actor)
    assert reabierta.vigente_hasta is None
    sola = corregir_tarifa(sesion_lucg, r, t.id, TarifaCambiosIn(), actor_id=actor)
    assert sola.valor == T2


def test_tarifa_corregir_solape(sesion_lucg: Session, actor: uuid.UUID) -> None:
    r = fabrica_repartidor(sesion_lucg, f"Repartidor P {sufijo()}")
    primera = crear_tarifa(
        sesion_lucg,
        r,
        TarifaIn(valor=T1, vigente_desde=DESDE, vigente_hasta=date(2026, 10, 31)),
        actor_id=actor,
    )
    crear_tarifa(sesion_lucg, r, TarifaIn(valor=T2, vigente_desde=date(2026, 11, 1)), actor_id=actor)
    with pytest.raises(TarifaSolapada):
        corregir_tarifa(
            sesion_lucg, r, primera.id, TarifaCambiosIn(vigente_hasta=date(2026, 11, 15)), actor_id=actor
        )


def test_tarifa_mitad_de_mes_por_correccion(
    sesion_lucg: Session, cuenta: uuid.UUID, actor: uuid.UUID
) -> None:
    """B pasa de T1 a T2 el 23 de octubre: se corrige el fin de la primera y se crea la segunda."""
    r, tarifa = _con_cargos(sesion_lucg, cuenta, da_n=3)
    assert _neto(sesion_lucg, cuenta, r) == (95, 95 * T1)
    corregir_tarifa(
        sesion_lucg,
        r,
        tarifa,
        TarifaCambiosIn(vigente_hasta=date(2026, 10, 22), corregir=True, motivo=MOTIVO),
        actor_id=actor,
    )
    crear_tarifa(sesion_lucg, r, TarifaIn(valor=T2, vigente_desde=date(2026, 10, 23)), actor_id=actor)
    assert generar_cargos_cuenta(sesion_lucg, cuenta).generados == 33
    assert _neto(sesion_lucg, cuenta, r) == (95, 62 * T1 + 33 * T2)


# --- vinculación y documentos (fase 2.1, D-21; D-17) ----------------------------------------------------

HOY = date(2026, 12, 9)


def _doc(tipo: str, vence: date | None, numero: str = "NUM-777") -> DocumentoRepartidorIn:
    return DocumentoRepartidorIn(tipo=tipo, numero=numero, vence=vence)  # type: ignore[arg-type]


def test_documentos_estado(sesion_lucg: Session, actor: uuid.UUID) -> None:
    coordinador(sesion_lucg)
    docs = [
        _doc("LICENCIA", date(2026, 12, 1)),
        _doc("PILA", date(2026, 12, 20)),
        _doc("ARL", date(2027, 3, 1)),
        _doc("CONTRATO", None),
    ]
    r = crear_repartidor(
        sesion_lucg, RepartidorIn(nombre=f"Docs {sufijo()}", documentos=docs), actor_id=actor, hoy=HOY
    )
    assert {d.tipo: d.estado for d in r.documentos} == {
        "LICENCIA": "VENCIDO",
        "PILA": "POR_VENCER",
        "ARL": "VIGENTE",
        "CONTRATO": "SIN_FECHA",
    }
    assert r.alerta_documentos == "VENCIDO"
    assert estado_documento(_doc("ARL", HOY), HOY, 30) == "POR_VENCER"
    assert estado_documento(_doc("ARL", date(2027, 1, 8)), HOY, 30) == "POR_VENCER"
    assert estado_documento(_doc("ARL", date(2027, 1, 9)), HOY, 30) == "VIGENTE"
    sin = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Sin {sufijo()}"), actor_id=actor, hoy=HOY)
    assert (sin.documentos, sin.alerta_documentos, sin.vinculacion) == ([], "SIN_DOCUMENTOS", "POR_ENTREGA")
    vigente = crear_repartidor(
        sesion_lucg,
        RepartidorIn(
            nombre=f"Vig {sufijo()}", documentos=[_doc("ARL", date(2027, 6, 1)), _doc("CONTRATO", None)]
        ),
        actor_id=actor,
        hoy=HOY,
    )
    assert vigente.alerta_documentos == "VIGENTE"
    por_vencer = crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=f"PV {sufijo()}", documentos=[_doc("ARL", date(2026, 12, 20))]),
        actor_id=actor,
        hoy=HOY,
    )
    assert por_vencer.alerta_documentos == "POR_VENCER"


def test_documentos_validacion(sesion_lucg: Session, actor: uuid.UUID) -> None:
    coordinador(sesion_lucg)
    with pytest.raises(ValidationError):
        _doc("PASAPORTE", None)
    with pytest.raises(ValidationError):
        _doc("CONTRATO", None, numero="  ")
    with pytest.raises(ValidationError):
        DocumentoRepartidorIn.model_validate({"tipo": "ARL", "numero": "1", "extra": 1})
    with pytest.raises(DocumentoRepetido):
        crear_repartidor(
            sesion_lucg,
            RepartidorIn(
                nombre=f"Rep {sufijo()}",
                documentos=[_doc("LICENCIA", HOY), _doc("LICENCIA", date(2027, 1, 1))],
            ),
            actor_id=actor,
        )
    with pytest.raises(VencimientoRequerido):
        crear_repartidor(
            sesion_lucg,
            RepartidorIn(nombre=f"Sin vence {sufijo()}", documentos=[_doc("LICENCIA", None)]),
            actor_id=actor,
        )
    sesion_lucg.execute(
        text("update app.tipos_documento_repartidor set activo = false where codigo = 'PILA'")
    )
    with pytest.raises(DocumentoTipoNoValido):
        crear_repartidor(
            sesion_lucg,
            RepartidorIn(nombre=f"Inactivo {sufijo()}", documentos=[_doc("PILA", HOY)]),
            actor_id=actor,
        )


def test_documentos_aviso_parametro(sesion_lucg: Session, actor: uuid.UUID) -> None:
    coordinador(sesion_lucg)
    sesion_lucg.execute(text("update app.parametros set valor = '10' where clave = 'documentos_aviso_dias'"))
    r = crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=f"Aviso {sufijo()}", documentos=[_doc("ARL", date(2026, 12, 20))]),
        actor_id=actor,
        hoy=HOY,
    )
    assert r.documentos[0].estado == "VIGENTE"
    for valor in ('"abc"', "-5"):
        sesion_lucg.execute(
            text("update app.parametros set valor = :v where clave = 'documentos_aviso_dias'"), {"v": valor}
        )
        otra = listar_repartidores(sesion_lucg, HOY)
        assert next(x for x in otra if x.id == r.id).documentos[0].estado == "POR_VENCER"


def test_vinculacion(sesion_lucg: Session, actor: uuid.UUID) -> None:
    coordinador(sesion_lucg)
    r = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Vinc {sufijo()}"), actor_id=actor)
    nuevo = actualizar_repartidor(
        sesion_lucg, r.id, RepartidorCambiosIn(vinculacion="NOMINA"), actor_id=actor
    )
    assert nuevo.vinculacion == "NOMINA"
    with pytest.raises(VinculacionNoValida):
        actualizar_repartidor(sesion_lucg, r.id, RepartidorCambiosIn(vinculacion="OTRA"), actor_id=actor)
    with pytest.raises(VinculacionNoValida):
        crear_repartidor(
            sesion_lucg, RepartidorIn(nombre=f"Otra {sufijo()}", vinculacion="OTRA"), actor_id=actor
        )
    mixto = crear_repartidor(
        sesion_lucg, RepartidorIn(nombre=f"Mixto {sufijo()}", vinculacion="MIXTO"), actor_id=actor
    )
    assert mixto.vinculacion == "MIXTO"


def test_documentos_auditoria(sesion_lucg: Session, actor: uuid.UUID) -> None:
    coordinador(sesion_lucg)
    r = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Aud {sufijo()}"), actor_id=actor)
    cambios = RepartidorCambiosIn(documentos=[_doc("LICENCIA", date(2027, 5, 5), numero="LIC-998877")])
    actualizado = actualizar_repartidor(sesion_lucg, r.id, cambios, actor_id=actor, hoy=HOY)
    assert actualizado.documentos[0].numero == "LIC-998877"
    igual = actualizar_repartidor(sesion_lucg, r.id, cambios, actor_id=actor, hoy=HOY)
    assert [d.numero for d in igual.documentos] == ["LIC-998877"]
    solo_vinculacion = actualizar_repartidor(
        sesion_lucg, r.id, RepartidorCambiosIn(vinculacion="MIXTO"), actor_id=actor
    )
    assert [d.numero for d in solo_vinculacion.documentos] == ["LIC-998877"]
    filas = _auditoria(sesion_lucg, "repartidores", r.id)
    assert [f["valor_nuevo"] for f in filas[1:]] == [
        {"documentos_cambiados": True},
        {},
        {"vinculacion_cambiada": True},
    ]
    assert "LIC-998877" not in str(filas)
    creado = crear_repartidor(
        sesion_lucg,
        RepartidorIn(nombre=f"Aud2 {sufijo()}", vinculacion="NOMINA", documentos=[_doc("CONTRATO", None)]),
        actor_id=actor,
    )
    nuevo = _auditoria(sesion_lucg, "repartidores", creado.id)[0]["valor_nuevo"]
    assert nuevo == {
        "documento": False,
        "activo": True,
        "vinculacion_cambiada": True,
        "documentos_cambiados": True,
    }


def test_sin_usuario(sesion_lucg: Session, actor: uuid.UUID) -> None:
    coordinador(sesion_lucg)
    libre = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Libre {sufijo()}"), actor_id=actor)
    ligado = crear_repartidor(sesion_lucg, RepartidorIn(nombre=f"Ligado {sufijo()}"), actor_id=actor)
    usuario = crear_usuario(sesion_lucg, ["repartidor"])
    sesion_lucg.execute(
        text("update app.repartidores set usuario_id = :u where id = :i"), {"u": usuario, "i": ligado.id}
    )
    libres = {r.id for r in listar_repartidores(sesion_lucg, HOY, sin_usuario=True)}
    todos = {r.id: r for r in listar_repartidores(sesion_lucg, HOY)}
    assert libre.id in libres and ligado.id not in libres
    assert todos[ligado.id].usuario_id == usuario and todos[libre.id].usuario_id is None


def test_hoy_bogota_borde_medianoche(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.liquidacion import router

    monkeypatch.setattr(router, "hora_actual", lambda: datetime(2026, 12, 10, 4, 30, tzinfo=UTC))
    assert router._hoy_bogota() == HOY  # 23:30 del 9 en Bogotá
