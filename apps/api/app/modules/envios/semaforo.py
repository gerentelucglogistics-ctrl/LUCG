"""Umbral del semáforo por cuenta (D-14 de 4.3). El nivel se calcula en `vencimientos.nivel`.

Tablero, novedades, hoja y app leen las horas de amarillo solo por aquí.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.modules.cuentas.reglas import ReglasContrato
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.servicio import contratos_vigentes, reglas_del_contrato
from app.modules.envios.vencimientos import Nivel, amarillo_desde, nivel

_CLAVE = "semaforo_amarillo_horas"


def _horas(valor: object) -> int:
    """Valida el valor guardado con `ReglasContrato`; ausente o null, el defecto."""
    try:
        reglas = ReglasContrato.model_validate({} if valor is None else {_CLAVE: valor})
    except ValidationError:
        raise ReglasContratoInvalidas(f"{_CLAVE} no es válido") from None
    return reglas.semaforo_amarillo_horas


def horas_amarillo_por_cuenta(s: Session, cuenta_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Horas de amarillo del contrato vigente hoy de cada cuenta pedida; todas salen, con o sin contrato."""
    contratos = contratos_vigentes(s, cuenta_ids)
    return {c: _horas(reglas_del_contrato(contratos.get(c)).get(_CLAVE)) for c in cuenta_ids}


def nivel_de(fecha_limite: datetime | None, horas: int, ahora: datetime) -> Nivel | None:
    return nivel(fecha_limite, amarillo_desde(fecha_limite, horas), ahora)
