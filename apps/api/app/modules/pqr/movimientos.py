"""Escrituras de una PQR ya registrada: nota, responsable, corrección, respuesta y reapertura (D-03 a D-05).

Cada una bloquea la fila, sube `version` y agrega su movimiento: el historial es de solo inserción y lo de
antes queda en él. La versión se comprueba dentro de la idempotencia, para que un reenvío reciba la ficha y no
PQR_CAMBIADA. La auditoría guarda ids, códigos y fechas, nunca texto, motivo ni valor. Quien llama confirma
la transacción; `responder` además exige una sesión sin transacción de la ruta.
"""

import json
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import RowMapping, text
from sqlalchemy.orm import Session

from app.core import storage
from app.core.adjuntos import bucket
from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente_sin_datos, ya_guardada
from app.modules.envios.festivos import sumar_habiles
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.pqr import adjuntos, consulta, plazos, servicio
from app.modules.pqr.errores import (
    ArchivoNoEncontrado,
    FechaAnterior,
    FechaFutura,
    PqrCambiada,
    PqrCerrada,
    PqrConSiniestro,
    PqrNoCerrada,
    PqrNoEncontrada,
)
from app.modules.pqr.esquemas import (
    MOTIVOS_SINIESTRO,
    CorreccionIn,
    NotaIn,
    PqrOut,
    ReaperturaIn,
    ResponsableIn,
    RespuestaIn,
    TipoMovimiento,
)

_BLOQUEAR = text(
    "select estado, version, clase, motivo_reclamo, valor_declarado, cuenta_id, envio_id, recibida_en,"
    " inicio_plazo, plazo_habiles, vence_en, responsable_id, cerrada_en"
    " from app.pqr where id = :id for update"
)
_ACTUALIZAR = text(
    "update app.pqr set estado = :estado, version = version + 1, clase = :clase,"
    " motivo_reclamo = :motivo_reclamo, valor_declarado = :valor_declarado, cuenta_id = :cuenta_id,"
    " envio_id = :envio_id, recibida_en = :recibida_en, inicio_plazo = :inicio_plazo,"
    " plazo_habiles = :plazo_habiles, vence_en = :vence_en, responsable_id = :responsable_id,"
    " cerrada_en = :cerrada_en where id = :id"
)
_INSERTAR = text(
    "insert into app.pqr_movimientos (pqr_id, cuenta_id, tipo, texto, motivo, fecha, canal, vence_en, antes,"
    " despues, archivo_ruta, archivo_sha256, archivo_mime, actor_id) values (:pqr_id, :cuenta_id, :tipo,"
    " :texto, :motivo, :fecha, :canal, :vence_en, cast(:antes as jsonb), cast(:despues as jsonb),"
    " :archivo_ruta, :archivo_sha256, :archivo_mime, :actor_id)"
)
_CON_SINIESTRO = text(
    "select exists (select 1 from app.pqr_movimientos where pqr_id = :p and tipo = 'SINIESTRO')"
)
_ULTIMA_RESPUESTA = text(
    "select max(fecha) from app.pqr_movimientos where pqr_id = :p and tipo = 'RESPUESTA'"
)
#: Ámbito de idempotencia de la respuesta.
_RESPUESTA = "pqr.respuesta"
#: Lo que una corrección guarda en `antes` y `despues`; el valor declarado no va a la auditoría.
_CORREGIBLES = (
    "clase",
    "motivo_reclamo",
    "valor_declarado",
    "cuenta_id",
    "envio_id",
    "recibida_en",
    "inicio_plazo",
    "vence_en",
)


@dataclass(frozen=True)
class Cambio:
    """Lo que una escritura deja: columnas nuevas de la PQR, su movimiento y su auditoría."""

    tipo: TipoMovimiento
    accion: str
    pqr: Mapping[str, Any] = field(default_factory=dict)
    movimiento: Mapping[str, Any] = field(default_factory=dict)
    auditoria_antes: Mapping[str, Any] | None = None
    auditoria: Mapping[str, Any] = field(default_factory=dict)


