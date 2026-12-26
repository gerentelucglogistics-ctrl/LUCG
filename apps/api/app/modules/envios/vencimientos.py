"""Capa pura de antigüedad, vencimiento y retraso de envíos (R24; D-01, D-04, D-05, D-07 de 1.3).

No toca la base de datos ni lee la hora del sistema: `ahora` siempre llega como parámetro (D-01), así las
consultas (plan 04), el .xlsx (plan 06) y el semáforo (4.3) comparten la misma decisión con un instante fijo.
La antigüedad se cuenta en días calendario de America/Bogota, no de UTC (D-05, regla 7). Los rangos son una
constante de este módulo y no una clave del contrato (D-05). 1.3 no recalcula el plazo: lee
`envios.fecha_limite`, que fijó `plazos.calcular_fecha_limite` al registrar la llegada (D-04).

La multa estimada sale de `contratos.reglas` (D-06..D-09, `docs/dominio/reglas-imile.md` §Multa): se calcula
en Decimal de punta a punta y, sin valor cargado, queda «por confirmar: gerencia»; nunca se inventa un monto.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal, cast, get_args

from app.modules.envios.plazos import BOGOTA

Rango = Literal["0", "1", "2", "3-5", "6+"]
#: Códigos del semáforo, los mismos de `NivelSemaforo` en `packages/ui`.
Nivel = Literal["ok", "alerta", "error"]

# (etiqueta, desde, hasta) en días calendario de Bogotá; `hasta` None = sin tope.
# Cubren cada entero >= 0 exactamente una vez.
RANGOS: tuple[tuple[Rango, int, int | None], ...] = (
    ("0", 0, 0),
    ("1", 1, 1),
    ("2", 2, 2),
    ("3-5", 3, 5),
    ("6+", 6, None),
)

_DIA = timedelta(days=1)


def _exigir_zona(valor: datetime, nombre: str) -> None:
    if valor.tzinfo is None or valor.utcoffset() is None:
        raise ValueError(f"{nombre} debe traer zona horaria")


def dias_antiguedad(llegada: datetime, ahora: datetime) -> int:
    """Fecha de Bogotá de `ahora` menos la de la llegada.

    Negativa si la llegada es posterior a `ahora`; se devuelve tal cual y `rango_de` la rechaza.
    """
    _exigir_zona(llegada, "la llegada")
    _exigir_zona(ahora, "ahora")
    return (ahora.astimezone(BOGOTA).date() - llegada.astimezone(BOGOTA).date()).days


def rango_de(dias: int) -> Rango:
    for etiqueta, desde, hasta in RANGOS:
        if dias >= desde and (hasta is None or dias <= hasta):
            return etiqueta
    raise ValueError(f"los días de antigüedad no pueden ser negativos: {dias!r}")


def es_vencido(fecha_limite: datetime | None, ahora: datetime) -> bool:
    """Estricto (D-01): vence después de la fecha límite, no en ella. Sin fecha límite no vence (D-04)."""
    return fecha_limite is not None and fecha_limite < ahora


def amarillo_desde(limite: datetime | None, horas: int) -> datetime | None:
    """Instante desde el que el envío está por vencer (D-14 de 4.3); sin fecha límite, None."""
    if limite is None:
        return None
    _exigir_zona(limite, "la fecha límite")
    return limite - timedelta(hours=horas)


def nivel(limite: datetime | None, amarillo_desde: datetime | None, ahora: datetime) -> Nivel | None:
    """Semáforo de un plazo; sin fecha límite, None. La app repite esta comparación en `packages/ui` con la
    misma tabla de casos (`plazo.casos.json`)."""
    _exigir_zona(ahora, "ahora")
    if limite is None:
        return None
    _exigir_zona(limite, "la fecha límite")
    if es_vencido(limite, ahora):
        return "error"
    if amarillo_desde is None:
        return "ok"
    _exigir_zona(amarillo_desde, "el inicio del amarillo")
    return "alerta" if amarillo_desde <= ahora else "ok"


def vence_hoy(fecha_limite: datetime | None, ahora: datetime) -> bool:
    """No vencido todavía y con la fecha límite en el mismo día de Bogotá que `ahora` (D-11 de 3.1)."""
    _exigir_zona(ahora, "ahora")
    if fecha_limite is None:
        return False
    _exigir_zona(fecha_limite, "la fecha límite")
    return not es_vencido(fecha_limite, ahora) and (
        fecha_limite.astimezone(BOGOTA).date() == ahora.astimezone(BOGOTA).date()
    )


def retraso(fecha_limite: datetime, referencia: datetime) -> timedelta:
    """`referencia` es `ahora` para los vencidos y `entregado_en` para los entregados tarde."""
    return referencia - fecha_limite


def dias_iniciados(r: timedelta) -> int:
    """ceil(retraso / 24 h) (D-07): 1 minuto = 1 día, 24 h = 1 día, 24 h + 1 s = 2 días; 0 sin retraso.

    Con aritmética entera de timedelta: los microsegundos cuentan como un segundo iniciado.
    """
    if r <= timedelta(0):
        return 0
    return -(-r // _DIA)


# --- multa estimada ---

TipoMulta = Literal["FIJO_POR_ENVIO", "FIJO_POR_DIA", "PORCENTAJE_FLETE"]
_TIPOS_MULTA: frozenset[str] = frozenset(get_args(TipoMulta))
LEYENDA_POR_CONFIRMAR = "por confirmar: gerencia"
_CENTAVO = Decimal("0.01")


@dataclass(frozen=True)
class ConfigMulta:
    tipo: TipoMulta | None
    valor: Decimal | None
    flete: Decimal | None

    @property
    def por_confirmar(self) -> bool:
        """Sin tipo o sin valor (D-06), o porcentaje del flete sin flete cargado (D-08)."""
        return (
            self.tipo is None
            or self.valor is None
            or (self.tipo == "PORCENTAJE_FLETE" and self.flete is None)
        )


@dataclass(frozen=True)
class EstimacionMulta:
    estado: Literal["CALCULADA", "POR_CONFIRMAR"]
    monto: Decimal | None


_POR_CONFIRMAR = EstimacionMulta("POR_CONFIRMAR", None)


def _monto(valor: object, nombre: str) -> Decimal | None:
    """Número de jsonb (int o float de json.loads) a Decimal vía str, sin pasar por float.

    Se rechazan bool (antes que int, como en `plazos`), texto, negativos y no finitos.
    """
    if valor is None:
        return None
    if isinstance(valor, bool) or not isinstance(valor, int | float | Decimal):
        raise ValueError(f"{nombre} debe ser un número >= 0: {valor!r}")
    numero = Decimal(str(valor))
    if not numero.is_finite() or numero < 0:
        raise ValueError(f"{nombre} debe ser un número >= 0: {valor!r}")
    return numero


def _redondear(monto: Decimal) -> Decimal:
    return monto.quantize(_CENTAVO, rounding=ROUND_HALF_UP)


def leer_config_multa(reglas: Mapping[str, Any]) -> ConfigMulta:
    """Lee `reglas["multa"]` y `reglas["flete_por_envio"]`; ausente equivale a null.

    Reglas mal tipadas lanzan ValueError (D-09); el plan 04 lo convierte en ReglasContratoInvalidas.
    """
    multa = reglas.get("multa")
    if multa is None:
        multa = {}
    elif not isinstance(multa, Mapping):
        raise ValueError(f"multa debe ser un objeto: {multa!r}")
    tipo = multa.get("tipo")
    if tipo is not None and (not isinstance(tipo, str) or tipo not in _TIPOS_MULTA):
        raise ValueError(f"multa.tipo desconocido: {tipo!r}")
    return ConfigMulta(
        tipo=cast(TipoMulta | None, tipo),
        valor=_monto(multa.get("valor"), "multa.valor"),
        flete=_monto(reglas.get("flete_por_envio"), "flete_por_envio"),
    )


def estimar_multa(cfg: ConfigMulta, r: timedelta) -> EstimacionMulta:
    """Multa estimada de un envío con retraso `r` > 0, redondeada HALF_UP a 0,01 (A2).

    El llamador agrupa según D-06: para los vencidos pasa `ahora - fecha_limite` y para los entregados
    tarde `entregado_en - fecha_limite`.
    - FIJO_POR_ENVIO: `valor` una vez por envío.
    - FIJO_POR_DIA: `valor` por día iniciado (D-07).
    - PORCENTAJE_FLETE: `flete * valor / 100` una vez por envío, con `valor` en escala 0 a 100 (supuesto A1,
      `docs/dominio/reglas-imile.md` §Multa).
    Sin valor o sin flete cargado devuelve POR_CONFIRMAR sin monto: nunca se inventa una multa (D-08, D-09).
    """
    if r <= timedelta(0):
        raise ValueError(f"la multa solo se estima con retraso positivo: {r!r}")
    if cfg.por_confirmar:
        return _POR_CONFIRMAR
    valor, flete = cfg.valor, cfg.flete
    assert valor is not None  # por_confirmar ya descartó la falta de valor (y de flete en el porcentaje)
    if cfg.tipo == "FIJO_POR_ENVIO":
        monto = valor
    elif cfg.tipo == "FIJO_POR_DIA":
        monto = valor * dias_iniciados(r)
    else:
        assert flete is not None
        monto = flete * valor / 100
    return EstimacionMulta("CALCULADA", _redondear(monto))


def sumar_montos(cfg: ConfigMulta, estimaciones: Iterable[EstimacionMulta]) -> EstimacionMulta:
    """Suma de los montos ya redondeados por envío (A2).

    POR_CONFIRMAR si la config o alguna estimación lo es; sin estimaciones y con config calculable, 0,00.
    """
    if cfg.por_confirmar:
        return _POR_CONFIRMAR
    total = Decimal("0.00")
    for e in estimaciones:
        if e.estado == "POR_CONFIRMAR" or e.monto is None:
            return _POR_CONFIRMAR
        total += e.monto
    return EstimacionMulta("CALCULADA", _redondear(total))


def riesgo_perdido_dias(reglas: Mapping[str, Any]) -> int | None:
    """Días sin cierre para alertar riesgo de perdido (D-15 del dominio); null = por confirmar."""
    dias = reglas.get("riesgo_perdido_dias")
    if dias is None:
        return None
    if isinstance(dias, bool) or not isinstance(dias, int) or dias < 1:
        raise ValueError(f"riesgo_perdido_dias debe ser un entero >= 1: {dias!r}")
    return dias
