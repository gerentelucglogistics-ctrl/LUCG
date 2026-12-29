"""Corregir una tarifa mal digitada y los envíos que la usaron (D-09; ADR-040 §3, §6 a §8).

`ver_efecto` y `corregir` comparten `_calcular`: lo que se revisa es lo que se aplica. La huella cubre los
valores nuevos, la revisión y el cobro de cada envío antes y después; si al aplicar es otra, no se escribe
nada.

Un envío cambia si cambia lo que se le cobraría: su total o, devuelto completo, su devolución; un anulado no
se cobra. En los demás se actualizan los valores copiados de la tarifa, también con su historial. Un envío
`CONGELADO` no se toca. De `app.envios` solo se lee, sin bloquear.
"""

import uuid
from dataclasses import astuple, dataclass
from datetime import date
from typing import Any

from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.modules.envios.estados import TERMINALES, EstadoOperativo
from app.modules.recepcion.contenido import huella
from app.modules.tarifas import consulta, lotes, vigencia
from app.modules.tarifas.calculo import Destino, Valores
from app.modules.tarifas.errores import EfectoCambio, SinCambios, TarifaCambio, TarifaProgramada
from app.modules.tarifas.esquemas_correccion import EfectoCorreccionIn, EfectoCorreccionOut
from app.modules.tarifas.precios import CONGELADO

# Los de la tarifa guardada en el precio, nunca los que le tocarían hoy. «Devuelto» sale de los bultos, como
# en la lista de facturables: todos terminaron, alguno volvió y ninguno se entregó (D-20). El estado del envío
# no basta: con otro bulto siniestrado queda SINIESTRADO.
_ENVIOS = text(
    f"{lotes.SELECT_FILA}, p.base, p.kilos_incluidos, p.kilo_adicional, p.bulto_adicional,"  # noqa: S608 (constantes)
    " (select coalesce(bool_or(b.estado = 'DEVUELTO_REMITENTE')"
    "   and bool_and(b.estado::text = any(:sin_entrega)), false)"
    "   from app.bultos b where b.envio_id = e.id) as devuelto,"
    f" e.estado_operativo = 'ANULADO' as anulado, {CONGELADO} as congelado"
    " from app.precios_envio p join app.envios e on e.id = p.envio_id"
    " where p.tarifa_id = :t order by p.envio_id"
).bindparams(sin_entrega=[e.value for e in TERMINALES - {EstadoOperativo.ENTREGADO}])
# Los valores nuevos con la forma de `consulta._VALORES`, para compararlos con los actuales.
_NUEVOS = text(
    "select x.*, m.nombre as municipio, z.nombre as zona"
    " from unnest(cast(:municipios as text[]), cast(:zonas as uuid[]), cast(:bases as bigint[]),"
    "   cast(:incluidos as int[]), cast(:kilos as bigint[]), cast(:bultos as bigint[]),"
    "   cast(:devoluciones as bigint[])) as x(municipio_codigo, zona_id, base, kilos_incluidos,"
    "   kilo_adicional, bulto_adicional, devolucion)"
    " left join app.municipios m on m.codigo = x.municipio_codigo left join app.zonas z on z.id = x.zona_id"
)
_AVANZAR = text("update app.tarifas_cuenta set revision_actual = :n where id = :t")


@dataclass(frozen=True)
class _Envio:
    """Un envío de la tarifa: lo que tiene guardado y el precio que le tocaría."""

    cambio: lotes.Cambio
    previos: Valores | None  # nulo: SIN_DESTINO
    devuelto: bool
    anulado: bool
    congelado: bool

    @property
    def antes(self) -> int | None:
        """Lo que se cobraría hoy; nulo es sin precio, anulado o devolución que no se cobra."""
        if self.anulado:
            return None
        return self.cambio.fila.devolucion if self.devuelto else self.cambio.fila.total

    @property
    def despues(self) -> int | None:
        if self.anulado:
            return None
        if self.devuelto:
            return self._nuevos.devolucion if self._nuevos else None
        return self.cambio.total

    @property
    def _nuevos(self) -> Valores | None:
        return self.cambio.desglose.valores if self.cambio.desglose else None

    @property
    def cambia_el_cobro(self) -> bool:
        return self.antes != self.despues

    @property
    def se_escribe(self) -> bool:
        """El total o algún valor copiado es distinto. Si solo cambia de qué destino salió, no hay nada que
        contar en el historial."""
        distinto = (self.previos, self.cambio.fila.total) != (self._nuevos, self.cambio.total)
        return distinto and not self.congelado


@dataclass(frozen=True)
class _Calculo:
    tarifa: RowMapping
    destinos: list[Destino]
    envios: list[_Envio]
    efecto: EfectoCorreccionOut


def _envio(f: RowMapping, cambio: lotes.Cambio) -> _Envio:
    previos = None
    if f["base"] is not None:
        previos = Valores(
            f["base"], f["kilos_incluidos"], f["kilo_adicional"], f["bulto_adicional"], f["devolucion"]
        )
    return _Envio(cambio, previos, f["devuelto"], f["anulado"], f["congelado"])


def _envios(s: Session, tarifa_id: uuid.UUID, destinos: list[Destino]) -> list[_Envio]:
    filas = s.execute(_ENVIOS, {"t": tarifa_id}).mappings().all()
    cambios = lotes.calcular_filas(
        [
            lotes.Fila(
                f["envio_id"], f["municipio"], f["zona"], f["peso"], f["bultos"], f["total"], f["devolucion"]
            )
            for f in filas
        ],
        destinos,
    )
    return [_envio(f, c) for f, c in zip(filas, cambios, strict=True)]


