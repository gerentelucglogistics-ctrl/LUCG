"""Los datos de quien reclama y lo que se escribe viven solo en la PQR (T-4.3-21; ADR-037 §3)."""

import logging
import uuid
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.pqr import movimientos
from app.modules.pqr.esquemas import CorreccionIn, NotaIn, ReaperturaIn, ResponsableIn, RespuestaIn
from tests.envios.conftest import Actores
from tests.fabricas_bodega import crear_envio_bultos
from tests.pqr.conftest import DESCRIPCION, HOY, NOMBRE, TELEFONO, Registrar

CORREO = "zoraida@quintanamarca.example"
NOTA = "Nota irrepetible de la investigación"
RESPUESTA = "Respuesta irrepetible al reclamo"
RECURSO = "Recurso irrepetible de la persona"
MOTIVO = "Motivo irrepetible de la corrección"
VALOR = "987654.32"
UNICOS = (NOMBRE, "Quintanamarca", TELEFONO, CORREO, DESCRIPCION, NOTA, RESPUESTA, RECURSO, MOTIVO, VALOR)


def test_el_flujo_completo_no_deja_datos_fuera_de_la_pqr(
    registrar: Registrar,
    sesion_lucg: Session,
    coordinador: Principal,
    actores: Actores,
    cuenta_directo: uuid.UUID,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    s = sesion_lucg
    envio = crear_envio_bultos(s, cuenta_directo, n=1, actores=actores)
    claves: list[str] = []

    def _clave() -> str:
        claves.append(str(uuid.uuid4()))
        return claves[-1]

    p = registrar(_clave(), envio_id=str(envio.envio_id), correo=CORREO)
    escrituras: list[tuple[Any, Any]] = [
        (movimientos.anotar, lambda v: NotaIn(texto=NOTA)),
        (
            movimientos.cambiar_responsable,
            lambda v: ResponsableIn(responsable_id=actores["coordinador"], version=v),
        ),
        (
            movimientos.corregir,
            lambda v: CorreccionIn(
                version=v,
                motivo=MOTIVO,
                clase="RECLAMO",
                motivo_reclamo="DANO",
                valor_declarado=VALOR,
                envio_id=envio.envio_id,
                fecha=p.recibida_en,
            ),
        ),
        (
            movimientos.responder,
            lambda v: RespuestaIn(version=v, texto=RESPUESTA, fecha=HOY, canal="CORREO"),
        ),
        (movimientos.reabrir, lambda v: ReaperturaIn(version=v, texto=RECURSO, fecha=HOY)),
    ]
    for escribir, entrada in escrituras:
        p = escribir(s, coordinador, p.id, entrada(p.version), _clave(), hoy=HOY)
    assert len(p.movimientos) == 6

    # Como `postgres`: sin que la RLS esconda una fila.
    s.execute(text("reset role"))
    filas = {
        tabla: s.execute(text(f"select to_jsonb(t)::text from app.{tabla} t")).scalars().all()  # noqa: S608
        for tabla in ("auditoria", "idempotencia", "eventos")
    }
    s.execute(text("set local role lucg_api"))
    assert sum(str(p.id) in f for f in filas["auditoria"]) == 6
    guardadas = [f for f in filas["idempotencia"] if any(c in f for c in claves)]
    assert len(guardadas) == 6

    salida = capsys.readouterr()
    textos = [*(f for grupo in filas.values() for f in grupo), caplog.text, salida.out, salida.err]
    for dato in UNICOS:
        assert not any(dato.lower() in t.lower() for t in textos), dato