def anotar(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    datos: NotaIn,
    clave: str,
    *,
    hoy: date | None = None,
) -> PqrOut:
    """Agrega una nota a la investigación (404; 409 PQR_CERRADA). No cambia el plazo."""

    def _preparar(pqr: RowMapping, dia: date) -> Cambio:
        exigir_sin_cerrar(pqr)
        return Cambio(
            "NOTA", "PQR_NOTA", movimiento={"texto": datos.texto}, auditoria={"estado": pqr["estado"]}
        )

    return escribir(s, principal, pqr_id, "pqr.nota", datos, clave, hoy, _preparar)


def cambiar_responsable(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    datos: ResponsableIn,
    clave: str,
    *,
    hoy: date | None = None,
) -> PqrOut:
    """Cambia quién responde (404; 409 PQR_CERRADA o PQR_CAMBIADA; 422 RESPONSABLE_INVALIDO)."""

    def _preparar(pqr: RowMapping, dia: date) -> Cambio:
        exigir_sin_cerrar(pqr)
        servicio.validar_responsable(s, datos.responsable_id)
        antes = {"responsable_id": pqr["responsable_id"]}
        despues = {"responsable_id": datos.responsable_id}
        return Cambio(
            "RESPONSABLE",
            "PQR_RESPONSABLE",
            pqr=despues,
            movimiento={"antes": antes, "despues": despues},
            auditoria_antes=antes,
            auditoria=despues,
        )

    return escribir(s, principal, pqr_id, "pqr.responsable", datos, clave, hoy, _preparar)


def corregir(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    datos: CorreccionIn,
    clave: str,
    *,
    hoy: date | None = None,
) -> PqrOut:
    """Corrige clase, motivo, valor, envío o cuenta y fecha de una PQR sin cerrar (404; 409 PQR_CERRADA o
    PQR_CAMBIADA; 422 RECLAMO_SIN_ENVIO, ENVIO_INVALIDO, CUENTA_INVALIDA, FECHA_FUTURA o FECHA_ANTERIOR).

    Con un siniestro declarado no cambia de envío ni deja de ser por pérdida o daño (409
    PQR_CON_SINIESTRO)."""

    def _preparar(pqr: RowMapping, dia: date) -> Cambio:
        exigir_sin_cerrar(pqr)
        # Solo un reclamo lleva motivo: con mirar el motivo basta para la clase.
        cambia = datos.envio_id != pqr["envio_id"] or datos.motivo_reclamo not in MOTIVOS_SINIESTRO
        if cambia and s.execute(_CON_SINIESTRO, {"p": pqr_id}).scalar_one():
            raise PqrConSiniestro()
        nuevo = _corregida(s, pqr_id, pqr, datos, dia)
        antes = {c: pqr[c] for c in _CORREGIBLES}
        despues = {c: nuevo[c] for c in _CORREGIBLES}
        return Cambio(
            "CORRECCION",
            "PQR_CORREGIDA",
            pqr=nuevo,
            movimiento={"motivo": datos.motivo, "antes": antes, "despues": despues},
            auditoria_antes=_sin_valor(antes),
            auditoria=_sin_valor(despues),
        )

    return escribir(s, principal, pqr_id, "pqr.correccion", datos, clave, hoy, _preparar)


