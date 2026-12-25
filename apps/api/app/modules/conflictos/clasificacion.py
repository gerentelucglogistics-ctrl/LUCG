"""Clasificación de los motivos de rechazo de la cola (D-01, ADR-034 §1).

- `NEGOCIO`: el hecho de la calle ocurrió (el repartidor entregó, visitó o recibió) y el servidor lo rechazó
  porque el mundo cambió entre la descarga y la subida. Va a la bandeja: el coordinador decide.
- `TECNICO`: el ítem está mal formado, se reutilizó o el rol está mal configurado; no hay nada que el
  coordinador pueda aplicar. Va a Sentry.
- `NO_ALCANZABLE`: códigos de los mismos `errores.py` que ningún manejador de la cola produce (endpoints de
  la consola, importaciones, subida de evidencias, la propia bandeja). Se listan para que la guardia
  (`tests/conflictos/test_clasificacion.py`) obligue a clasificar todo código nuevo.

En ejecución, un código desconocido o no alcanzable se trata como NEGOCIO y además se reporta a Sentry (solo
el código): es más seguro un conflicto de más en la bandeja que perder un hecho de la calle (T-3.5-09).

No importa `sync.tipos` ni `sync.servicio` (ciclo): solo los `errores.py`, que dependen únicamente de
`app.core.errors`. Los códigos de `envios` y `hojas_ruta` no tienen constantes y van como literales.
"""

import sentry_sdk

from app.modules.conflictos.errores import (
    CONFLICTO_NO_ENCONTRADO,
    CONFLICTO_RESUELTO,
    NADA_QUE_APLICAR,
    NO_APLICABLE,
)
from app.modules.entregas.errores import (
    EVIDENCIA_REQUERIDA,
    FIRMA_DELEGADA_NO_PERMITIDA,
    RECAUDO_DISTINTO,
    RECAUDO_NO_PERMITIDO,
    RECAUDO_REQUERIDO,
    RECAUDO_YA_COBRADO,
    RECEPTOR_NO_PERMITIDO,
    YA_ENTREGADO,
)
from app.modules.novedades.errores import (
    CAUSA_INVALIDA,
    NO_AGOTADO,
    NO_REINTENTABLE,
    NOTA_REQUERIDA,
    SIN_NOVEDAD,
    YA_EN_BODEGA,
)
from app.modules.sync.errores import (
    BULTO_NO_ENCONTRADO,
    ITEM_REUTILIZADO,
    LO_TIENE_OTRO,
    NO_EN_TU_HOJA,
    PAYLOAD_INVALIDO,
    SIN_HOJA,
    TELEFONO_DESACTIVADO,
    TIPO_NO_ADMITIDO,
)

#: Rechazos de negocio: van a la bandeja del coordinador.
NEGOCIO: frozenset[str] = frozenset(
    {
        # La hoja o la custodia cambiaron mientras el teléfono estaba sin red (D-01).
        SIN_HOJA,
        NO_EN_TU_HOJA,
        LO_TIENE_OTRO,
        TELEFONO_DESACTIVADO,
        "HOJA_INVALIDA",
        "HOJA_DE_OTRO_REPARTIDOR",
        "HOJA_CERRADA",
        # El repartidor salió sin que bodega registrara la salida (Pregunta abierta 3).
        "HOJA_SIN_SALIDA",
        "NO_LO_TIENES",
        # El repartidor quedó inactivo: hecho real de la calle.
        "CUSTODIO_INVALIDO",
        # El bulto cambió de estado entre la descarga y la subida (Pregunta abierta 3).
        "TRANSICION_INVALIDA",
        YA_ENTREGADO,
        YA_EN_BODEGA,
        # La entrega ocurrió: el contrato cambió o la app vieja no lo validó; el coordinador decide.
        RECEPTOR_NO_PERMITIDO,
        FIRMA_DELEGADA_NO_PERMITIDA,
        EVIDENCIA_REQUERIDA,
        RECAUDO_REQUERIDO,
        RECAUDO_DISTINTO,
        RECAUDO_YA_COBRADO,
        RECAUDO_NO_PERMITIDO,
        # La visita ocurrió (criterio de D-01).
        CAUSA_INVALIDA,
        NOTA_REQUERIDA,
        # La novedad queda y el reprogramado no: el coordinador debe saber la fecha acordada.
        "FECHA_ACORDADA_INVALIDA",
        "FECHA_FUERA_DE_VENTANA",
        # Entrega real rechazada por configuración: va a la bandeja y además a Sentry (`AVISAR_A_SENTRY`).
        "REGLAS_CONTRATO_INVALIDAS",
    }
)

