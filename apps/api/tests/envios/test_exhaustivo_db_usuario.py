"""Toda transición de USUARIO por rol contra Postgres real (D-16, D-19 nivel 2; R12, R13, R14; T-2.2-34).

22 orígenes (None + 21 estados) por los 29 tipos con actor USUARIO por los 7 roles, sin muestreo: cada caso da
exactamente `resultado_esperado` (permiso, CORRECCION, oráculo de transiciones.md, custodio D-11); un error no
inserta nada y un registro válido deja cada bulto y el envío iguales a `derivar_envio` de lo guardado. Más la
variante dirigida: el mismo evento con el `bulto_id` del primer bulto, con el rol de `actor_para` (el permiso
no depende de `bulto_id`). Las filas de H3-H5 se ejercen igual que las de H1 (D-16).

Datos del módulo en `conexion_compartida` (fixture `escenario`) y un SAVEPOINT por caso.
"""

import itertools

import pytest
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from app.modules.envios.errores import (
    CorreccionSinPermiso,
    CustodioInvalido,
    EventoSinPermiso,
    HojaDeOtroRepartidor,
    HojaInvalida,
    PayloadInvalido,
    TransicionInvalida,
)
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from tests.envios.exhaustivo_db_comun import (
    ORIGENES,
    ROLES,
    TIPOS_USUARIO,
    Escenario,
    id_origen,
    preparar_escenario,
    recorrer,
    registrar_y_comprobar,
    resultado_dirigido,
    resultado_esperado,
    rol_de_actor_para,
)

E = EstadoOperativo
T = TipoEvento
U = ActorTipo.USUARIO

#: Casos recorridos por origen (sin bulto_id, dirigidos); `test_numero_de_casos` los suma al final.
RECORRIDOS: dict[EstadoOperativo | None, tuple[int, int]] = {}


@pytest.fixture(scope="module")
def escenario(conexion_compartida: Connection) -> Escenario:
    return preparar_escenario(conexion_compartida)


@pytest.mark.parametrize("origen", ORIGENES, ids=id_origen)
def test_toda_transicion_de_usuario_por_rol(
    sesion_compartida: Session, escenario: Escenario, origen: EstadoOperativo | None
) -> None:
    s = sesion_compartida
    casos = ((tipo, U, rol) for tipo, rol in itertools.product(TIPOS_USUARIO, ROLES))
    recorridos = recorrer(s, escenario, origen, casos)
    dirigidos = 0
    # Sin variante dirigida con origen None: bulto_id con envio_nuevo es PayloadInvalido (plan 07).
    for tipo in TIPOS_USUARIO if origen is not None else ():
        rol = rol_de_actor_para(escenario, tipo)
        registrar_y_comprobar(s, escenario, origen, tipo, U, rol, dirigido=True)
        dirigidos += 1
    RECORRIDOS[origen] = (recorridos, dirigidos)


def test_numero_de_casos() -> None:
    """22 x 29 x 7 sin bulto_id (None incluido) + 21 x 29 dirigidos: la exhaustiva no puede quedar vacía.

    Corre después de las 22 parametrizadas (orden del archivo); seleccionada sola no tiene qué contar.
    """
    if len(RECORRIDOS) < len(ORIGENES):
        pytest.skip("solo cuenta cuando corrieron los 22 orígenes")
    assert len(ORIGENES) == 22 and len(TIPOS_USUARIO) == 29 and len(ROLES) == 7
    assert sum(n for n, _ in RECORRIDOS.values()) == 22 * 29 * 7
    assert sum(d for _, d in RECORRIDOS.values()) == 21 * 29


# --- reglas del esperado (sin base): que el oráculo diga lo que dicen los documentos ---------------------


@pytest.mark.parametrize("origen", [E.PENDIENTE_RECOGIDA, E.ASIGNADO], ids=id_origen)
def test_custodia_repartidor_exige_ficha(origen: EstadoOperativo) -> None:
    """D-11: el superadministrador tiene el permiso pero no ficha; el repartidor con ficha pasa.

    ADR-029 §3: rutas va antes que custodio; desde ASIGNADO el bulto está en la hoja de otro
    (HojaDeOtroRepartidor) y desde PENDIENTE_RECOGIDA (H5, sin hoja) sigue CustodioInvalido."""
    esperado = HojaDeOtroRepartidor if origen is E.ASIGNADO else CustodioInvalido
    assert resultado_esperado(origen, T.CUSTODIA_REPARTIDOR, U, "superadministrador").error is esperado
    assert resultado_esperado(origen, T.CUSTODIA_REPARTIDOR, U, "coordinador").error is EventoSinPermiso
    ok = resultado_esperado(origen, T.CUSTODIA_REPARTIDOR, U, "repartidor")
    assert ok.error is None and ok.oraculo is not None
    assert {c for _, c in ok.oraculo.destinos} == {"REPARTIDOR"}


