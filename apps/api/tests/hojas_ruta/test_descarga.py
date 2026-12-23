"""Ruta descargada al teléfono (fase 3.2, plan 05; D-06, D-07, D-12, D-16; ADR-030 §5; fase 3.3: D-09,
D-12, D-16 reglas de entrega y estado del recaudo por parada).

Servicio directo `instantanea` con el repartidor A real: datos mínimos del destinatario (nunca valor
declarado, remitente ni documento; T-3.2-18), un envío IMILE sin destinatario con esos campos en null, versión
por huella del contenido y mapa de lecturas solo con bultos de esta hoja o terminales (T-3.2-20). La
paridad completa con `identificar_bulto` está en `test_lecturas_paridad.py`.
"""

import uuid
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios import intentos
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_etiqueta, normalizar_lectura
from app.modules.hojas_ruta import descarga
from app.modules.hojas_ruta.contacto import URL_MAPA
from app.modules.hojas_ruta.descarga import instantanea
from app.modules.hojas_ruta.esquemas import RecepcionIn
from app.modules.hojas_ruta.repartidor import recibir
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.envios.conftest import (
    Actores,
    crear_actores,
    de_usuario,
    envio_dos_bultos,
    hoja_de,
    llevar_a_ruta,
    nuevo_evento,
    payload_rutas,
    registrar_novedad,
    registrar_salida_prueba,
)
from tests.fabricas import crear_contrato, crear_cuenta
from tests.fabricas_rutas import ActoresRutas, crear_hoja
from tests.hojas_ruta.ayudas_ruta import (
    asignar,
    bultos_de,
    contexto_coordinador,
    desasignar,
    disponible,
    guia,
    imile_clasificado,
    repartidor,
)
from tests.recepcion.conftest import crear_cuenta_relacion

AHORA = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
#: Datos del envío que la ruta descargada nunca lleva (D-06).
_PROHIBIDOS = ("valor_declarado", "remitente", "documento", "500000", "Remitente Prueba", "CC-PRUEBA")
_DESTINATARIO = {
    "nombre": "Destinataria Prueba",
    "telefono": "3001234567",
    "indicaciones": "Frente a la tienda azul",
    "documento": "CC-PRUEBA-123",
}
_DATOS = {
    "destinatario": _DESTINATARIO,
    "direccion": "Cra 100 # 20-30",
    "monto_recaudo": Decimal("85000"),
    "valor_declarado": Decimal("500000"),
    "remitente": {"nombre": "Remitente Prueba"},
}


@pytest.fixture
def operacion(sesion_lucg: Session) -> Actores:
    return crear_actores(sesion_lucg)


@pytest.fixture
def cuenta_directo(sesion_lucg: Session) -> uuid.UUID:
    return crear_cuenta_relacion(sesion_lucg, "DIRECTO")


@pytest.fixture
def rep_a(actores: ActoresRutas) -> Principal:
    return repartidor(actores.repartidor_a.usuario_id)


@pytest.fixture
def hoja_a(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_a.repartidor_id, vehiculo_id=actores.vehiculo_a
    )


@pytest.fixture
def hoja_b(sesion_lucg: Session, actores: ActoresRutas) -> uuid.UUID:
    return crear_hoja(
        sesion_lucg, repartidor_id=actores.repartidor_b.repartidor_id, vehiculo_id=actores.vehiculo_b
    )


def test_sin_hoja_hoy_ruta_vacia(sesion_lucg: Session, rep_a: Principal) -> None:
    r = instantanea(sesion_lucg, rep_a)
    assert r.fecha == hoy_bogota() and r.hoja is None
    assert r.paradas == [] and r.lecturas == []
    assert r.version.startswith("sha256:") and len(r.version) == len("sha256:") + 64


def test_hoja_cerrada_se_descarga_con_su_estado(
    sesion_lucg: Session, actores: ActoresRutas, rep_a: Principal
) -> None:
    """D-12 de 3.4: con la hoja de hoy CERRADA la ruta la trae con su estado (la app deja de pedir la
    ubicación y de ofrecer entregar o reportar novedad)."""
    hoja = crear_hoja(
        sesion_lucg,
        repartidor_id=actores.repartidor_a.repartidor_id,
        vehiculo_id=actores.vehiculo_a,
        estado="CERRADA",
    )
    r = instantanea(sesion_lucg, rep_a)
    assert r.hoja is not None and (r.hoja.id, r.hoja.estado) == (hoja, "CERRADA")
    assert r.paradas == []


