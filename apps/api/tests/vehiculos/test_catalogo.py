"""Servicio del catálogo de vehículos (fase 3.1, R34, D-14, D-15; T-3.1-28, T-3.1-29)."""

import uuid
from datetime import date, timedelta
from typing import Any

import pytest
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import ErrorDominio
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.vehiculos import servicio
from app.modules.vehiculos.esquemas import ConductorIn, VehiculoCambiosIn, VehiculoIn
from tests.fabricas_rutas import ActoresRutas, crear_repartidor_con_usuario, placa_sintetica, vehiculo_apto


def _datos(**cambios: Any) -> VehiculoIn:
    base: dict[str, Any] = {
        "placa": placa_sintetica(),
        "tipo": "MOTO",
        "capacidad": 25,
        "categoria_licencia_requerida": "A1",
        "soat_vence": (hoy_bogota() + timedelta(days=200)).isoformat(),
        "rtm_vence": (hoy_bogota() + timedelta(days=200)).isoformat(),
    }
    return VehiculoIn.model_validate({**base, **cambios})


def _codigo(e: pytest.ExceptionInfo[ErrorDominio]) -> tuple[str, int]:
    return e.value.codigo, e.value.status


def _auditoria(s: Session, vehiculo_id: uuid.UUID) -> list[dict[str, Any]]:
    filas = s.execute(
        text(
            "select accion, valor_anterior, valor_nuevo from app.auditoria"
            " where objeto = 'vehiculos' and objeto_id = :v order by id"
        ),
        {"v": vehiculo_id},
    ).mappings()
    return [dict(f) for f in filas]


def _crear(s: Session, actores: ActoresRutas, datos: VehiculoIn) -> Any:
    return servicio.crear(s, datos, actor_id=actores.coordinador)


# --- placa ---------------------------------------------------------------------------------------------


def test_placa_se_normaliza_y_es_unica(sesion_lucg: Session, actores: ActoresRutas) -> None:
    letras = placa_sintetica()[:3]
    v = _crear(sesion_lucg, actores, _datos(placa=f" {letras.lower()}-123 "))
    assert v.placa == f"{letras}123"
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, actores, _datos(placa=f"{letras} 123"))
    assert _codigo(e) == ("PLACA_DUPLICADA", 409)


@pytest.mark.parametrize("placa", ["AB12", "ABCD12", "123ABC", "AB-1234"])
def test_placa_con_otra_forma_se_rechaza(placa: str) -> None:
    with pytest.raises(ValidationError):
        _datos(placa=placa)


def test_placa_de_moto_aaa00a(sesion_lucg: Session, actores: ActoresRutas) -> None:
    placa = placa_sintetica()[:5] + "Z"
    assert _crear(sesion_lucg, actores, _datos(placa=placa)).placa == placa


# --- catálogos y capacidad -----------------------------------------------------------------------------


@pytest.mark.parametrize("campo", ["tipo", "categoria_licencia_requerida"])
def test_catalogo_inexistente(sesion_lucg: Session, actores: ActoresRutas, campo: str) -> None:
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, actores, _datos(**{campo: "NOEXISTE"[:4]}))
    assert _codigo(e) == ("CATALOGO_INVALIDO", 422)


def _desactivar_furgon(s: Session) -> None:
    s.execute(text("reset role"))
    s.execute(text("update app.tipos_vehiculo set activo = false where codigo = 'FURGON'"))
    s.execute(text("set local role lucg_api"))


def test_tipo_inactivo(sesion_lucg: Session, actores: ActoresRutas) -> None:
    _desactivar_furgon(sesion_lucg)
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, actores, _datos(tipo="FURGON"))
    assert _codigo(e) == ("CATALOGO_INVALIDO", 422)


def test_capacidad_cero_se_rechaza() -> None:
    with pytest.raises(ValidationError):
        _datos(capacidad=0)


def test_conductor_repetido_se_rechaza() -> None:
    r = str(uuid.uuid4())
    with pytest.raises(ValidationError):
        _datos(conductores=[{"repartidor_id": r}, {"repartidor_id": r, "por_defecto": True}])


# --- propietario ---------------------------------------------------------------------------------------


