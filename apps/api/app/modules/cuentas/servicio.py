"""Servicio de cuentas: las que usan un conector, para que la consola elija a cuál cargar archivos."""

from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.esquemas import CuentaOut
from app.modules.envios.servicio import contratos_vigentes

# 1.2 no guarda el conector en la cuenta: lo asocia `app.importaciones.conector`, y la cuenta de IMILE se
# llama IMILE (seed y runbook). Una cuenta ALIADO usa el conector si su nombre empieza por el del conector o
# si ya tiene importaciones de él. Con RLS, la lectura solo ve lo que el contexto permite.
_CUENTAS_CON_CONECTOR = text(
    """
    select c.id, c.nombre, c.tipo::text as tipo
    from app.cuentas c
    where c.tipo = 'ALIADO'
      and (
        upper(btrim(c.nombre)) like upper(:conector) || '%'
        or exists (select 1 from app.importaciones i where i.cuenta_id = c.id and i.conector = :conector)
      )
    """
)


def cuentas_con_conector(s: Session, conector: Literal["IMILE"]) -> list[CuentaOut]:
    """Cuentas ALIADO del conector, con contrato vigente primero y luego por nombre.

    `contrato_vigente` sale de `envios.servicio.contratos_vigentes` (fecha de Bogotá); no se recalcula aquí.
    """
    filas = s.execute(_CUENTAS_CON_CONECTOR, {"conector": conector}).mappings().all()
    vigentes = contratos_vigentes(s, [f["id"] for f in filas])
    cuentas = [
        CuentaOut(id=f["id"], nombre=f["nombre"], tipo=f["tipo"], contrato_vigente=f["id"] in vigentes)
        for f in filas
    ]
    return sorted(cuentas, key=lambda c: (not c.contrato_vigente, c.nombre.casefold()))