def test_paradas_con_datos_minimos_e_imile_sin_destinatario(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    cuenta_imile: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
) -> None:
    s = sesion_lucg
    directo = disponible(s, cuenta_directo, operacion, n=2, datos=_DATOS)
    asignar(s, operacion, directo.envio_id, directo.bultos, hoja_a)
    codigo_imile = f"IMI{uuid.uuid4().hex[:8].upper()}"
    imile = imile_clasificado(s, cuenta_imile, operacion, [codigo_imile])
    asignar(s, operacion, imile, bultos_de(s, imile), hoja_a)

    r = instantanea(s, rep_a)
    assert r.hoja is not None and r.hoja.id == hoja_a and r.hoja.estado == "ABIERTA" and r.hoja.vehiculo_placa
    paradas = {p.envio_id: p for p in r.paradas}
    assert set(paradas) == {directo.envio_id, imile}

    d = paradas[directo.envio_id]
    assert d.guia_lucg == guia(s, directo.envio_id) and d.cuenta.startswith("Cuenta directo")
    assert d.destinatario == "Destinataria Prueba" and d.indicaciones == "Frente a la tienda azul"
    assert (d.telefono, d.whatsapp) == ("+573001234567", "573001234567")
    assert d.direccion == "Cra 100 # 20-30" and d.municipio == "APARTADÓ" and d.zona
    assert d.recaudo == Decimal("85000")
    assert d.mapa == f"{URL_MAPA}Cra%20100%20%23%2020-30%2C%20APARTAD%C3%93%2C%20Antioquia"
    assert [b.bulto_id for b in d.bultos] == directo.bultos
    assert [b.posicion for b in d.bultos] == ["1 de 2", "2 de 2"]
    assert [b.codigo_mostrado for b in d.bultos] == directo.codigos
    assert all(b.estado == "ASIGNADO" for b in d.bultos)

    i = paradas[imile]
    assert i.cuenta and i.zona and [b.codigo_mostrado for b in i.bultos] == [codigo_imile]
    assert (i.destinatario, i.telefono, i.whatsapp, i.direccion, i.indicaciones, i.mapa, i.recaudo) == (
        None,
    ) * 7

    # Las causas son el catálogo, no datos del envío: su categoría «Debido al remitente» no es un dato de más.
    salida = r.model_dump_json(exclude={"causas"})
    assert not any(p in salida for p in _PROHIBIDOS)


