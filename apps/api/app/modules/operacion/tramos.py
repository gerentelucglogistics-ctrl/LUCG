"""Quién tuvo cada bulto, cuándo y cómo terminó (R53; D-10, D-11, D-12 de 4.3; ADR-037 §10).

Funciones puras sobre `envios.pasos`: sin reglas de estado propias, solo `antes` y `despues` de cada paso. No
cuentan los pasos en conflicto. Las personas salen siempre como `repartidores.id`; None = sin identificar.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
from enum import StrEnum
from typing import Any

from app.modules.envios.derivacion import es_entrega_de_conflicto
from app.modules.envios.estados import EstadoOperativo, TipoCustodia, TipoEvento
from app.modules.envios.pasos import Paso
from app.modules.envios.plazos import BOGOTA
from app.modules.operacion.lectura import EnvioIndicadores, Identidades

#: Origen de una novedad sin causa o con una causa que no está en el catálogo: nunca desaparece.
ORIGEN_OTRO = "OTRO"

#: Estados en los que el bulto sigue con quien lo recibió.
_EN_MANOS = frozenset(
    {
        EstadoOperativo.EN_PODER_REPARTIDOR,
        EstadoOperativo.EN_RUTA,
        EstadoOperativo.CON_NOVEDAD,
        EstadoOperativo.REPROGRAMADO,
        EstadoOperativo.ENTREGADO_PARCIAL,
    }
)
_INTENTOS = frozenset({TipoEvento.INTENTO_EXITOSO, TipoEvento.INTENTO_FALLIDO})


class Cierre(StrEnum):
    """Cómo terminó un tramo. ANULADO = lo transfirió (D-12): no es una recepción, pero sí lo tuvo."""

    ENTREGA = "ENTREGA"
    SIN_ENTREGA = "SIN_ENTREGA"
    ANULADO = "ANULADO"


@dataclass(frozen=True)
class Tramo:
    """El tiempo que una persona tuvo un bulto; `cerrado_en` y `cierre` None = todavía lo tiene."""

    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    repartidor_id: uuid.UUID | None
    recibido_en: datetime
    dia: date
    cerrado_en: datetime | None = None
    cierre: Cierre | None = None
    intentos: int = 0
    origenes: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Entrega:
    """La entrega vigente de un bulto. `con_hoja` False solo en la de IMILE sin tramo (D-11).

    `propia_en`: la hora con la que se registró en la app, sin adelantar; None si no se hizo en la app.
    """

    bulto_id: uuid.UUID
    envio_id: uuid.UUID
    repartidor_id: uuid.UUID | None
    hecho_en: datetime
    con_hoja: bool
    propia_en: datetime | None = None


class _Libro:
    """Los tramos y entregas de un envío mientras se recorren sus pasos."""

    def __init__(self, envio: EnvioIndicadores, identidades: Identidades) -> None:
        self.envio = envio
        self.identidades = identidades
        self.tramos: list[Tramo] = []
        self.hojas: list[str | None] = []  # la hoja de cada tramo
        self.abierto: dict[uuid.UUID, int] = {}  # bulto → índice en `tramos`
        self.entregado: dict[uuid.UUID, int] = {}  # bulto → tramo que cerró la entrega
        self.entregas: dict[uuid.UUID, Entrega] = {}
        #: Antes de la entrega: el tramo abierto y los del bulto, que ella puede recuperar, anular o cerrar.
        self.antes: dict[uuid.UUID, tuple[int | None, dict[int, Tramo]]] = {}

    def cerrar(self, i: int, hora: datetime, cierre: Cierre) -> None:
        self.tramos[i] = replace(self.tramos[i], cerrado_en=hora, cierre=cierre)

    def abrir(self, bulto: uuid.UUID, custodio: uuid.UUID | None, p: Paso, cierre_previo: Cierre) -> None:
        if (i := self.abierto.get(bulto)) is not None:
            self.cerrar(i, p.hecho_en, cierre_previo)
        self.abierto[bulto] = len(self.tramos)
        self.tramos.append(
            Tramo(
                bulto,
                self.envio.envio_id,
                None if custodio is None else self.identidades.repartidor_de_usuario.get(custodio),
                p.hecho_en,
                p.hecho_en.astimezone(BOGOTA).date(),
            )
        )
        self.hojas.append(p.evento.payload.get("hoja_ruta_id"))

    def intento(self, bulto: uuid.UUID, p: Paso) -> None:
        if (i := self.abierto.get(bulto)) is None:
            return
        tramo = replace(self.tramos[i], intentos=self.tramos[i].intentos + 1)
        if p.evento.tipo is TipoEvento.INTENTO_FALLIDO:
            causa = p.evento.payload.get("causa")
            origen = self.identidades.origen_de_causa.get(str(causa), ORIGEN_OTRO)
            tramo = replace(tramo, origenes=tramo.origenes | {origen})
        self.tramos[i] = tramo

    def _de_quien_reporto(
        self, bulto: uuid.UUID, payload: Mapping[str, Any]
    ) -> tuple[uuid.UUID | None, int | None]:
        """La entrega de un conflicto es de quien la reportó, no de quien la aplica: la persona y su tramo."""
        if hoja := payload.get("hoja_ruta_id"):
            quien = self.identidades.repartidor_de_hoja.get(uuid.UUID(hoja))
            suyos = [
                j
                for j, t in enumerate(self.tramos)
                if t.bulto_id == bulto and self.hojas[j] == hoja and t.cierre is not Cierre.ANULADO
            ]
        else:  # el bulto ya no estaba en una hoja suya: también si la transferencia anuló su tramo
            quien = self.identidades.repartidor_de_conflicto.get(uuid.UUID(payload["conflicto_id"]))
            suyos = [
                j
                for j, t in enumerate(self.tramos)
                if t.bulto_id == bulto and quien is not None and t.repartidor_id == quien
            ]
        return quien, suyos[-1] if suyos else None

    def entregar(self, bulto: uuid.UUID, p: Paso) -> None:
        e = p.evento
        suyos = {j: t for j, t in enumerate(self.tramos) if t.bulto_id == bulto}
        self.antes[bulto] = (self.abierto.get(bulto), suyos)
        i = self.abierto.pop(bulto, None)
        con_hoja = True
        quien: uuid.UUID | None = None
        if i is None and e.tipo is TipoEvento.IMILE_ENTREGA:
            # Archivo cargado con el tramo ya cerrado: es de quien tenía el bulto a la hora de la entrega.
            vigentes = [t for t in self.tramos if t.cierre is not Cierre.ANULADO]
            if (tramo := quien_lo_tenia(vigentes, bulto, p.hecho_en)) is not None:
                i = self.tramos.index(tramo)
        if es_entrega_de_conflicto(e.tipo, e.payload):
            quien, j = self._de_quien_reporto(bulto, e.payload)
            if i is not None and i != j:  # otro lo recibió y no fue quien lo entregó
                # Si lo recibió desde la hora de la entrega, no pudo tenerlo: no es una recepción.
                ajeno = self.tramos[i].recibido_en >= p.hecho_en
                self.cerrar(i, p.hecho_en, Cierre.ANULADO if ajeno else Cierre.SIN_ENTREGA)
            i = j
        elif i is not None:
            quien = self.tramos[i].repartidor_id
        elif e.tipo is TipoEvento.IMILE_ENTREGA:
            con_hoja = False
            da = e.payload.get("da_normalizado")
            quien = self.identidades.repartidor_de_da.get((self.envio.cuenta_id, str(da)))
        elif e.tipo is TipoEvento.INTENTO_EXITOSO and e.actor_id is not None:
            quien = self.identidades.repartidor_de_usuario.get(e.actor_id)
        if i is not None:
            self.cerrar(i, p.hecho_en, Cierre.ENTREGA)
            self.entregado[bulto] = i
        en_la_app = e.tipo is TipoEvento.INTENTO_EXITOSO or es_entrega_de_conflicto(e.tipo, e.payload)
        propia_en = p.hecho_en if en_la_app else None
        self.entregas[bulto] = Entrega(bulto, self.envio.envio_id, quien, p.hecho_en, con_hoja, propia_en)

    def adelantar(self, bulto: uuid.UUID, hora: datetime) -> None:
        """IMILE confirma una entrega hecha en la app: vale la menor de las dos horas, como en el detalle del
        envío y el tablero."""
        entrega = self.entregas.get(bulto)
        if entrega is None or entrega.hecho_en <= hora:
            return
        self.entregas[bulto] = replace(entrega, hecho_en=hora)
        if (i := self.entregado.get(bulto)) is not None:
            self.cerrar(i, hora, Cierre.ENTREGA)

    def deshacer(self, bulto: uuid.UUID, estado: EstadoOperativo | None, hora: datetime) -> None:
        """Deja los tramos como antes de la entrega. Si el bulto sigue en manos, reabre el que estaba abierto
        y, sin él, el de la entrega; si no, el abierto cierra sin entrega."""
        entrega = self.entregas.pop(bulto, None)
        if (previo := self.antes.pop(bulto, None)) is None:
            return
        abierto, tramos = previo
        for j, tramo in tramos.items():
            self.tramos[j] = tramo
        self.abierto.pop(bulto, None)
        cerrado = self.entregado.pop(bulto, None)
        if estado in _EN_MANOS:
            if (i := cerrado if abierto is None else abierto) is not None:
                self.tramos[i] = replace(self.tramos[i], cerrado_en=None, cierre=None)
                self.abierto[bulto] = i
        elif abierto is not None:
            # El que cerró la propia entrega lo tuvo hasta esa hora; otro, hasta la corrección.
            fin = entrega.hecho_en if entrega is not None and abierto == cerrado else hora
            self.cerrar(abierto, fin, Cierre.SIN_ENTREGA)


def tramos_y_entregas(
    envio: EnvioIndicadores, identidades: Identidades
) -> tuple[tuple[Tramo, ...], tuple[Entrega, ...]]:
    """Los tramos, en el orden de los pasos, y las entregas vigentes de los bultos de un envío."""
    libro = _Libro(envio, identidades)
    for p in envio.pasos:
        if p.conflicto:
            continue
        tipo = p.evento.tipo
        antes = {b.id: b.estado for b in p.antes.bultos}
        for b in p.despues.bultos:
            if b.id not in p.afectados:
                continue
            if tipo is TipoEvento.CUSTODIA_REPARTIDOR and p.evento.payload.get("hoja_ruta_id"):
                libro.abrir(b.id, b.custodia_id, p, Cierre.SIN_ENTREGA)
                continue
            if tipo is TipoEvento.TRANSFERENCIA and b.custodia_tipo is TipoCustodia.REPARTIDOR:
                libro.abrir(b.id, b.custodia_id, p, Cierre.ANULADO)
                continue
            if tipo in _INTENTOS:
                libro.intento(b.id, p)
            previo = antes[b.id]
            if b.estado is EstadoOperativo.ENTREGADO:
                if previo is not EstadoOperativo.ENTREGADO:
                    libro.entregar(b.id, p)
                elif tipo is TipoEvento.IMILE_ENTREGA:
                    libro.adelantar(b.id, p.hecho_en)
            elif previo is EstadoOperativo.ENTREGADO:
                libro.deshacer(b.id, b.estado, p.hecho_en)
            elif b.estado not in _EN_MANOS and (i := libro.abierto.pop(b.id, None)) is not None:
                libro.cerrar(i, p.hecho_en, Cierre.SIN_ENTREGA)
    return tuple(libro.tramos), tuple(libro.entregas.values())


def quien_lo_tenia(tramos: Sequence[Tramo], bulto_id: uuid.UUID, instante: datetime) -> Tramo | None:
    """El tramo que cubría `instante`, también si después se transfirió; None = nadie lo tenía."""
    return next(
        (
            t
            for t in reversed(tramos)
            if t.bulto_id == bulto_id
            and t.recibido_en <= instante
            and (t.cerrado_en is None or instante < t.cerrado_en)
        ),
        None,
    )
