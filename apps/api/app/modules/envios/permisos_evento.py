"""Permiso de negocio que exige cada tipo de evento de actor USUARIO (fase 2.2, D-06..D-09; ADR-020).

`registrar_evento` revisa el permiso del actor además de la matriz de estados (D-06). Los eventos de actor
CONECTOR y SISTEMA no pasan por aquí: no tienen roles. Los códigos son los de `app.core.permisos.PERMISOS`;
`docs/dominio/permisos.md` documenta este mapa y `tests/envios/test_permisos_evento.py` exige paridad.
"""

from collections.abc import Mapping
from types import MappingProxyType

from app.modules.envios.estados import TipoEvento

_T = TipoEvento

PERMISO_EVENTO: Mapping[TipoEvento, str] = MappingProxyType(
    {
        _T.ENVIO_CREADO: "envios.crear",
        _T.RELACION_IMPORTADA: "envios.crear",
        _T.RECEPCION_ESCANEO: "envios.recibir",
        _T.RECEPCION_CERRADA: "envios.recibir",
        _T.DIFERENCIA_RECEPCION: "envios.recibir",
        _T.CLASIFICADO: "envios.clasificar",
        _T.BLOQUEADO: "envios.bloquear",
        _T.DESBLOQUEADO: "envios.desbloquear",
        _T.ASIGNADO: "envios.asignar",
        _T.DESASIGNADO: "envios.asignar",
        _T.CUSTODIA_REPARTIDOR: "envios.custodia_repartidor",
        _T.RUTA_INICIADA: "envios.ruta",
        _T.INTENTO_EXITOSO: "envios.intentos",
        _T.INTENTO_PARCIAL: "envios.intentos",
        _T.INTENTO_FALLIDO: "envios.intentos",
        _T.NOVEDAD_DECISION: "envios.decidir_novedad",
        _T.REPROGRAMADO: "envios.reprogramar",
        _T.TRANSFERENCIA: "envios.custodia_repartidor",
        _T.RETORNO_BODEGA: "envios.retornar",
        _T.FALTANTE: "envios.faltante",
        _T.LOTE_DEVOLUCION: "envios.devolver",
        _T.DEVUELTO: "envios.confirmar_devolucion",
        _T.ENTREGA_TRANSPORTADOR_TERCERO: "envios.transportador_tercero",
        _T.SINIESTRO: "envios.siniestro",
        _T.ANULADO: "envios.anular",
        _T.RECAUDO_COBRADO: "recaudo.cobrar",
        _T.RECAUDO_LEGALIZADO: "recaudo.legalizar",
        _T.RECAUDO_GIRADO: "recaudo.girar",
        _T.CORRECCION: "envios.corregir",
    }
)


def permiso_de_evento(tipo: TipoEvento) -> str:
    """Código de permiso del tipo de evento. `KeyError` si el tipo es solo de CONECTOR o SISTEMA."""
    return PERMISO_EVENTO[tipo]
