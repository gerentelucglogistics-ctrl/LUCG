"""Reverso de cargos activos y regeneración con versión + 1 (fase 1.4; D-05, D-14, D-17).

Solo se llama desde servicios invocados con el principal de un coordinador o superadministrador; el job y los
CLI no pueden registrar CORRECCION (Pitfall 1, ADR-016). El reverso es una CORRECCION de un usuario que
registra `envios.cargos`; aquí se arma el payload y la fila de `app.cargos`.

Los reversos y los cargos nuevos de una entrega cuyo periodo está cerrado van al primer periodo abierto con su
fecha real de entrega; las filas del periodo cerrado no cambian.

El cargo nuevo sale solo si el generador también lo crearía hoy: la entrega sigue sin conflicto, es la última
de su envío y el envío está en ENTREGADO (ADR-016 punto 4), leído de `envios.consulta` bajo los bloqueos.
"""

import uuid
from collections.abc import Sequence

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.modules.envios.cargos import registrar_reverso_cargo
from app.modules.envios.consulta import EntregaParaCargo, entregas_para_cargos
from app.modules.liquidacion import calculo
from app.modules.liquidacion.calculo import Tarifa
from app.modules.liquidacion.cargos_servicio import (
    ENTREGADO,
    CargoActivo,
    asegurar_periodo,
    crear_cargo,
    insertar_fila_cargo,
    periodos_cerrados,
    tomar_bloqueos,
)

_TARIFAS_DE = text(
    "select id, repartidor_id, valor, vigente_desde, vigente_hasta, municipio_codigo"
    " from app.tarifas_repartidor where repartidor_id = :r"
)


def tarifas_de(s: Session, repartidor_id: uuid.UUID) -> list[Tarifa]:
    """Todas las tarifas del repartidor, tal como están en la base."""
    return [Tarifa(**dict(f)) for f in s.execute(_TARIFAS_DE, {"r": repartidor_id}).mappings()]


def entrega_de_cargo(c: CargoActivo) -> EntregaParaCargo:
    """La entrega que originó el cargo, armada desde el propio cargo (hora y municipio guardados), solo para
    la fila del reverso: refleja el cargo tal como fue. El estado y `ultima` no se usan ahí."""
    return EntregaParaCargo(
        evento_id=c.evento_entrega_id,
        envio_id=c.envio_id,
        cuenta_id=c.cuenta_id,
        hora=c.hora_entrega,
        da_normalizado=None,
        municipio_codigo=c.municipio_codigo,
        estado_operativo="",
        ultima=False,
    )


def _payload_reverso(c: CargoActivo, periodo: str) -> dict[str, object]:
    unitario = f"{c.valor_unitario:.2f}"
    return {
        "concepto": c.concepto,
        "repartidor_id": None if c.repartidor_id is None else str(c.repartidor_id),
        "tarifa_id": None if c.tarifa_id is None else str(c.tarifa_id),
        "evento_entrega_id": str(c.evento_entrega_id),
        "valor_unitario": unitario,
        "cantidad": -1,
        "valor": f"-{unitario}",
        "fecha_entrega": c.fecha_entrega.isoformat(),
        "semana_iso": c.semana_iso,
        "periodo": periodo,
        "periodo_entrega": c.periodo_entrega,
        "version": c.version,
        "revierte_cargo_id": str(c.id),
    }


def revertir_y_regenerar(
    s: Session,
    *,
    cuenta_id: uuid.UUID,
    cargos: Sequence[CargoActivo],
    repartidor_nuevo: uuid.UUID | None,
    actor_id: uuid.UUID,
    motivo: str,
) -> tuple[int, int]:
    """Reversa cada cargo activo y, si hay repartidor con tarifa vigente y la entrega sigue pagable (sin
    conflicto, última de su envío y el envío en ENTREGADO), crea el cargo nuevo (versión + 1).

    Devuelve (reversos, cargos nuevos). Toma los bloqueos de la cuenta antes de leer los periodos cerrados;
    no hace commit.
    """
    tomar_bloqueos(s, cuenta_id)
    cerrados = periodos_cerrados(s)
    tarifas = [] if repartidor_nuevo is None else tarifas_de(s, repartidor_nuevo)
    pagables = (
        {}
        if repartidor_nuevo is None
        else {
            e.evento_id: e
            for e in entregas_para_cargos(s, cuenta_id, evento_ids=[c.evento_entrega_id for c in cargos])
            if e.ultima and e.estado_operativo == ENTREGADO
        }
    )
    reversos = nuevos = 0
    for c in sorted(cargos, key=lambda x: x.id.int):
        periodo = calculo.periodo_destino(c.periodo, cerrados)
        asegurar_periodo(s, periodo)
        reverso_id = calculo.id_reverso(c.id)
        registrar_reverso_cargo(
            s,
            reverso_id=reverso_id,
            envio_id=c.envio_id,
            cargo_id=c.id,
            actor_id=actor_id,
            motivo=motivo,
            cargo=_payload_reverso(c, periodo),
        )
        insertar_fila_cargo(
            s,
            id=reverso_id,
            entrega=entrega_de_cargo(c),
            repartidor_id=c.repartidor_id,
            tarifa_id=c.tarifa_id,
            cantidad=-1,
            valor_unitario=c.valor_unitario,
            periodo=periodo,
            version=c.version,
            revierte_cargo_id=c.id,
            motivo=motivo,
        )
        reversos += 1
        entrega = pagables.get(c.evento_entrega_id)
        if repartidor_nuevo is None or entrega is None:
            continue
        tarifa = calculo.tarifa_vigente(tarifas, repartidor_nuevo, c.fecha_entrega, entrega.municipio_codigo)
        if tarifa is not None:
            crear_cargo(s, entrega, repartidor_nuevo, tarifa, cerrados)
            nuevos += 1
    return reversos, nuevos
