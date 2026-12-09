"""Las fixtures del módulo recepcion dejan lo que prometen (cuentas sin conector con contrato y usuarios)."""

import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session


def test_cuentas_sin_conector_con_contrato_vigente(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, cuenta_ocasional: uuid.UUID
) -> None:
    filas = sesion_lucg.execute(
        text(
            "select c.tipo::text, c.estado, (k.reglas->>'recaudo_permitido')::boolean,"
            " k.reglas->>'plazo_dias'"
            " from app.cuentas c join app.contratos k on k.cuenta_id = c.id and k.vigente_hasta is null"
            " where c.id = any(:ids) order by c.tipo"
        ),
        {"ids": [cuenta_directo, cuenta_ocasional]},
    ).all()
    assert [tuple(f) for f in filas] == [("DIRECTO", "ACTIVA", True, "2"), ("OCASIONAL", "ACTIVA", True, "2")]


def test_usuarios_internos(
    sesion_lucg: Session,
    usuario_bodega: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_superadmin: uuid.UUID,
) -> None:
    roles = dict(
        sesion_lucg.execute(
            text("select id, roles[1] from app.usuarios where id = any(:ids) and estado = 'ACTIVO'"),
            {"ids": [usuario_bodega, usuario_coordinador, usuario_superadmin]},
        ).all()
    )
    assert roles == {
        usuario_bodega: "bodega",
        usuario_coordinador: "coordinador",
        usuario_superadmin: "superadministrador",
    }
