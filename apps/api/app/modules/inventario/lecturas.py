"""Lectura física en un conteo de inventario (fase 2.5; D-07, D-08; ADR-028 §5; Pitfall 9).

`leer_en_conteo` toma la cabecera FOR SHARE (un cierre o anulación concurrente espera, y una lectura en un
conteo CERRADO o ANULADO es 409 CONTEO_CERRADO) e identifica lo leído con `identificar_bulto`, que nunca
adivina, admitiendo cualquier estado (el grupo lo decide el cierre, D-11) y excluyendo los bultos ya leídos
en este conteo:
- bulto identificado → LEIDO (renglón IDENTIFICADO con la cuenta del envío); ya leído → YA_LEIDO sin renglón,
  por la consulta previa o por la unicidad `conteo_lecturas_bulto` (carrera) dentro de un savepoint;
- sin coincidencias → NO_IDENTIFICADO (renglón sin cuenta; no se crea nada más);
- rótulo repetido → AMBIGUO (renglón AMBIGUO); guía o referencia de un envío de varios bultos, con o sin
  código propio → LEER_CODIGO_BULTO sin renglón (HI-01): el conteo certifica presencia caja por caja y leer
  la guía no dice qué caja está; sin código propio, la etiqueta LUCG `guía-NN` identifica el bulto (ADR-027).

Idempotente por `Idempotency-Key` (ámbito `inventario.lecturas`, cuerpo `{conteo_id, codigo}`). Nunca llama
registrar_evento ni escribe en eventos, envíos o bultos (D-08).
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.restricciones import restriccion
from app.modules.envios.estados import EstadoOperativo
from app.modules.envios.resolver import Terminal, identificar_bulto
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.inventario.errores import ConteoCerrado, ConteoNoEncontrado
from app.modules.inventario.esquemas import LecturaConteoOut, ResultadoLectura, ResultadoRegistrado

_AMBITO = "inventario.lecturas"
#: Cualquier estado se lee: presentes, fuera de inventario o terminales los separa el cierre (D-11).
_ADMITE = frozenset(e.value for e in EstadoOperativo)
_UNICO_BULTO = "conteo_lecturas_bulto"

_CABECERA = text("select estado from app.conteos_inventario where id = :c for share")
_LEIDOS = text("select bulto_id from app.conteo_lecturas where conteo_id = :c and bulto_id is not null")
_TOTAL_LEIDOS = text("select count(*) from app.conteo_lecturas where conteo_id = :c and bulto_id is not null")
# `leido_en` con clock_timestamp(): varias lecturas en una transacción conservan su orden.
_INSERTAR_LECTURA = text(
    "insert into app.conteo_lecturas (conteo_id, cuenta_id, codigo_leido, resultado, envio_id, bulto_id,"
    " leido_por, hora_dispositivo, leido_en)"
    " values (:c, :cuenta, :codigo, :resultado, :envio, :bulto, :actor, :hora, clock_timestamp())"
)
# Código que ve la operación (como recepcion/lecturas.py): lo capturado, con su etiqueta LUCG.
_PRESENTACION = text(
    "select coalesce(r.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion"
    " from app.bultos b left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones r on r.id = rb.relacion_id where b.id = :b"
)
#: Resultado terminal de `identificar_bulto` → (respuesta, renglón que se guarda o None).
_TERMINALES: dict[str, tuple[ResultadoLectura, ResultadoRegistrado | None]] = {
    "NO_ENCONTRADO": ("NO_IDENTIFICADO", "NO_IDENTIFICADO"),
    "AMBIGUO": ("AMBIGUO", "AMBIGUO"),
    "LEER_CODIGO_BULTO": ("LEER_CODIGO_BULTO", None),
    "AGOTADO": ("YA_LEIDO", None),
}


def leer_en_conteo(
    s: Session,
    principal: Principal,
    *,
    conteo_id: uuid.UUID,
    codigo: str,
    hora_dispositivo: datetime,
    clave: str | None,
) -> LecturaConteoOut:
    """Registra lo leído en el conteo (404 si no existe; 409 CONTEO_CERRADO si no está ABIERTO).

    Reenviar con la misma clave y cuerpo devuelve la misma respuesta sin renglón nuevo; `hora_dispositivo`
    no entra en la comparación: vale la de la primera vez.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)

    def ejecutar() -> dict[str, Any]:
        return _leer(s, actor, conteo_id, codigo, hora_dispositivo).model_dump(mode="json")

    cuerpo = {"conteo_id": str(conteo_id), "codigo": codigo}
    respuesta = idempotente(s, ambito=_AMBITO, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return LecturaConteoOut.model_validate(respuesta)


def _leer(
    s: Session, actor: uuid.UUID, conteo_id: uuid.UUID, codigo: str, hora: datetime
) -> LecturaConteoOut:
    estado = s.execute(_CABECERA, {"c": conteo_id}).scalar_one_or_none()
    if estado is None:
        raise ConteoNoEncontrado()
    if estado != "ABIERTO":
        raise ConteoCerrado()
    leidos = frozenset(uuid.UUID(str(b)) for b in s.execute(_LEIDOS, {"c": conteo_id}).scalars())
    fila = {"c": conteo_id, "codigo": codigo, "actor": actor, "hora": hora, "envio": None, "bulto": None}

    identificado = identificar_bulto(s, codigo, admite=_ADMITE, excluir=leidos, elegir_por_guia=False)
    if isinstance(identificado, Terminal):
        resultado, registrado = _TERMINALES[identificado.resultado]
        if registrado is not None:
            s.execute(_INSERTAR_LECTURA, {**fila, "cuenta": None, "resultado": registrado})
        return LecturaConteoOut(resultado=resultado, leidos=_total(s, conteo_id))

    b = identificado
    nuevo = b.bulto_id not in leidos and _insertar_identificado(
        s,
        {
            **fila,
            "cuenta": b.cuenta_id,
            "resultado": "IDENTIFICADO",
            "envio": b.envio_id,
            "bulto": b.bulto_id,
        },
    )
    p = s.execute(_PRESENTACION, {"b": b.bulto_id}).mappings().one()
    return LecturaConteoOut(
        resultado="LEIDO" if nuevo else "YA_LEIDO",
        guia_lucg=b.guia_lucg,
        codigo_mostrado=codigo_mostrado(
            b.codigo, de_captura=bool(p["de_captura"]), guia=b.guia_lucg, posicion=int(p["posicion"])
        ),
        leidos=_total(s, conteo_id),
    )


def _insertar_identificado(s: Session, fila: dict[str, Any]) -> bool:
    """Inserta el renglón IDENTIFICADO en un savepoint; False si otra lectura del mismo bulto en este conteo
    entró primero (unicidad `conteo_lecturas_bulto`)."""
    try:
        with s.begin_nested():
            s.execute(_INSERTAR_LECTURA, fila)
    except IntegrityError as e:
        if restriccion(e) != _UNICO_BULTO:
            raise
        return False
    return True


def _total(s: Session, conteo_id: uuid.UUID) -> int:
    return int(s.execute(_TOTAL_LEIDOS, {"c": conteo_id}).scalar_one())
