"""Clasificación por zona (fase 2.5, R32; D-01..D-05, D-14; ADR-028 §1 y §3).

- `leer_para_clasificar`: identifica el bulto leído con `identificar_bulto` (nunca adivina) y propone la zona;
  no escribe nada.
- `clasificar`: un CLASIFICADO por bulto por `registrar_evento`, con `Idempotency-Key` (ámbito
  `bodega.clasificaciones`) e id `uuid5(NAMESPACE_BODEGA, "clasificaciones:<clave>:<bulto>")`. La zona, la
  confirmación de diferencia (D-05) y la matriz las valida el servicio de eventos (ZONA_INVALIDA,
  ZONA_DISTINTA, DIFERENCIA_SIN_CONFIRMAR, TRANSICION_INVALIDA).

IMILE se clasifica igual, leyendo su propio código (D-02): nunca se le ofrece la etiqueta LUCG.
"""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente
from app.core.permisos import permisos_de
from app.modules.bodega.comun import (
    ADMITE_BLOQUEAR,
    ADMITE_CLASIFICAR,
    NAMESPACE_BODEGA,
    bloquear_envio,
    proponer_zona,
    zona_del_envio,
)
from app.modules.bodega.errores import BultoNoEncontrado
from app.modules.bodega.esquemas import (
    CandidatoBultoOut,
    ClasificacionIn,
    ClasificacionOut,
    LecturaClasificacionOut,
)
from app.modules.envios.esquemas import EventoNuevo
from app.modules.envios.estados import ActorTipo, EstadoOperativo, TipoEvento
from app.modules.envios.pesos import ORIGEN_SQL, admite_corregir_peso
from app.modules.envios.resolver import BultoIdentificado, Terminal, identificar_bulto
from app.modules.envios.servicio import registrar_evento
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.recepcion.lecturas import bodega_principal

_AMBITO = "bodega.clasificaciones"
_CON_DIFERENCIA = EstadoOperativo.CON_DIFERENCIA_RECEPCION.value
_DISPONIBLE = EstadoOperativo.DISPONIBLE_ASIGNACION.value
_BLOQUEABLES = sorted(ADMITE_BLOQUEAR)
#: Niveles que señalan el envío y no la caja: con varios bultos, `identificar_bulto` eligió uno (P1, HI-01).
_NIVELES_DEL_ENVIO = frozenset({"guia_lucg", "referencia"})