def test_recaudo_cero_es_null(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    e = disponible(s, cuenta_directo, operacion, datos={"monto_recaudo": Decimal(0)})
    asignar(s, operacion, e.envio_id, e.bultos, hoja_a)
    (parada,) = instantanea(s, rep_a).paradas
    assert parada.recaudo is None and parada.destinatario is None and parada.mapa is None


def test_version_igual_en_dos_llamadas(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    e = disponible(s, cuenta_directo, operacion, n=2, datos=_DATOS)
    asignar(s, operacion, e.envio_id, e.bultos, hoja_a)
    primera, segunda = instantanea(s, rep_a), instantanea(s, rep_a)
    assert primera.version == segunda.version
    assert primera.model_dump(exclude={"generada_en"}) == segunda.model_dump(exclude={"generada_en"})


def test_version_cambia_al_quitar_agregar_o_cambiar_un_bulto(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    e = disponible(s, cuenta_directo, operacion, n=2)
    asignar(s, operacion, e.envio_id, e.bultos, hoja_a)
    versiones = [instantanea(s, rep_a).version]

    desasignar(s, operacion, e.envio_id, e.bultos[1], hoja_a)  # quitar
    versiones.append(instantanea(s, rep_a).version)
    asignar(s, operacion, e.envio_id, [e.bultos[1]], hoja_a)  # agregar de nuevo: mismo contenido
    assert instantanea(s, rep_a).version == versiones[0]

    otro = disponible(s, cuenta_directo, operacion)  # agregar otro
    asignar(s, operacion, otro.envio_id, otro.bultos, hoja_a)
    versiones.append(instantanea(s, rep_a).version)

    recibir(s, rep_a, RecepcionIn(codigo=e.codigos[0], hora_dispositivo=AHORA), str(uuid.uuid4()))  # cambiar
    versiones.append(instantanea(s, rep_a).version)
    assert len(set(versiones)) == len(versiones)


def test_lecturas_solo_de_esta_hoja_y_normalizadas(
    sesion_lucg: Session,
    operacion: Actores,
    cuenta_directo: uuid.UUID,
    rep_a: Principal,
    hoja_a: uuid.UUID,
    hoja_b: uuid.UUID,
) -> None:
    s = sesion_lucg
    mio = disponible(s, cuenta_directo, operacion, n=3, codigo_propio=False)
    asignar(s, operacion, mio.envio_id, mio.bultos, hoja_a)
    ajeno = disponible(s, cuenta_directo, operacion)
    asignar(s, operacion, ajeno.envio_id, ajeno.bultos, hoja_b)
    recibir(s, rep_a, RecepcionIn(codigo=mio.codigos[0], hora_dispositivo=AHORA), str(uuid.uuid4()))

    r = instantanea(s, rep_a)
    lecturas = {lec.codigo: lec for lec in r.lecturas}
    assert all(normalizar_lectura(c) == c for c in lecturas)
    assert [lec.codigo for lec in r.lecturas] == sorted(lecturas)
    # El ya recibido también se resuelve (la app responde «Ya lo tienes»).
    assert (
        lecturas[mio.codigos[0]].resultado == "BULTO" and lecturas[mio.codigos[0]].bulto_id == mio.bultos[0]
    )
    g = guia(s, mio.envio_id)
    for i, bulto in enumerate(mio.bultos, start=1):
        assert lecturas[codigo_etiqueta(g, i)].bulto_id == bulto
    assert lecturas[g].resultado == "LEER_CODIGO_BULTO" and lecturas[g].bulto_id is None
    assert not set(ajeno.codigos) & set(lecturas) and guia(s, ajeno.envio_id) not in lecturas
    assert {lec.bulto_id for lec in r.lecturas if lec.bulto_id} <= set(mio.bultos)


# --- reglas de entrega y estado del recaudo (fase 3.3; D-09, D-12, D-16; T-3.3-43, T-3.3-44) ---------------


def _cuenta(s: Session, **reglas: Any) -> uuid.UUID:
    """Cuenta DIRECTO con contrato vigente de esas reglas (las demás, por defecto)."""
    contexto_coordinador(s)
    cuenta = crear_cuenta(s, f"Cuenta reglas {uuid.uuid4().hex[:8]}", tipo="DIRECTO")
    crear_contrato(s, cuenta, reglas)
    return cuenta


def _parada_de(
    s: Session, cuenta: uuid.UUID, operacion: Actores, rep: Principal, hoja: uuid.UUID, **datos: Any
) -> Any:
    e = disponible(s, cuenta, operacion, datos=datos or None)
    asignar(s, operacion, e.envio_id, e.bultos, hoja)
    return next(p for p in instantanea(s, rep).paradas if p.envio_id == e.envio_id)


def test_reglas_receptores_con_firma_delegada(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    permitidos = ["DESTINATARIO", "FAMILIAR", "PORTERIA"]
    cuenta = _cuenta(s, receptores_permitidos=permitidos, firma_delegada_permitida=True)
    reglas = _parada_de(s, cuenta, operacion, rep_a, hoja_a).reglas_entrega
    assert [(r.codigo, r.nombre) for r in reglas.receptores] == [
        ("DESTINATARIO", "Destinatario"),
        ("FAMILIAR", "Familiar"),
        ("PORTERIA", "Portería"),
    ]


def test_reglas_receptores_sin_firma_delegada_solo_destinatario(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s, receptores_permitidos=["DESTINATARIO", "FAMILIAR", "PORTERIA"])
    reglas = _parada_de(s, cuenta, operacion, rep_a, hoja_a).reglas_entrega
    assert [r.codigo for r in reglas.receptores] == ["DESTINATARIO"]


def test_reglas_receptor_inactivo_en_el_catalogo_no_aparece(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    codigo = f"XI{uuid.uuid4().hex[:6].upper()}"
    cuenta = _cuenta(s, receptores_permitidos=["DESTINATARIO", codigo], firma_delegada_permitida=True)
    s.execute(
        text("insert into app.tipos_receptor (codigo, nombre, activo) values (:c, 'Inactivo', false)"),
        {"c": codigo},
    )
    reglas = _parada_de(s, cuenta, operacion, rep_a, hoja_a).reglas_entrega
    assert [r.codigo for r in reglas.receptores] == ["DESTINATARIO"]


@pytest.mark.parametrize(("evidencias", "firma"), [(["foto"], False), (["foto", "firma"], True), ([], False)])
def test_reglas_evidencias_y_firma_requerida(
    sesion_lucg: Session,
    operacion: Actores,
    rep_a: Principal,
    hoja_a: uuid.UUID,
    evidencias: list[str],
    firma: bool,
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s, evidencias_requeridas=evidencias)
    reglas = _parada_de(s, cuenta, operacion, rep_a, hoja_a).reglas_entrega
    assert (reglas.evidencias_requeridas, reglas.firma_requerida) == (evidencias, firma)


def test_reglas_por_defecto_sin_claves_en_el_contrato(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    reglas = _parada_de(s, _cuenta(s), operacion, rep_a, hoja_a).reglas_entrega
    assert reglas.model_dump() == {
        "evidencias_requeridas": ["foto"],
        "receptores": [{"codigo": "DESTINATARIO", "nombre": "Destinatario"}],
        "firma_requerida": False,
        "recaudo_permitido": False,
    }


def test_recaudo_permitido_pendiente_y_luego_cobrado(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s, recaudo_permitido=True)
    parada = _parada_de(s, cuenta, operacion, rep_a, hoja_a, monto_recaudo=Decimal("30000"))
    assert (parada.recaudo, parada.estado_recaudo) == (Decimal("30000"), "PENDIENTE")
    assert parada.reglas_entrega.recaudo_permitido is True

    contexto_coordinador(s)
    cobro = {"monto": "30000"}
    registrar_evento(
        s, de_usuario(operacion, TipoEvento.RECAUDO_COBRADO, envio_id=parada.envio_id, payload=cobro)
    )
    (despues,) = [p for p in instantanea(s, rep_a).paradas if p.envio_id == parada.envio_id]
    assert (despues.recaudo, despues.estado_recaudo) == (Decimal("30000"), "COBRADO")


def test_recaudo_no_permitido_es_null(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s, recaudo_permitido=False)
    parada = _parada_de(s, cuenta, operacion, rep_a, hoja_a, monto_recaudo=Decimal("30000"))
    assert parada.recaudo is None and parada.estado_recaudo == "PENDIENTE"
    assert parada.reglas_entrega.recaudo_permitido is False


def test_recaudo_sin_monto_no_aplica(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    parada = _parada_de(s, _cuenta(s, recaudo_permitido=True), operacion, rep_a, hoja_a)
    assert parada.recaudo is None and parada.estado_recaudo == "NO_APLICA"


def test_reglas_vigentes_una_vez_por_cuenta(
    sesion_lucg: Session,
    operacion: Actores,
    rep_a: Principal,
    hoja_a: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    cuenta, otra = _cuenta(s), _cuenta(s, recaudo_permitido=True)
    for c in (cuenta, cuenta, otra):
        e = disponible(s, c, operacion, n=2)
        asignar(s, operacion, e.envio_id, e.bultos, hoja_a)
    leidas: list[uuid.UUID] = []
    original = descarga.reglas_vigentes

    def _contar(s: Session, cuenta_id: uuid.UUID, **kw: Any) -> Any:
        leidas.append(cuenta_id)
        return original(s, cuenta_id, **kw)

    monkeypatch.setattr(descarga, "reglas_vigentes", _contar)
    r = instantanea(s, rep_a)
    assert len(r.paradas) == 3
    assert sorted(leidas) == sorted([cuenta, otra])
    por_envio = {p.envio_id: p.reglas_entrega.recaudo_permitido for p in r.paradas}
    assert sorted(por_envio.values()) == [False, False, True]


def test_ruta_en_curso_sin_claves_de_receptor(
    sesion_lucg: Session, operacion: Actores, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    cuenta = _cuenta(s, receptores_permitidos=["DESTINATARIO", "FAMILIAR"], firma_delegada_permitida=True)
    e = disponible(s, cuenta, operacion, n=1)
    asignar(s, operacion, e.envio_id, e.bultos, hoja_a)
    recibir(s, rep_a, RecepcionIn(codigo=e.codigos[0], hora_dispositivo=AHORA), str(uuid.uuid4()))
    contexto_coordinador(s)
    registrar_salida_prueba(s, hoja_a)
    r = instantanea(s, rep_a)
    assert r.hoja is not None and r.hoja.estado == "EN_CURSO"
    assert '"receptor_' not in r.model_dump_json()


# --- causas e intentos (fase 3.4; D-02, D-05..D-08; regla 5) ---------------------------------------------

_CAUSAS_DB = text(
    "select codigo, nombre, categoria, exige_foto, exige_nota from app.causas_novedad where activo"
    " order by codigo"
)


def test_causas_activas_con_su_evidencia_ordenadas(sesion_lucg: Session, rep_a: Principal) -> None:
    """D-02, D-04: las causas activas del catálogo con la evidencia que exige cada una (0025)."""
    s = sesion_lucg
    r = instantanea(s, rep_a)
    assert [c.model_dump() for c in r.causas] == [dict(f) for f in s.execute(_CAUSAS_DB).mappings()]
    por_codigo = {c.codigo: c for c in r.causas}
    assert len(por_codigo) >= 11
    assert [c.codigo for c in r.causas] == sorted(por_codigo)
    assert (por_codigo["AUSENTE"].exige_foto, por_codigo["AUSENTE"].exige_nota) == (True, False)
    assert (por_codigo["OTRO"].exige_foto, por_codigo["OTRO"].exige_nota) == (False, True)
    assert (por_codigo["DANO"].exige_foto, por_codigo["DANO"].exige_nota) == (True, True)
    assert por_codigo["RECEPTOR_NO_AUTORIZADO"].exige_foto is True
    recaudo = por_codigo["RECAUDO_INCOMPLETO"]
    assert (recaudo.exige_foto, recaudo.exige_nota) == (False, False)


def test_causas_desactivar_una_la_quita_y_cambia_la_version(
    sesion_lucg: Session, operacion: Actores, cuenta_directo: uuid.UUID, rep_a: Principal, hoja_a: uuid.UUID
) -> None:
    s = sesion_lucg
    e = disponible(s, cuenta_directo, operacion)
    asignar(s, operacion, e.envio_id, e.bultos, hoja_a)
    antes = instantanea(s, rep_a)
    s.execute(text("update app.causas_novedad set activo = false where codigo = 'CLIMA'"))
    despues = instantanea(s, rep_a)
    assert "CLIMA" in {c.codigo for c in antes.causas}
    assert "CLIMA" not in {c.codigo for c in despues.causas}
    assert len(despues.causas) == len(antes.causas) - 1
    assert despues.version != antes.version


def _envio_de_ruta(s: Session, operacion: Actores) -> uuid.UUID:
    """Envío de dos bultos de una cuenta con el contrato por defecto (3 intentos en 3 días), EN_RUTA con el
    repartidor de `operacion` en su hoja de hoy."""
    contexto_coordinador(s)
    cuenta = crear_cuenta(s)
    crear_contrato(s, cuenta)
    envio, _ = envio_dos_bultos(s, cuenta)
    llevar_a_ruta(s, operacion, envio)
    return envio


def _parada_del_repartidor(s: Session, operacion: Actores, envio: uuid.UUID) -> Any:
    return next(p for p in instantanea(s, repartidor(operacion["repartidor"])).paradas if p.envio_id == envio)


def test_intentos_parada_sin_intentos(sesion_lucg: Session, operacion: Actores) -> None:
    s = sesion_lucg
    parada = _parada_del_repartidor(s, operacion, _envio_de_ruta(s, operacion))
    assert (parada.intentos_usados, parada.intentos_maximo) == (0, 3)
    assert parada.intentos_agotados is False and parada.fecha_acordada is None


def test_intentos_parada_con_un_fallido_y_luego_reprogramado(
    sesion_lucg: Session, operacion: Actores
) -> None:
    """D-05: un INTENTO_FALLIDO hoy cuenta 1 de 3; D-08: el REPROGRAMADO con fecha la lleva a la parada."""
    s = sesion_lucg
    envio = _envio_de_ruta(s, operacion)
    registrar_novedad(s, operacion, envio)
    parada = _parada_del_repartidor(s, operacion, envio)
    assert (parada.intentos_usados, parada.intentos_maximo, parada.intentos_agotados) == (1, 3, False)
    assert parada.fecha_acordada is None

    fecha = hoy_bogota() + timedelta(days=2)
    hoja = hoja_de(s, operacion["repartidor"])
    payload = payload_rutas(TipoEvento.REPROGRAMADO, hoja) | {"fecha_acordada": fecha.isoformat()}
    ev = nuevo_evento(
        TipoEvento.REPROGRAMADO,
        ActorTipo.USUARIO,
        actor_id=operacion["repartidor"],
        envio_id=envio,
        payload=payload,
    )
    registrar_evento(s, ev)
    parada = _parada_del_repartidor(s, operacion, envio)
    assert parada.fecha_acordada == fecha
    assert (parada.intentos_usados, parada.intentos_maximo, parada.intentos_agotados) == (1, 3, False)


def test_intentos_una_sola_consulta_por_ruta(
    sesion_lucg: Session, operacion: Actores, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sin N+1: la política de todas las paradas sale de una llamada a `politicas_de`."""
    s = sesion_lucg
    envios = {_envio_de_ruta(s, operacion) for _ in range(3)}
    llamadas: list[list[uuid.UUID]] = []
    original = intentos.politicas_de

    def _contar(s: Session, envio_ids: Any, ahora: datetime) -> Any:
        llamadas.append(list(envio_ids))
        return original(s, envio_ids, ahora)

    monkeypatch.setattr(intentos, "politicas_de", _contar)
    r = instantanea(s, repartidor(operacion["repartidor"]))
    assert envios <= {p.envio_id for p in r.paradas}
    assert len(llamadas) == 1 and envios <= set(llamadas[0])


# --- fecha máxima de reprogramación (fase 3.5; D-15, ADR-034 §11) -----------------------------------------


def test_reprogramar_hasta_sin_intentos_simula_el_de_hoy(sesion_lucg: Session, operacion: Actores) -> None:
    """Sin intentos no hay ventana; la novedad que se registre es el primero: hoy + ventana_dias - 1."""
    s = sesion_lucg
    parada = _parada_del_repartidor(s, operacion, _envio_de_ruta(s, operacion))
    assert parada.ventana_vence is None
    assert parada.reprogramar_hasta == hoy_bogota() + timedelta(days=2)


def test_reprogramar_hasta_con_el_ultimo_intento_por_usar_es_null(
    sesion_lucg: Session, operacion: Actores
) -> None:
    """Dos intentos en días distintos de 3: el que se registre hoy es el último; ninguna fecha pasaría."""
    s = sesion_lucg
    envio = _envio_de_ruta(s, operacion)
    hoy = hoy_bogota()
    for dias in (2, 1):
        registrar_novedad(
            s, operacion, envio, hora=datetime.combine(hoy - timedelta(days=dias), time(12), BOGOTA)
        )
    parada = _parada_del_repartidor(s, operacion, envio)
    assert (parada.intentos_usados, parada.intentos_agotados) == (2, False)
    assert parada.ventana_vence == hoy
    assert parada.reprogramar_hasta is None


def test_reprogramar_hasta_una_lectura_simulada_y_en_la_version(
    sesion_lucg: Session, operacion: Actores, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sin N+1: una llamada a `reprogramar_hasta_de` con el fallido simulado; el campo entra en la versión."""
    s = sesion_lucg
    envios = {_envio_de_ruta(s, operacion) for _ in range(2)}
    principal = repartidor(operacion["repartidor"])
    antes = instantanea(s, principal)
    llamadas: list[tuple[list[uuid.UUID], bool]] = []
    original = intentos.reprogramar_hasta_de

    def _otra_fecha(s: Session, envio_ids: Any, ahora: datetime, *, simular_fallido: bool) -> Any:
        llamadas.append((list(envio_ids), simular_fallido))
        return {e: None for e in original(s, envio_ids, ahora, simular_fallido=simular_fallido)}

    monkeypatch.setattr(intentos, "reprogramar_hasta_de", _otra_fecha)
    despues = instantanea(s, principal)
    assert len(llamadas) == 1 and envios <= set(llamadas[0][0]) and llamadas[0][1] is True
    assert {p.reprogramar_hasta for p in despues.paradas} == {None}
    assert despues.version != antes.version