def test_transferencia_entre_repartidores_y_troncal() -> None:
    en_poder = E.EN_PODER_REPARTIDOR
    # ADR-029 §3: rutas antes que custodio; la hoja del payload no es del superadministrador.
    superadministrador = resultado_esperado(en_poder, T.TRANSFERENCIA, U, "superadministrador")
    assert superadministrador.error is HojaDeOtroRepartidor
    r = resultado_esperado(en_poder, T.TRANSFERENCIA, U, "repartidor")
    assert r.oraculo is not None and r.oraculo.tipo == "SIN_CAMBIO" and r.oraculo.mueve_custodia
    troncal = resultado_esperado(E.GUIA_CREADA, T.TRANSFERENCIA, U, "superadministrador")
    assert troncal.oraculo is not None and troncal.oraculo.destinos == {
        (E.EN_TRANSITO_A_LUCG, "VEHICULO_TRONCAL")
    }


def test_reglas_por_rol() -> None:
    assert resultado_esperado(E.GUIA_CREADA, T.RECEPCION_ESCANEO, U, "coordinador").error is None
    for rol in ("administrador", "operador"):
        assert resultado_esperado(E.GUIA_CREADA, T.ANULADO, U, rol).error is None
        assert resultado_esperado(E.GUIA_CREADA, T.RECEPCION_ESCANEO, U, rol).error is EventoSinPermiso
    for origen, tipo in itertools.product(ORIGENES, TIPOS_USUARIO):
        esperado = CorreccionSinPermiso if tipo is T.CORRECCION else EventoSinPermiso
        if tipo is T.INTENTO_PARCIAL:  # D-05 de 3.3: sin bulto_id se rechaza antes del permiso
            esperado = PayloadInvalido
        assert resultado_esperado(origen, tipo, U, "consulta").error is esperado


def test_intento_parcial_sin_bulto_es_payload_invalido() -> None:
    """D-05 de 3.3: sin bulto_id, PayloadInvalido para todo rol y origen; con bulto_id decide la matriz."""
    for origen, rol in itertools.product(ORIGENES, ROLES):
        assert resultado_esperado(origen, T.INTENTO_PARCIAL, U, rol).error is PayloadInvalido
    assert resultado_dirigido(E.EN_RUTA, T.INTENTO_PARCIAL, "consulta").error is EventoSinPermiso
    dirigido = resultado_dirigido(E.EN_RUTA, T.INTENTO_PARCIAL, "repartidor")
    assert dirigido.error is None and dirigido.oraculo is not None


def test_ruta_y_entrega_exigen_la_hoja_del_actor() -> None:
    """D-02 de 3.3: EN_PODER_REPARTIDOR está en la hoja del segundo repartidor; los orígenes preparados por
    CORRECCION no tienen hoja vigente."""
    for rol in ("repartidor", "superadministrador"):
        en_poder = resultado_esperado(E.EN_PODER_REPARTIDOR, T.RUTA_INICIADA, U, rol)
        assert en_poder.error is HojaDeOtroRepartidor
        for origen in (E.EN_RUTA, E.ENTREGADO_PARCIAL, E.CON_NOVEDAD):
            assert resultado_esperado(origen, T.INTENTO_EXITOSO, U, rol).error is HojaInvalida
        assert resultado_esperado(E.REPROGRAMADO, T.RUTA_INICIADA, U, rol).error is HojaInvalida
    assert resultado_esperado(E.EN_RUTA, T.INTENTO_EXITOSO, U, "bodega").error is EventoSinPermiso


def test_correccion_por_rol() -> None:
    for origen, rol in itertools.product(ORIGENES, ROLES):
        r = resultado_esperado(origen, T.CORRECCION, U, rol)
        if rol not in ("superadministrador", "coordinador"):
            assert r.error is CorreccionSinPermiso
        elif origen is None:
            assert r.error is TransicionInvalida
        else:
            assert r.error is None and r.oraculo is not None and r.oraculo.tipo == "VALIDA"


def test_creacion_desde_none() -> None:
    r = resultado_esperado(None, T.ENVIO_CREADO, U, "operador")
    assert r.oraculo is not None
    assert {h for h, _ in r.oraculo.destinos} == {E.GUIA_CREADA, E.PENDIENTE_RECOGIDA}
    # Desde 2.4 (ADR-027) bodega tiene `envios.crear`; consulta sigue sin él.
    assert resultado_esperado(None, T.RELACION_IMPORTADA, U, "bodega").error is None
    assert resultado_esperado(None, T.RELACION_IMPORTADA, U, "consulta").error is EventoSinPermiso
    assert resultado_esperado(None, T.CLASIFICADO, U, "bodega").error is TransicionInvalida


def test_dirigido_de_envio_es_payload_invalido() -> None:
    assert resultado_dirigido(E.EN_RUTA, T.RECAUDO_COBRADO, "repartidor").error is PayloadInvalido
    assert resultado_dirigido(E.EN_RUTA, T.RECAUDO_COBRADO, "bodega").error is EventoSinPermiso