# Lo que la pantalla muestra del bulto identificado (sin datos del destinatario, T-2.5-27). Sin relación
# (IMILE) la posición es el orden por (codigo, id) dentro del envío; `de_captura`, como en
# recepcion/lecturas.py.
_DETALLE = text(
    "select e.estado_operativo::text as estado_envio, e.municipio_codigo, m.nombre as municipio,"  # noqa: S608
    f" e.peso_kg, {ORIGEN_SQL} as peso_origen,"
    " c.nombre as cuenta, coalesce(r.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " exists (select 1 from app.bultos x where x.envio_id = b.envio_id"
    "   and x.estado::text = any(:bloqueables)) as retenible"
    " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas c on c.id = e.cuenta_id"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones r on r.id = rb.relacion_id"
    " where b.id = :b"
)
_ENVIO_DEL_BULTO = text("select envio_id from app.bultos where id = :b")
_RESULTADO = text(
    "select b.estado::text as estado_bulto, e.estado_operativo::text as estado_envio,"
    " (select count(*) from app.bultos x where x.envio_id = e.id and x.estado::text = :disponible)"
    "   as clasificados,"
    " (select count(*) from app.bultos x where x.envio_id = e.id) as total_bultos"
    " from app.bultos b join app.envios e on e.id = b.envio_id where b.id = :b"
)


# --- lectura (sin escritura) ------------------------------------------------------------------------------


def leer_para_clasificar(s: Session, principal: Principal, *, codigo: str) -> LecturaClasificacionOut:
    """Qué es lo leído y qué zona se propone (D-01, D-03..D-05). No escribe nada."""
    fijar_contexto(s, principal)
    identificado = identificar_bulto(s, codigo, admite=ADMITE_CLASIFICAR)
    if isinstance(identificado, Terminal):
        return _terminal(identificado)
    corrige_peso = "envios.corregir_peso" in permisos_de(principal.roles)
    return _identificado(s, identificado, corrige_peso=corrige_peso)


def _terminal(t: Terminal) -> LecturaClasificacionOut:
    if t.resultado == "AMBIGUO":
        candidatos = [
            CandidatoBultoOut(
                bulto_id=c.bulto_id,
                envio_id=c.envio_id,
                guia_lucg=c.guia_lucg,
                cuenta_id=c.cuenta_id,
                cuenta=c.cuenta_nombre,
                posicion=c.posicion,
                admite_etiqueta=c.admite_etiqueta,
            )
            for c in t.candidatos
        ]
        return LecturaClasificacionOut(resultado="AMBIGUO", candidatos=candidatos)
    if t.resultado == "AGOTADO":
        # Guía o referencia de un envío sin códigos propios: ningún bulto queda por clasificar.
        return LecturaClasificacionOut(resultado="YA_CLASIFICADO")
    return LecturaClasificacionOut(resultado=t.resultado)


def _identificado(s: Session, b: BultoIdentificado, *, corrige_peso: bool) -> LecturaClasificacionOut:
    d = s.execute(_DETALLE, {"b": b.bulto_id, "bloqueables": _BLOQUEABLES}).mappings().one()
    posicion = int(d["posicion"])
    clasificable = b.estado in ADMITE_CLASIFICAR
    con_diferencia = b.estado == _CON_DIFERENCIA
    return LecturaClasificacionOut(
        resultado="IDENTIFICADO" if clasificable else "NO_CLASIFICABLE",
        bulto_id=b.bulto_id,
        envio_id=b.envio_id,
        guia_lucg=b.guia_lucg,
        codigo_mostrado=codigo_mostrado(
            b.codigo, de_captura=bool(d["de_captura"]), guia=b.guia_lucg, posicion=posicion
        ),
        posicion=f"{posicion} de {b.total_bultos}",
        cuenta_id=b.cuenta_id,
        cuenta=d["cuenta"],
        municipio_codigo=d["municipio_codigo"],
        municipio=d["municipio"],
        estado_bulto=EstadoOperativo(b.estado),
        estado_envio=EstadoOperativo(d["estado_envio"]),
        zona_propuesta=proponer_zona(s, b.envio_id).propuesta if clasificable else None,
        requiere_confirmar_diferencia=con_diferencia,
        aviso_envio_con_diferencia=d["estado_envio"] == _CON_DIFERENCIA and not con_diferencia,
        retenible=bool(d["retenible"]),
        elegido_por_guia=b.nivel in _NIVELES_DEL_ENVIO and b.total_bultos > 1,
        total_bultos=b.total_bultos,
        peso_kg=d["peso_kg"],
        peso_origen=d["peso_origen"],
        puede_corregir_peso=corrige_peso and admite_corregir_peso(d["estado_envio"]),
    )


# --- clasificar (escritura idempotente) -------------------------------------------------------------------


def clasificar(s: Session, principal: Principal, *, datos: ClasificacionIn, clave: str) -> ClasificacionOut:
    """Clasifica un bulto en la zona elegida (D-01) en la transacción de `s`.

    Reenviar con la misma clave y cuerpo devuelve la misma respuesta sin otro evento; con otro cuerpo, 422
    IDEMPOTENCY_KEY_REUTILIZADA. `hora_dispositivo` no entra en la comparación: vale la de la primera vez.
    """
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    cuerpo = {
        "bulto_id": str(datos.bulto_id),
        "zona_id": str(datos.zona_id),
        "confirma_diferencia": datos.confirma_diferencia,
    }

    def ejecutar() -> dict[str, Any]:
        return _clasificar(s, actor, datos, clave).model_dump(mode="json")

    respuesta = idempotente(s, ambito=_AMBITO, clave=clave, cuerpo=cuerpo, ejecutar=ejecutar)
    return ClasificacionOut.model_validate(respuesta)


def _clasificar(s: Session, actor: uuid.UUID, datos: ClasificacionIn, clave: str) -> ClasificacionOut:
    envio = s.execute(_ENVIO_DEL_BULTO, {"b": datos.bulto_id}).scalar_one_or_none()
    if envio is None:
        raise BultoNoEncontrado()
    envio_id = uuid.UUID(str(envio))
    bloquear_envio(s, envio_id)
    payload: dict[str, Any] = {"zona_id": str(datos.zona_id)}
    if datos.confirma_diferencia:
        payload["confirma_diferencia"] = True
    registrado = registrar_evento(
        s,
        EventoNuevo(
            id=uuid.uuid5(NAMESPACE_BODEGA, f"clasificaciones:{clave}:{datos.bulto_id}"),
            envio_id=envio_id,
            bulto_id=datos.bulto_id,
            tipo=TipoEvento.CLASIFICADO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=actor,
            hora_dispositivo=datos.hora_dispositivo,
            ubicacion_id=bodega_principal(s),
            payload=payload,
        ),
    )
    r = s.execute(_RESULTADO, {"b": datos.bulto_id, "disponible": _DISPONIBLE}).mappings().one()
    zona = zona_del_envio(s, envio_id)
    assert zona is not None  # registrar_evento garantiza la zona tras un CLASIFICADO (ZONA_REQUERIDA)
    return ClasificacionOut(
        evento_id=registrado.evento_id,
        bulto_id=datos.bulto_id,
        envio_id=envio_id,
        estado_bulto=EstadoOperativo(r["estado_bulto"]),
        estado_envio=EstadoOperativo(r["estado_envio"]),
        zona=zona,
        clasificados=int(r["clasificados"]),
        total_bultos=int(r["total_bultos"]),
    )
