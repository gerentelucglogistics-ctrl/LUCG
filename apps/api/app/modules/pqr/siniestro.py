"""Declarar un siniestro desde la PQR (D-03; ADR-037 §3).

Un evento SINIESTRO por bulto marcado, con lo que la cuenta cobró y el motivo como soporte; los escribe
`envios` (regla 3). La PQR no se cierra ni se calcula nada. El movimiento y la auditoría guardan los códigos
de los bultos, sin motivo ni valores. El id de cada evento sale de la PQR y el bulto: reintentar no carga dos
veces (T-4.3-25).
"""

import uuid
from datetime import date

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.modules.envios.errores import EventoSinPermiso
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.pqr import consulta, movimientos
from app.modules.pqr.errores import SiniestroNoAdmitido
from app.modules.pqr.esquemas import MOTIVOS_SINIESTRO, PqrOut, SiniestroPqrIn

#: Ids de los eventos: `uuid5(NAMESPACE_PQR, "<pqr>:<bulto>:siniestro")`.
NAMESPACE_PQR = uuid.uuid5(uuid.NAMESPACE_URL, "lucg/pqr")
_BLOQUEAR_ENVIO = text("select 1 from app.envios where id = :e for update")


def declarar(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    datos: SiniestroPqrIn,
    clave: str,
    *,
    hoy: date | None = None,
) -> PqrOut:
    """Declara el siniestro de los bultos marcados de un reclamo por pérdida o daño (403; 404; 409
    PQR_CERRADA, PQR_CAMBIADA o SINIESTRO_NO_ADMITIDO). O se declaran todos o ninguno."""
    if not consulta.puede_siniestrar(principal):
        raise EventoSinPermiso(TipoEvento.SINIESTRO)
    actor = uuid.UUID(principal.user_id)

    def _preparar(pqr: RowMapping, dia: date) -> movimientos.Cambio:
        movimientos.exigir_sin_cerrar(pqr)
        if pqr["motivo_reclamo"] not in MOTIVOS_SINIESTRO:
            raise SiniestroNoAdmitido()
        envio_id = pqr["envio_id"]
        # Antes de mirar los estados: desde aquí nadie cambia los bultos del envío.
        s.execute(_BLOQUEAR_ENVIO, {"e": envio_id})
        admiten = {b.id: b.codigo for b in consulta.bultos_siniestrables(s, envio_id)}
        if any(b.bulto_id not in admiten for b in datos.bultos):
            raise SiniestroNoAdmitido()
        for b in datos.bultos:
            registrado = registrar_evento(
                s,
                EventoNuevo(
                    id=uuid.uuid5(NAMESPACE_PQR, f"{pqr_id}:{b.bulto_id}:siniestro"),
                    envio_id=envio_id,
                    bulto_id=b.bulto_id,
                    tipo=TipoEvento.SINIESTRO,
                    actor_tipo=ActorTipo.USUARIO,
                    actor_id=actor,
                    # Sin notación científica.
                    payload={"valor_cobrado": format(b.valor_cobrado, "f"), "soporte": datos.motivo},
                ),
            )
            # Ya se declaró desde esta PQR y una corrección lo deshizo: el mismo id no escribiría nada.
            if registrado.duplicado:
                raise SiniestroNoAdmitido()
        codigos = sorted(admiten[b.bulto_id] for b in datos.bultos)
        return movimientos.Cambio(
            "SINIESTRO",
            "PQR_SINIESTRO",
            movimiento={"despues": {"bultos": codigos}},
            auditoria={"estado": pqr["estado"], "bultos": codigos},
        )

    return movimientos.escribir(s, principal, pqr_id, "pqr.siniestro", datos, clave, hoy, _preparar)