def responder(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    datos: RespuestaIn,
    clave: str,
    *,
    hoy: date | None = None,
) -> PqrOut:
    """Registra la respuesta y con ella cierra la PQR (404; 409 PQR_CERRADA o PQR_CAMBIADA; 422
    ARCHIVO_NO_ENCONTRADO, FECHA_FUTURA o FECHA_ANTERIOR). La plataforma no envía nada (D-04).

    Con adjunto cierra su transacción antes de hablar con Storage, que puede tardar."""
    ruta = None
    if datos.archivo_sha256 is not None and datos.archivo_mime is not None:
        # La ruta lleva el id de la PQR: un archivo subido para otra no está.
        ruta = adjuntos.ruta(pqr_id, datos.archivo_sha256, datos.archivo_mime)
        consulta.exigir_existente(s, principal, pqr_id)  # sin la PQR es un 404, no un archivo que falta
        # Un reenvío de una respuesta guardada recibe la ficha aunque Storage esté caído.
        repetida = ya_guardada(s, ambito=_RESPUESTA, clave=clave)
        s.commit()
        if not repetida and not storage.existe(bucket(datos.archivo_mime), ruta):
            raise ArchivoNoEncontrado()

    def _preparar(pqr: RowMapping, dia: date) -> Cambio:
        exigir_sin_cerrar(pqr)
        # En una reabierta, `inicio_plazo` es la fecha del recurso.
        _exigir_fecha(datos.fecha, dia, pqr["inicio_plazo"], "fecha")
        return Cambio(
            "RESPUESTA",
            "PQR_RESPONDIDA",
            pqr={"estado": "CERRADA", "cerrada_en": datetime.now(UTC)},
            movimiento={
                "texto": datos.texto,
                "fecha": datos.fecha,
                "canal": datos.canal,
                "archivo_ruta": ruta,
                "archivo_sha256": datos.archivo_sha256,
                "archivo_mime": datos.archivo_mime,
            },
            auditoria_antes={"estado": pqr["estado"]},
            auditoria={
                "estado": "CERRADA",
                "fecha": datos.fecha,
                "canal": datos.canal,
                "vence_en": pqr["vence_en"],
                "archivo_sha256": datos.archivo_sha256,
            },
        )

    return escribir(s, principal, pqr_id, _RESPUESTA, datos, clave, hoy, _preparar)


def reabrir(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    datos: ReaperturaIn,
    clave: str,
    *,
    hoy: date | None = None,
) -> PqrOut:
    """Reabre una PQR cerrada con un plazo nuevo desde la fecha del recurso (404; 409 PQR_NO_CERRADA o
    PQR_CAMBIADA; 422 FECHA_FUTURA o FECHA_ANTERIOR)."""

    def _preparar(pqr: RowMapping, dia: date) -> Cambio:
        if pqr["estado"] != "CERRADA":
            raise PqrNoCerrada()
        respondida = s.execute(_ULTIMA_RESPUESTA, {"p": pqr_id}).scalar()
        _exigir_fecha(datos.fecha, dia, respondida or pqr["inicio_plazo"], "fecha")
        dias = plazos.dias_del_recurso(s, pqr["cuenta_id"], datos.fecha)
        nuevo = {
            "estado": "REABIERTA",
            "inicio_plazo": datos.fecha,
            "vence_en": sumar_habiles(datos.fecha, dias),
        }
        return Cambio(
            "REAPERTURA",
            "PQR_REABIERTA",
            pqr={**nuevo, "plazo_habiles": dias, "cerrada_en": None},
            movimiento={"texto": datos.texto, "fecha": datos.fecha},
            auditoria_antes={"estado": pqr["estado"], "vence_en": pqr["vence_en"]},
            auditoria=nuevo,
        )

    return escribir(s, principal, pqr_id, "pqr.reapertura", datos, clave, hoy, _preparar)


def _corregida(
    s: Session, pqr_id: uuid.UUID, pqr: RowMapping, datos: CorreccionIn, hoy: date
) -> dict[str, Any]:
    """Las columnas tras la corrección. El plazo se recalcula solo si cambian la clase, la fecha o la cuenta
    (con ella, el contrato que rige)."""
    reabierta = pqr["estado"] == "REABIERTA"
    # En una reabierta la fecha es la del recurso: no puede ser anterior a lo que se respondió.
    respondida = s.execute(_ULTIMA_RESPUESTA, {"p": pqr_id}).scalar() if reabierta else None
    _exigir_fecha(datos.fecha, hoy, respondida or servicio.FECHA_MINIMA, "fecha")
    cuenta_id = servicio.cuenta_de(s, datos)
    nuevo = {
        "clase": datos.clase,
        "motivo_reclamo": datos.motivo_reclamo,
        "valor_declarado": datos.valor_declarado,
        "cuenta_id": cuenta_id,
        "envio_id": datos.envio_id,
        "recibida_en": pqr["recibida_en"] if reabierta else datos.fecha,
        "inicio_plazo": datos.fecha,
        "plazo_habiles": pqr["plazo_habiles"],
        "vence_en": pqr["vence_en"],
    }
    if (datos.clase, cuenta_id, datos.fecha) != (pqr["clase"], pqr["cuenta_id"], pqr["inicio_plazo"]):
        dias = (
            plazos.dias_del_recurso(s, cuenta_id, datos.fecha)
            if reabierta
            else plazos.dias_del_plazo(s, datos.clase, cuenta_id, datos.fecha)
        )
        nuevo |= {"plazo_habiles": dias, "vence_en": sumar_habiles(datos.fecha, dias)}
    return nuevo


