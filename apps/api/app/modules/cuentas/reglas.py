"""Esquema estricto de las reglas de un contrato y del formato de reporte (fase 2.1; D-10, R02).

`ReglasContrato` valida `app.contratos.reglas` y `FormatoReporte` valida `app.contratos.formato_reporte`;
son la única validación de la API y de la consola. La migración 0012 (plan 05) copia las claves en sus
líneas `claves_reglas`/`claves_formato` y una prueba las compara con este esquema.

Los rangos numéricos son constantes con nombre: [ASSUMED] sin confirmar con LUCG (supuesto A1); si un
contrato real legítimo se rechaza, se ajusta la constante. `evidencias_requeridas` acepta `foto` y `firma`
[ASSUMED] (A3). La plantilla de `FormatoReporte` es [ASSUMED] (A9): R02 pide formato de reporte por cuenta
y no existe catálogo; `IMILE_CIERRE` nombra la exportación de cierre de 1.5.

Pydantic no consulta la base: los códigos de `receptores_permitidos` los valida el servicio contra
`app.tipos_receptor`.
"""

from decimal import Decimal
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator

from app.modules.conectores.imile.calidad import _HHMM, umbrales_efectivos
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.vencimientos import TipoMulta

# [ASSUMED] sin confirmar con LUCG (A1): rangos razonables, ajustables aquí.
INTENTOS_MAX = (1, 10)
INTENTOS_VENTANA_DIAS = (1, 30)
PLAZO_DIAS = (0, 60)
RIESGO_PERDIDO_DIAS = (1, 365)
SEMAFORO_AMARILLO_HORAS = (1, 720)
PQR_PLAZO_HABILES = (1, 60)
PQR_RECURSO_PLAZO_HABILES = (1, 60)

# D-12 de 4.2 (ADR-036): las devoluciones se informan y no se facturan. La usan el validador y el formulario.
ESTADOS_FACTURABLES = tuple(e.value for e in EstadoOperativo if e != EstadoOperativo.DEVUELTO_REMITENTE)

# Hasta 15 dígitos significativos: las reglas viajan como número JSON y sus lectores (`json.loads`, luego
# `vencimientos._monto` vía `str`) pasan por float; con 15 dígitos o menos el viaje devuelve el mismo decimal.
_Dinero = Annotated[Decimal, Field(ge=0, max_digits=15)]


class Multa(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tipo: TipoMulta | None = None
    valor: _Dinero | None = None


class VentanaHoraria(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    desde: str = Field(pattern=_HHMM)
    hasta: str = Field(pattern=_HHMM)

    @model_validator(mode="after")
    def _rango(self) -> Self:
        if self.desde >= self.hasta:
            raise ValueError("desde debe ser anterior a hasta")
        return self


class ReglasContrato(BaseModel):
    """Reglas de un contrato (D-10, R02). Claves desconocidas y tipos laxos se rechazan."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    intentos_max: StrictInt = Field(3, ge=INTENTOS_MAX[0], le=INTENTOS_MAX[1])
    intentos_ventana_dias: StrictInt = Field(3, ge=INTENTOS_VENTANA_DIAS[0], le=INTENTOS_VENTANA_DIAS[1])
    plazo_dias: StrictInt | None = Field(3, ge=PLAZO_DIAS[0], le=PLAZO_DIAS[1])  # None = sin plazo
    plazo_habiles: StrictBool = False
    plazo_corte: Literal["fin_de_dia", "horas"] = "fin_de_dia"
    multa: Multa = Multa()
    riesgo_perdido_dias: StrictInt | None = Field(None, ge=RIESGO_PERDIDO_DIAS[0], le=RIESGO_PERDIDO_DIAS[1])
    semaforo_amarillo_horas: StrictInt = Field(
        24, ge=SEMAFORO_AMARILLO_HORAS[0], le=SEMAFORO_AMARILLO_HORAS[1]
    )
    pqr_plazo_habiles: StrictInt = Field(15, ge=PQR_PLAZO_HABILES[0], le=PQR_PLAZO_HABILES[1])
    pqr_recurso_plazo_habiles: StrictInt = Field(
        15, ge=PQR_RECURSO_PLAZO_HABILES[0], le=PQR_RECURSO_PLAZO_HABILES[1]
    )
    ventana_horaria: VentanaHoraria | None = None
    evidencias_requeridas: list[Literal["foto", "firma"]] = ["foto"]
    receptores_permitidos: list[str] = ["DESTINATARIO"]
    firma_delegada_permitida: StrictBool = False
    recaudo_permitido: StrictBool = False
    evento_facturable: str = EstadoOperativo.ENTREGADO.value
    flete_por_envio: _Dinero | None = None
    controles_calidad: dict[str, Any] | None = None

    @field_validator("evento_facturable")
    @classmethod
    def _estado_valido(cls, v: str) -> str:
        if v == EstadoOperativo.DEVUELTO_REMITENTE:
            raise ValueError("Las devoluciones se informan y no se facturan. Elige otro estado.")
        if v not in ESTADOS_FACTURABLES:
            raise ValueError(f"evento_facturable no admitido: {v!r}")
        return v

    @model_validator(mode="after")
    def _cruzados(self) -> Self:
        if self.plazo_habiles and self.plazo_corte == "horas":
            raise ValueError("plazo_habiles no aplica con plazo_corte 'horas'")
        if self.controles_calidad is not None:
            umbrales_efectivos({"controles_calidad": self.controles_calidad})  # una sola fuente (T-2.1-93)
        return self


class FormatoReporte(BaseModel):
    """Formato de reporte de la cuenta (R02); `{}` es válido y toma los valores por defecto."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plantilla: Literal["LUCG_ESTANDAR", "IMILE_CIERRE"] = "LUCG_ESTANDAR"
    envio_diario: StrictBool = False
    """D-07 de 4.2, ADR-036."""
