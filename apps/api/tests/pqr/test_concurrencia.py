"""Dos respuestas simultáneas a la misma PQR (fase 4.3; ADR-037; T-4.3-18).

Molde de `tests/hojas_ruta/test_concurrencia.py`: hace COMMIT, porque solo así dos transacciones compiten por
el candado de la fila. La PQR no se borra: queda CERRADA en la base local y con una cuenta propia, así que no
entra en las listas ni en las cifras de las demás pruebas.
"""

import uuid

from sqlalchemy import Engine, text

from app.core.errors import ErrorDominio
from app.modules.pqr import movimientos, servicio
from app.modules.pqr.esquemas import PqrIn, RespuestaIn
from tests.fabricas import crear_cuenta
from tests.hojas_ruta.test_concurrencia import (
    _coordinador,
    _en_hilo,
    _esperar_bloqueo,
    _sesion,
    engine,  # noqa: F401 (fixture de pytest)
)
from tests.pqr.conftest import HOY, cuerpo_pqr


def test_dos_respuestas_a_la_vez_dejan_una(engine: Engine) -> None:  # noqa: F811
    coordinador = _coordinador(engine)
    with _sesion(engine) as s:
        cuenta = crear_cuenta(s)
        actores = {"coordinador": uuid.UUID(coordinador.user_id)}
        datos = PqrIn.model_validate(cuerpo_pqr(actores, cuenta_id=str(cuenta), relacion="CUENTA"))
        p = servicio.registrar(s, coordinador, datos, str(uuid.uuid4()), hoy=HOY)
        s.commit()
    respuesta = RespuestaIn(version=p.version, texto="Respondido", fecha=HOY, canal="CORREO")

    primera = _sesion(engine)
    try:
        movimientos.responder(primera, coordinador, p.id, respuesta, str(uuid.uuid4()), hoy=HOY)
        hilo, segunda, pid = _en_hilo(
            engine,
            lambda s: movimientos.responder(s, coordinador, p.id, respuesta, str(uuid.uuid4()), hoy=HOY),
        )
        _esperar_bloqueo(engine, pid)
        primera.commit()
    finally:
        primera.close()
    hilo.join(timeout=15)

    error = segunda["error"]
    assert isinstance(error, ErrorDominio), segunda
    assert error.codigo in {"PQR_CERRADA", "PQR_CAMBIADA"}
    with _sesion(engine) as s:
        respuestas = s.execute(
            text("select count(*) from app.pqr_movimientos where pqr_id = :p and tipo = 'RESPUESTA'"),
            {"p": p.id},
        ).scalar_one()
    assert respuestas == 1
