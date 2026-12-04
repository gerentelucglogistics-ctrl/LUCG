"""registrar_evento: único escritor de eventos y de la proyección (regla 3). Esqueleto del RED."""

from sqlalchemy.orm import Session

from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo, EventoRegistrado


def registrar_evento(
    s: Session, ev: EventoNuevo, *, envio_nuevo: DatosEnvioNuevo | None = None
) -> EventoRegistrado:
    raise NotImplementedError