def _sin_valor(datos: Mapping[str, Any]) -> dict[str, Any]:
    return {c: v for c, v in datos.items() if c != "valor_declarado"}


def exigir_sin_cerrar(pqr: RowMapping) -> None:
    if pqr["estado"] == "CERRADA":
        raise PqrCerrada()


def _exigir_fecha(fecha: date, hoy: date, minima: date, campo: str) -> None:
    if fecha > hoy:
        raise FechaFutura(campo)
    if fecha < minima:
        raise FechaAnterior(campo)


def _json(valor: Mapping[str, Any] | None) -> str | None:
    return None if valor is None else json.dumps(dict(valor), default=str)


def escribir(
    s: Session,
    principal: Principal,
    pqr_id: uuid.UUID,
    ambito: str,
    datos: BaseModel,
    clave: str,
    hoy: date | None,
    preparar: Callable[[RowMapping, date], Cambio],
) -> PqrOut:
    """Bloquea la PQR (404), comprueba la versión si la entrada la trae (409 PQR_CAMBIADA) y escribe lo que
    `preparar` diga. La fila antes que la clave: un reenvío simultáneo espera y recibe la misma ficha."""
    fijar_contexto(s, principal)
    pqr = s.execute(_BLOQUEAR, {"id": pqr_id}).mappings().one_or_none()
    if pqr is None:
        raise PqrNoEncontrada()
    dia = hoy or hoy_bogota()
    actor = uuid.UUID(principal.user_id)

    def _leer(i: uuid.UUID) -> PqrOut:
        return consulta.detalle(s, principal, i, hoy=dia)

    def _ejecutar() -> PqrOut:
        version = getattr(datos, "version", None)
        if version is not None and version != pqr["version"]:
            raise PqrCambiada()
        cambio = preparar(pqr, dia)
        nueva = {**pqr, **cambio.pqr, "id": pqr_id}
        s.execute(_ACTUALIZAR, nueva)
        m = cambio.movimiento
        s.execute(
            _INSERTAR,
            {
                "pqr_id": pqr_id,
                "cuenta_id": nueva["cuenta_id"],
                "tipo": cambio.tipo,
                "texto": m.get("texto"),
                "motivo": m.get("motivo"),
                "fecha": m.get("fecha"),
                "canal": m.get("canal"),
                "vence_en": nueva["vence_en"],
                "antes": _json(m.get("antes")),
                "despues": _json(m.get("despues")),
                "archivo_ruta": m.get("archivo_ruta"),
                "archivo_sha256": m.get("archivo_sha256"),
                "archivo_mime": m.get("archivo_mime"),
                "actor_id": actor,
            },
        )
        auditar(
            s,
            actor_id=actor,
            accion=cambio.accion,
            objeto=servicio.OBJETO,
            objeto_id=pqr_id,
            antes=cambio.auditoria_antes,
            despues=cambio.auditoria,
            motivo=None,
        )
        return _leer(pqr_id)

    ficha, _ = idempotente_sin_datos(
        s,
        ambito=ambito,
        clave=clave,
        cuerpo={"pqr_id": str(pqr_id), **datos.model_dump(mode="json")},
        ejecutar=_ejecutar,
        releer=_leer,
    )
    return ficha