def test_propietario_repartidor_sin_ficha(sesion_lucg: Session, actores: ActoresRutas) -> None:
    with pytest.raises(ErrorDominio) as e:
        _crear(
            sesion_lucg,
            actores,
            _datos(propietario_tipo="REPARTIDOR", propietario_repartidor_id=str(uuid.uuid4())),
        )
    assert _codigo(e) == ("PROPIETARIO_INVALIDO", 422)


def test_propietario_repartidor_queda_autorizado(sesion_lucg: Session, actores: ActoresRutas) -> None:
    dueno = actores.repartidor_a.repartidor_id
    v = _crear(
        sesion_lucg,
        actores,
        _datos(propietario_tipo="REPARTIDOR", propietario_repartidor_id=str(dueno), propietario_nombre="X"),
    )
    assert v.propietario_repartidor_id == dueno
    assert v.propietario_nombre is not None and v.propietario_nombre != "X"  # el nombre de la ficha
    assert [(c.repartidor_id, c.por_defecto) for c in v.conductores] == [(dueno, False)]


def test_propietario_proveedor_sin_nombre(sesion_lucg: Session, actores: ActoresRutas) -> None:
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, actores, _datos(propietario_tipo="PROVEEDOR"))
    assert _codigo(e) == ("PROPIETARIO_INVALIDO", 422)
    v = _crear(
        sesion_lucg, actores, _datos(propietario_tipo="PROVEEDOR", propietario_nombre="Proveedor de prueba")
    )
    assert (v.propietario_tipo, v.propietario_nombre) == ("PROVEEDOR", "Proveedor de prueba")


def test_conductor_sin_ficha(sesion_lucg: Session, actores: ActoresRutas) -> None:
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, actores, _datos(conductores=[{"repartidor_id": str(uuid.uuid4())}]))
    assert _codigo(e) == ("CONDUCTOR_INVALIDO", 422)


# --- conductores y por defecto -------------------------------------------------------------------------


def test_crear_con_por_defecto_quita_la_marca_anterior(sesion_lucg: Session, actores: ActoresRutas) -> None:
    a = actores.repartidor_a.repartidor_id
    v = _crear(sesion_lucg, actores, _datos(conductores=[{"repartidor_id": str(a), "por_defecto": True}]))
    assert [(c.repartidor_id, c.por_defecto) for c in v.conductores] == [(a, True)]
    anterior = servicio.detalle(sesion_lucg, actores.vehiculo_a)
    assert [(c.repartidor_id, c.por_defecto) for c in anterior.conductores] == [(a, False)]
    (quitada,) = _auditoria(sesion_lucg, actores.vehiculo_a)
    assert quitada["accion"] == "VEHICULO_ACTUALIZADO"
    assert quitada["valor_anterior"] == {"por_defecto_de": str(a)}
    assert quitada["valor_nuevo"] == {"por_defecto_movido_a": str(v.id)}


def test_editar_conductores_reemplaza_la_lista(sesion_lucg: Session, actores: ActoresRutas) -> None:
    a, b = actores.repartidor_a.repartidor_id, actores.repartidor_b.repartidor_id
    otro = crear_repartidor_con_usuario(sesion_lucg).repartidor_id
    v = _crear(sesion_lucg, actores, _datos(conductores=[{"repartidor_id": str(otro)}]))
    cambios = VehiculoCambiosIn(
        conductores=[ConductorIn(repartidor_id=a, por_defecto=True), ConductorIn(repartidor_id=b)]
    )
    editado = servicio.editar(sesion_lucg, v.id, cambios, actor_id=actores.coordinador)
    assert {(c.repartidor_id, c.por_defecto) for c in editado.conductores} == {(a, True), (b, False)}
    assert editado.conductores[0].repartidor_id == a  # el por defecto primero
    # A tenía por defecto vehiculo_a: la marca se quitó y quedó auditada; B conserva la suya en vehiculo_b.
    assert not servicio.detalle(sesion_lucg, actores.vehiculo_a).conductores[0].por_defecto
    assert servicio.detalle(sesion_lucg, actores.vehiculo_b).conductores[0].por_defecto
    assert [f["accion"] for f in _auditoria(sesion_lucg, actores.vehiculo_a)] == ["VEHICULO_ACTUALIZADO"]
    ultima = _auditoria(sesion_lucg, v.id)[-1]
    assert (ultima["accion"], ultima["valor_nuevo"]) == (
        "VEHICULO_ACTUALIZADO",
        {"conductores_cambiados": True},
    )


