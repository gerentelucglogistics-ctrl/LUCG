"""Plazo legal de la PQR (D-01, D-02; ADR-037 §6). Qué día es hábil lo decide `envios/festivos.py`.

Los de servicio salen del contrato de la cuenta vigente en la fecha desde la que corre el plazo; los de datos
personales, de `app.parametros`: los fija la ley y puede no haber cuenta. `hoy` siempre llega de fuera.
"""

import uuid
from datetime import date

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.cuentas.reglas import PQR_PLAZO_HABILES, ReglasContrato
from app.modules.envios.errores import ReglasContratoInvalidas
from app.modules.envios.festivos import habiles_entre, sumar_habiles
from app.modules.envios.servicio import reglas_vigentes
from app.modules.envios.vencimientos import Nivel
from app.modules.pqr.esquemas import ClasePqr, PlazoPqrOut, ResultadoPlazo

#: «Por vencer» son estos días hábiles o menos; la lista y el tablero usan el mismo tope.
HABILES_POR_VENCER = 3

#: Clase de datos personales → (parámetro, días si falta o está mal escrito).
_DATOS_PERSONALES: dict[str, tuple[str, int]] = {
    "CONSULTA_DATOS": ("datos_consulta_plazo_habiles", 10),
    "RECLAMO_DATOS": ("datos_reclamo_plazo_habiles", 15),
}
_PARAMETRO = text("select valor from app.parametros where clave = :c")


def _del_parametro(s: Session, clave: str, defecto: int) -> int:
    try:
        dias = int(str(s.execute(_PARAMETRO, {"c": clave}).scalar()))
    except ValueError:
        return defecto
    minimo, maximo = PQR_PLAZO_HABILES
    return dias if minimo <= dias <= maximo else defecto


def _del_contrato(s: Session, clave: str, cuenta_id: uuid.UUID | None, en: date) -> int:
    """El valor del contrato vigente en `en`, validado; sin cuenta, contrato o clave, el defecto."""
    valor = None if cuenta_id is None else reglas_vigentes(s, cuenta_id, en=en).get(clave)
    try:
        reglas = ReglasContrato.model_validate({} if valor is None else {clave: valor})
    except ValidationError:
        raise ReglasContratoInvalidas(f"{clave} no es válido") from None
    dias: int = getattr(reglas, clave)
    return dias


def dias_del_plazo(s: Session, clase: ClasePqr, cuenta_id: uuid.UUID | None, en: date) -> int:
    """Días hábiles para responder una PQR recibida en `en`."""
    parametro = _DATOS_PERSONALES.get(clase)
    if parametro is not None:
        return _del_parametro(s, *parametro)
    return _del_contrato(s, "pqr_plazo_habiles", cuenta_id, en)


def dias_del_recurso(s: Session, cuenta_id: uuid.UUID | None, en: date) -> int:
    """Días hábiles del plazo nuevo al reabrir, para todas las clases, desde la fecha en que recurrió."""
    return _del_contrato(s, "pqr_recurso_plazo_habiles", cuenta_id, en)


def tope_por_vencer(hoy: date) -> date:
    """Una PQR sin cerrar que venza a más tardar este día está por vencer."""
    return sumar_habiles(hoy, HABILES_POR_VENCER)


def plazo_de(vence_en: date, hoy: date, *, respondida_en: date | None = None) -> PlazoPqrOut:
    """Plazo que se muestra. `respondida_en` solo en una cerrada: ya no tiene nivel, sino resultado."""
    if respondida_en is not None:
        resultado: ResultadoPlazo = "A_TIEMPO" if respondida_en <= vence_en else "FUERA_DE_PLAZO"
        return PlazoPqrOut(vence_en=vence_en, nivel=None, habiles=None, resultado=resultado)
    nivel: Nivel = "error" if hoy > vence_en else "alerta" if vence_en <= tope_por_vencer(hoy) else "ok"
    return PlazoPqrOut(vence_en=vence_en, nivel=nivel, habiles=habiles_entre(hoy, vence_en), resultado=None)