def _con_nombres(s: Session, destinos: list[Destino]) -> list[RowMapping]:
    bases, incluidos, kilos, bultos, devoluciones = zip(*(astuple(d.valores) for d in destinos), strict=True)
    parametros = {
        "municipios": [d.municipio_codigo for d in destinos],
        "zonas": [d.zona_id for d in destinos],
        "bases": list(bases),
        "incluidos": list(incluidos),
        "kilos": list(kilos),
        "bultos": list(bultos),
        "devoluciones": list(devoluciones),
    }
    return list(s.execute(_NUEVOS, parametros).mappings())


def _huella(tarifa_id: uuid.UUID, revision: int, destinos: list[Destino], envios: list[_Envio]) -> str:
    """No depende del orden de las excepciones; los envíos ya vienen por id."""
    valores = [[d.municipio_codigo or "", str(d.zona_id or ""), *astuple(d.valores)] for d in destinos]
    contenido: dict[str, Any] = {
        "tarifa": tarifa_id,
        "revision": revision,
        "valores": sorted(valores, key=lambda v: (v[0], v[1])),
        "envios": [[e.cambio.fila.envio_id, e.antes, e.despues, e.congelado] for e in envios],
    }
    return huella(contenido)


def _calcular(
    s: Session,
    tarifa_id: uuid.UUID,
    valores: EfectoCorreccionIn,
    *,
    hoy: date,
    revision_vista: int | None = None,
) -> _Calculo:
    """El efecto de la corrección, sin escribir. Con `revision_vista`, exige que siga siendo la actual."""
    tarifa = vigencia.leer(s, tarifa_id)
    if tarifa["vigente_desde"] > hoy:
        raise TarifaProgramada()
    revision = tarifa["revision_actual"]
    if revision_vista is not None and revision != revision_vista:
        raise TarifaCambio()

    actuales = s.execute(consulta._VALORES, {"t": tarifa_id, "n": revision}).mappings().all()
    ya_estaban = {(f["municipio_codigo"], f["zona_id"]) for f in actuales}
    # Un destino que se desactivó después de crear la tarifa no impide corregirla.
    vigencia.validar_destinos(
        s, [e for e in valores.excepciones if (e.municipio_codigo, e.zona_id) not in ya_estaban]
    )
    destinos = vigencia.destinos_de(valores.valores, valores.excepciones)
    cambios = consulta._comparar(actuales, _con_nombres(s, destinos))
    if not cambios:
        raise SinCambios()

    envios = _envios(s, tarifa_id, destinos)
    distintos = [e for e in envios if e.cambia_el_cobro]
    cambian = [e for e in distintos if not e.congelado]
    efecto = EfectoCorreccionOut(
        envios=len(cambian),
        total_antes=sum(e.antes or 0 for e in cambian),
        total_despues=sum(e.despues or 0 for e in cambian),
        congelados=len(distintos) - len(cambian),
        cambios=cambios,
        huella=_huella(tarifa_id, revision, destinos, envios),
    )
    return _Calculo(tarifa, destinos, envios, efecto)


def ver_efecto(
    s: Session, tarifa_id: uuid.UUID, valores: EfectoCorreccionIn, *, hoy: date
) -> EfectoCorreccionOut:
    """Cuántos envíos cambian y cuánto suman antes y después. No escribe ni toma candados."""
    return _calcular(s, tarifa_id, valores, hoy=hoy).efecto


def corregir(
    s: Session,
    tarifa_id: uuid.UUID,
    valores: EfectoCorreccionIn,
    *,
    motivo: str,
    huella_vista: str,
    revision_vista: int,
    hoy: date,
    actor_id: uuid.UUID,
) -> uuid.UUID:
    """Aplica el efecto revisado: revisión CORREGIDA, precios con su historial y auditoría. No confirma.

    `TarifaCambio` si otra persona cambió la tarifa y `EfectoCambio` si el efecto ya no es el que se vio."""
    vigencia.excluir_de(s, tarifa_id)
    c = _calcular(s, tarifa_id, valores, hoy=hoy, revision_vista=revision_vista)
    if c.efecto.huella != huella_vista:
        raise EfectoCambio()

    numero = revision_vista + 1
    s.execute(_AVANZAR, {"n": numero, "t": tarifa_id})
    revision_id = vigencia.insertar_revision(
        s,
        tarifa_id,
        c.tarifa["cuenta_id"],
        c.destinos,
        numero=numero,
        tipo="CORREGIDA",
        motivo=motivo,
        envios_cambiados=c.efecto.envios,
        actor_id=actor_id,
    )
    lotes.escribir(
        s,
        [e.cambio for e in c.envios if e.se_escribe],
        causa="CORRECCION",
        motivo=motivo,
        revision_id=revision_id,
        actor_id=actor_id,
    )
    auditar(
        s,
        actor_id=actor_id,
        accion="TARIFA_CORREGIDA",
        objeto=vigencia.OBJETO_TARIFA,
        objeto_id=tarifa_id,
        antes={"revision": revision_vista, "total": c.efecto.total_antes},
        # `cambios` trae cada valor anterior con el nuevo.
        despues={
            "cuenta_id": c.tarifa["cuenta_id"],
            "revision": numero,
            "total": c.efecto.total_despues,
            **c.efecto.model_dump(mode="json", include={"envios", "congelados", "cambios"}),
        },
        motivo=motivo,
    )
    return tarifa_id