def test_carrera_por_defecto_responde_409(sesion_lucg: Session, actores: ActoresRutas) -> None:
    """La marca anterior la quita el servicio; si otra transacción la deja puesta entre la consulta y el
    insert, el índice `vehiculo_por_defecto` responde POR_DEFECTO_DUPLICADO. Se simula con un disparador que
    vuelve a marcar el vehículo anterior justo antes de insertar."""
    a = actores.repartidor_a.repartidor_id
    sesion_lucg.execute(text("reset role"))
    sesion_lucg.execute(
        text(
            "create function pg_temp.remarcar() returns trigger language plpgsql as $$ begin"
            " update app.vehiculo_conductores set por_defecto = true"
            " where repartidor_id = new.repartidor_id and vehiculo_id <> new.vehiculo_id; return new; end $$"
        )
    )
    sesion_lucg.execute(
        text(
            "create trigger remarcar before insert on app.vehiculo_conductores"
            " for each row when (new.por_defecto) execute function pg_temp.remarcar()"
        )
    )
    sesion_lucg.execute(text("set local role lucg_api"))
    with pytest.raises(ErrorDominio) as e:
        _crear(sesion_lucg, actores, _datos(conductores=[{"repartidor_id": str(a), "por_defecto": True}]))
    assert _codigo(e) == ("POR_DEFECTO_DUPLICADO", 409)


# --- editar y desactivar -------------------------------------------------------------------------------


def test_editar_parcial_y_auditoria(sesion_lucg: Session, actores: ActoresRutas) -> None:
    v = _crear(sesion_lucg, actores, _datos())
    editado = servicio.editar(
        sesion_lucg,
        v.id,
        VehiculoCambiosIn(capacidad=40, soat_vence=None, tipo="CARRO", categoria_licencia_requerida="B1"),
        actor_id=actores.coordinador,
    )
    assert (editado.capacidad, editado.tipo, editado.placa) == (40, "CARRO", v.placa)
    assert (editado.soat_vence, editado.soat_estado) == (None, "SIN_FECHA")
    assert editado.rtm_vence == v.rtm_vence
    creado, actualizado = _auditoria(sesion_lucg, v.id)
    assert creado["accion"] == "VEHICULO_CREADO"
    assert "placa" not in creado["valor_nuevo"]  # sin la placa en claro (T-3.1-30)
    assert actualizado["accion"] == "VEHICULO_ACTUALIZADO"
    assert actualizado["valor_nuevo"] == {
        "capacidad": 40,
        "soat_vence": None,
        "tipo": "CARRO",
        "categoria_licencia_requerida": "B1",
    }


def test_editar_placa_duplicada_y_no_encontrado(sesion_lucg: Session, actores: ActoresRutas) -> None:
    v1 = _crear(sesion_lucg, actores, _datos())
    v2 = _crear(sesion_lucg, actores, _datos())
    with pytest.raises(ErrorDominio) as e:
        servicio.editar(sesion_lucg, v2.id, VehiculoCambiosIn(placa=v1.placa), actor_id=actores.coordinador)
    assert _codigo(e) == ("PLACA_DUPLICADA", 409)
    with pytest.raises(ErrorDominio) as e:
        servicio.editar(sesion_lucg, uuid.uuid4(), VehiculoCambiosIn(), actor_id=actores.coordinador)
    assert _codigo(e) == ("VEHICULO_NO_ENCONTRADO", 404)
    with pytest.raises(ErrorDominio) as e:
        servicio.detalle(sesion_lucg, uuid.uuid4())
    assert _codigo(e) == ("VEHICULO_NO_ENCONTRADO", 404)


def test_editar_a_propietario_repartidor_lo_autoriza(sesion_lucg: Session, actores: ActoresRutas) -> None:
    v = _crear(sesion_lucg, actores, _datos(propietario_tipo="PROVEEDOR", propietario_nombre="Proveedor"))
    b = actores.repartidor_b.repartidor_id
    editado = servicio.editar(
        sesion_lucg,
        v.id,
        VehiculoCambiosIn(propietario_tipo="REPARTIDOR", propietario_repartidor_id=b),
        actor_id=actores.coordinador,
    )
    assert (editado.propietario_tipo, editado.propietario_repartidor_id) == ("REPARTIDOR", b)
    assert [c.repartidor_id for c in editado.conductores] == [b]
    ultima = _auditoria(sesion_lucg, v.id)[-1]["valor_nuevo"]
    assert ultima["propietario_tipo"] == "REPARTIDOR"
    assert ultima["propietario_repartidor_id_cambiado"] is True
    assert ultima["conductores_cambiados"] is True
    # y de vuelta a LUCG: el propietario se limpia y el conductor sigue autorizado.
    lucg = servicio.editar(
        sesion_lucg, v.id, VehiculoCambiosIn(propietario_tipo="LUCG"), actor_id=actores.coordinador
    )
    assert (lucg.propietario_repartidor_id, lucg.propietario_nombre) == (None, None)
    assert [c.repartidor_id for c in lucg.conductores] == [b]