#: Rechazos de negocio que además señalan una configuración rota: se reportan a Sentry (solo el código).
AVISAR_A_SENTRY: frozenset[str] = frozenset({"REGLAS_CONTRATO_INVALIDAS"})

#: Rechazos técnicos: van a Sentry, nunca a la bandeja.
TECNICO: frozenset[str] = frozenset(
    {
        # Ítem mal formado o reutilizado con otro contenido (D-01).
        TIPO_NO_ADMITIDO,
        PAYLOAD_INVALIDO,
        ITEM_REUTILIZADO,
        # Rol mal configurado: el coordinador no lo arregla en la bandeja.
        "EVENTO_SIN_PERMISO",
        "CORRECCION_SIN_PERMISO",
        # Sin envío o bulto no hay `cuenta_id` ni nada que aplicar.
        BULTO_NO_ENCONTRADO,
    }
)

#: Códigos que ningún manejador de la cola produce; se listan para que la guardia no falle.
NO_ALCANZABLE: frozenset[str] = frozenset(
    {
        # envios: los produce ASIGNADO, la consola, las importaciones o las correcciones, no la cola.
        "EN_PODER_REPARTIDOR",
        "INTENTOS_AGOTADOS",
        "POR_DEVOLVER",
        "ZONA_INVALIDA",
        "ZONA_DISTINTA",
        "ZONA_REQUERIDA",
        "DIFERENCIA_SIN_CONFIRMAR",
        "MOTIVO_INVALIDO",
        "CODIGO_DE_OTRO_ENVIO",
        "CUENTA_INACTIVA",
        "CORRECCION_INVALIDA",
        "ENVIO_NO_ENCONTRADO",
        "REFERENCIA_INVALIDA",
        "REFERENCIA_NO_ENCONTRADA",
        "EXPORTACION_DEMASIADO_GRANDE",
        "CADENA_NO_DERIVABLE",
        # La cola lo traduce a ITEM_REUTILIZADO.
        "EVENTO_ID_REUTILIZADO",
        # entregas: subida HTTP de evidencias, fuera de la cola de eventos.
        "EVIDENCIA_NO_DECLARADA",
        "EVIDENCIA_DE_OTRO",
        "EVIDENCIA_DISTINTA",
        "EVIDENCIA_INVALIDA",
        "EVIDENCIA_DEMASIADO_GRANDE",
        # novedades: decisiones del coordinador en la consola (D-15 de 3.4).
        NO_REINTENTABLE,
        SIN_NOVEDAD,
        NO_AGOTADO,
        # hojas_ruta: endpoints de la consola y de bodega; la transferencia exige red (no entra por la cola).
        "HOJA_NO_ENCONTRADA",
        "HOJA_YA_EXISTE",
        "FECHA_INVALIDA",
        "REPARTIDOR_SIN_USUARIO",
        "SIN_VEHICULO_POR_DEFECTO",
        "VEHICULO_NO_APTO",
        "HOJA_NO_ABIERTA",
        "SALIDA_YA_REGISTRADA",
        "SALIDA_SIN_BULTOS",
        "YA_ASIGNADO",
        "NO_TRANSFERIBLE",
        "SIN_HOJA_HOY",
        "FECHA_Y_SIN_CERRAR",
        "NO_ES_DE_ESTA_HOJA",
        "HOJA_NO_EN_CURSO",
        "CIERRE_CON_PENDIENTES",
        "KM_REGRESO_INVALIDO",
        # conflictos: errores de la propia bandeja.
        CONFLICTO_NO_ENCONTRADO,
        CONFLICTO_RESUELTO,
        NO_APLICABLE,
        NADA_QUE_APLICAR,
    }
)


def es_de_negocio(codigo: str) -> bool:
    """True si el rechazo va a la bandeja.

    Desconocido o no alcanzable: True y aviso a Sentry con solo el código (nunca payload ni ids, T-3.5-08).
    """
    if codigo in TECNICO:
        return False
    if codigo in NEGOCIO:
        if codigo in AVISAR_A_SENTRY:
            sentry_sdk.capture_message(
                f"conflictos: rechazo de negocio por configuración {codigo}", level="warning"
            )
        return True
    sentry_sdk.capture_message(f"conflictos: código sin clasificar {codigo}", level="warning")
    return True