def test_desactivar_no_quita_conductores(sesion_lucg: Session, actores: ActoresRutas) -> None:
    v = servicio.editar(
        sesion_lucg, actores.vehiculo_a, VehiculoCambiosIn(activo=False), actor_id=actores.coordinador
    )
    assert not v.activo
    assert [(c.repartidor_id, c.por_defecto) for c in v.conductores] == [
        (actores.repartidor_a.repartidor_id, True)
    ]
    (fila,) = _auditoria(sesion_lucg, actores.vehiculo_a)
    assert (fila["accion"], fila["valor_nuevo"]) == ("VEHICULO_DESACTIVADO", {"activo": False})
    activos = {x.id for x in servicio.listar(sesion_lucg, estado="activo")}
    inactivos = {x.id for x in servicio.listar(sesion_lucg, estado="inactivo")}
    assert actores.vehiculo_a not in activos and actores.vehiculo_a in inactivos
    assert actores.vehiculo_b in activos


# --- estado de documentos (D-15) -----------------------------------------------------------------------


def test_estado_de_documentos_y_filtro(sesion_lucg: Session, actores: ActoresRutas) -> None:
    hoy = date(2027, 3, 1)
    por_vencer = vehiculo_apto(
        sesion_lucg, soat_vence=hoy + timedelta(days=5), rtm_vence=hoy + timedelta(days=90)
    )
    vencido = vehiculo_apto(
        sesion_lucg, soat_vence=hoy + timedelta(days=90), rtm_vence=hoy - timedelta(days=1)
    )
    sin_fecha = vehiculo_apto(sesion_lucg, soat_vence=None, rtm_vence=hoy + timedelta(days=90))
    vence_hoy = vehiculo_apto(sesion_lucg, soat_vence=hoy, rtm_vence=hoy + timedelta(days=90))
    vigente = vehiculo_apto(
        sesion_lucg, soat_vence=hoy + timedelta(days=11), rtm_vence=hoy + timedelta(days=90)
    )
    sesion_lucg.execute(text("reset role"))
    sesion_lucg.execute(text("update app.parametros set valor = '10' where clave = 'documentos_aviso_dias'"))
    sesion_lucg.execute(text("set local role lucg_api"))

    todos = {v.id: v for v in servicio.listar(sesion_lucg, hoy=hoy)}
    assert (todos[por_vencer].soat_estado, todos[por_vencer].rtm_estado) == ("POR_VENCER", "VIGENTE")
    assert (todos[vencido].soat_estado, todos[vencido].rtm_estado) == ("VIGENTE", "VENCIDO")
    assert todos[sin_fecha].soat_estado == "SIN_FECHA"
    assert todos[vence_hoy].soat_estado == "POR_VENCER"  # vence hoy: todavía sirve, pero avisa
    assert (todos[vigente].soat_estado, todos[vigente].rtm_estado) == ("VIGENTE", "VIGENTE")

    filtrados = {v.id for v in servicio.listar(sesion_lucg, documentos="por_vencer", hoy=hoy)}
    assert {por_vencer, vencido, sin_fecha, vence_hoy} <= filtrados
    assert vigente not in filtrados
    assert servicio.detalle(sesion_lucg, vencido, hoy=hoy).rtm_estado == "VENCIDO"


def test_catalogos_activos(sesion_lucg: Session, actores: ActoresRutas) -> None:
    _desactivar_furgon(sesion_lucg)
    c = servicio.catalogos(sesion_lucg)
    assert {"MOTO", "CARRO", "CAMIONETA"} <= {t.codigo for t in c.tipos}
    assert "FURGON" not in {t.codigo for t in c.tipos}
    assert {"A1", "A2", "B1", "C3"} <= {x.codigo for x in c.categorias}
