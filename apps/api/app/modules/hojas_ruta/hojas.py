"""Vida de la hoja de ruta (fase 3.1, R34, R40; D-05, D-06, D-08, D-14..D-17; ADR-029 §4 y §5).

- `crear_hoja`: una hoja por (repartidor, fecha de Bogotá de hoy a hoy + 7). El repartidor debe estar activo y
  con usuario ACTIVO (Pitfall 11). Orden de las comprobaciones: con `vehiculo_id`, la aptitud antes de la
  unicidad (VEHICULO_NO_APTO gana); sin `vehiculo_id`, la unicidad antes del vehículo por defecto (así
  SIN_VEHICULO_POR_DEFECTO no tapa una hoja existente). Una carrera choca con `hojas_ruta_unica` y responde
  HOJA_YA_EXISTE con el id existente.
- `cambiar_vehiculo`: solo en ABIERTA (D-06), con aptitud en la fecha de la hoja. No hay cambio de repartidor
  ni anulación (P4 de ADR-029).
- `registrar_salida` (D-17): hoja ABIERTA, al menos un bulto EN_PODER_REPARTIDOR y aptitud re-evaluada;
  guarda quién autoriza (el usuario de la sesión), la hora del servidor, la del dispositivo y el kilometraje,
  y pasa la hoja a EN_CURSO. **No** es evento del envío: este módulo no escribe en `app.eventos`.
- `listar_hojas` y `detalle_hoja`: lecturas sin datos del destinatario (T-3.1-35). Llevan el recaudo en
  efectivo en poder del repartidor (D-16, D-24; `entregas.recaudo`) solo con el permiso `recaudo.ver`; sin
  él, null (T-3.3-45). La lista hace una sola consulta de recaudo para todas las hojas de la fecha.
  Con `sin_cerrar` (fase 3.4, Pitfall 5) lista en cambio las hojas EN_CURSO de días anteriores: la que
  espera un FALTANTE queda abierta al día siguiente y no debe perderse de vista.
- `escribir_hoja`: envoltorio común de las escrituras (contexto, idempotencia y relectura del detalle); lo
  reutiliza el cierre de la hoja (fase 3.4), igual que `detalle_interno`. El detalle trae también el regreso
  (R34) y, con `recaudo.ver`, el recaudo en poder del repartidor en todas sus hojas (D-13, D-14).

Las escrituras son idempotentes (regla 4) y guardan solo el id de la hoja en `app.idempotencia` (WR-05: sin
nombres); un reenvío relee el detalle. Toda escritura queda en `app.auditoria` (objeto `hojas_ruta`) con ids y
códigos, sin placas ni nombres. Los servicios no hacen commit.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auditoria import auditar
from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.core.idempotency import idempotente_sin_datos
from app.core.permisos import permisos_de
from app.core.restricciones import savepoint
from app.modules.entregas.recaudo import recaudo_en_poder_por_hoja, recaudo_en_poder_por_repartidor
from app.modules.envios.estados import TERMINALES, EstadoOperativo
from app.modules.envios.semaforo import horas_amarillo_por_cuenta, nivel_de
from app.modules.envios.vencimientos import Nivel
from app.modules.etiquetas.codigo import codigo_mostrado
from app.modules.hojas_ruta.comun import (
    MAX_DIAS_ADELANTE,
    Hoja,
    evaluar_aptitud,
    hoja_para_actualizar,
)
from app.modules.hojas_ruta.errores import (
    FechaInvalida,
    HojaNoAbierta,
    HojaNoEncontrada,
    HojaYaExiste,
    RepartidorSinUsuario,
    SalidaSinBultos,
    SalidaYaRegistrada,
    SinVehiculoPorDefecto,
    VehiculoNoApto,
)
from app.modules.hojas_ruta.esquemas import (
    AvisoHojaOut,
    BultoHojaOut,
    CambioVehiculoIn,
    HojaIn,
    HojaOut,
    HojaResumenOut,
    SalidaIn,
)
from app.modules.liquidacion.repartidores import hoy_bogota

OBJETO = "hojas_ruta"
_UNICA = "hojas_ruta_unica"
_ABIERTA = "ABIERTA"
_ASIGNADO = EstadoOperativo.ASIGNADO.value
_EN_PODER = EstadoOperativo.EN_PODER_REPARTIDOR.value

_REPARTIDOR_CON_USUARIO = text(
    "select 1 from app.repartidores r join app.usuarios u on u.id = r.usuario_id"
    " where r.id = :r and r.activo and u.estado = 'ACTIVO'"
)
_HOJA_DEL_DIA = text("select id from app.hojas_ruta where repartidor_id = :r and fecha = :f")
_POR_DEFECTO = text(
    "select vehiculo_id from app.vehiculo_conductores where repartidor_id = :r and por_defecto"
)
_INSERTAR = text(
    "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
    " values (:r, :f, :v, :c) returning id"
)
_CAMBIAR_VEHICULO = text("update app.hojas_ruta set vehiculo_id = :v where id = :h")
_SALIDA = text(
    "update app.hojas_ruta set estado = 'EN_CURSO', salida_autorizada_por = :a, salida_en = now(),"
    " salida_hora_dispositivo = :hd, salida_km = :km where id = :h"
)
_CONTEOS = text(
    "select count(*) filter (where estado::text = :asignado) as asignados,"
    " count(*) filter (where estado::text = :en_poder) as en_poder"
    " from app.bultos where hoja_ruta_id = :h"
)

_CABECERA = (
    "select h.id, h.numero, h.fecha, h.estado, h.repartidor_id, r.nombre as repartidor_nombre, h.vehiculo_id,"
    " v.placa as vehiculo_placa, v.capacidad, h.salida_en"
)
_DESDE = (
    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " join app.vehiculos v on v.id = h.vehiculo_id"
)
_PROYECCION_LISTA = (
    f"{_CABECERA},"
    " count(b.id) filter (where b.estado::text = :asignado) as asignados,"
    " count(b.id) filter (where b.estado::text <> :asignado) as recibidos"
    f"{_DESDE} left join app.bultos b on b.hoja_ruta_id = h.id"
)
_AGRUPAR_LISTA = " group by h.id, r.nombre, v.placa, v.capacidad"
_LISTA = text(f"{_PROYECCION_LISTA} where h.fecha = :f{_AGRUPAR_LISTA} order by r.nombre, h.numero")
# Pitfall 5: EN_CURSO de días anteriores (esperan el cierre), las más viejas primero.
_SIN_CERRAR = text(
    f"{_PROYECCION_LISTA} where h.estado = 'EN_CURSO' and h.fecha < :hoy{_AGRUPAR_LISTA}"
    " order by h.fecha, r.nombre, h.numero"
)
_DETALLE = text(
    f"{_CABECERA}, h.creado_en, h.salida_autorizada_por, h.salida_hora_dispositivo, h.salida_km,"
    " h.regreso_recibido_por, u.nombre as regreso_recibido_por_nombre, h.regreso_en,"
    " h.regreso_hora_dispositivo, h.regreso_km,"
    f" cardinality(r.municipios) = 0 as sin_municipios{_DESDE}"
    " left join app.usuarios u on u.id = h.regreso_recibido_por where h.id = :h"
)
# Bultos con esta hoja vigente, sin datos del destinatario (T-3.1-35). Sin relación (IMILE) la posición es el
# orden por (codigo, id) dentro del envío; `de_captura`, como en bodega/clasificacion.py.
_BULTOS = text(
    "select b.id as bulto_id, b.envio_id, e.guia_lucg as guia, b.codigo, b.estado::text as estado,"
    " c.nombre as cuenta, m.nombre as municipio,"
    " e.cuenta_id, e.fecha_limite, e.estado_operativo::text as estado_envio,"
    " coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,"
    " coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id"
    "   and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,"
    " (select count(*) from app.bultos x where x.envio_id = b.envio_id) as total"
    " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas c on c.id = e.cuenta_id"
    " left join app.municipios m on m.codigo = e.municipio_codigo"
    " left join app.relacion_bultos rb on rb.bulto_id = b.id"
    " left join app.relaciones rel on rel.id = rb.relacion_id"
    " where b.hoja_ruta_id = :h order by e.guia_lucg, posicion, b.id"
)


# --- lecturas --------------------------------------------------------------------------------------------


def _ve_recaudo(principal: Principal) -> bool:
    """D-24: solo `recaudo.ver` ve el dinero; bodega ve la hoja con `recaudo_en_poder` null (T-3.3-45)."""
    return "recaudo.ver" in permisos_de(principal.roles)


def listar_hojas(
    s: Session, principal: Principal, fecha: date | None, *, sin_cerrar: bool = False
) -> list[HojaResumenOut]:
    """Hojas de la fecha (por defecto hoy en Bogotá) o, con `sin_cerrar`, las EN_CURSO de días anteriores,
    con cuántos bultos están por recibir y recibidos y, con `recaudo.ver`, el recaudo en poder (una consulta
    para todas las hojas)."""
    fijar_contexto(s, principal)
    if sin_cerrar:
        consulta, params = _SIN_CERRAR, {"hoy": hoy_bogota()}
    else:
        consulta, params = _LISTA, {"f": fecha or hoy_bogota()}
    filas = [dict(f) for f in s.execute(consulta, {**params, "asignado": _ASIGNADO}).mappings()]
    if _ve_recaudo(principal):
        en_poder = recaudo_en_poder_por_hoja(s, [f["id"] for f in filas])
        for f in filas:
            f["recaudo_en_poder"] = en_poder[f["id"]]
    return [HojaResumenOut.model_validate(f) for f in filas]


def detalle_hoja(s: Session, principal: Principal, hoja_id: uuid.UUID) -> HojaOut:
    fijar_contexto(s, principal)
    return detalle_interno(s, hoja_id, ver_recaudo=_ve_recaudo(principal))


def nivel_del_bulto(
    estado_bulto: str, estado_envio: str, fecha_limite: datetime | None, horas: int, ahora: datetime
) -> Nivel | None:
    """Semáforo de un bulto en el armado de la hoja (la hoja y la lectura): null si el bulto o su envío ya
    están en estado terminal."""
    if {EstadoOperativo(estado_bulto), EstadoOperativo(estado_envio)} & TERMINALES:
        return None
    return nivel_de(fecha_limite, horas, ahora)


def _bulto(f: Any) -> BultoHojaOut:
    posicion = int(f["posicion"])
    return BultoHojaOut(
        bulto_id=f["bulto_id"],
        envio_id=f["envio_id"],
        guia=f["guia"],
        codigo_mostrado=codigo_mostrado(
            f["codigo"], de_captura=bool(f["de_captura"]), guia=f["guia"], posicion=posicion
        ),
        posicion=f"{posicion} de {f['total']}",
        cuenta=f["cuenta"],
        municipio=f["municipio"],
        estado=EstadoOperativo(f["estado"]),
    )


def bultos_de_hoja(s: Session, hoja_id: uuid.UUID, ahora: datetime | None = None) -> list[BultoHojaOut]:
    """Bultos con esta hoja vigente, sin datos del destinatario (también la pantalla del repartidor). Con
    `ahora` (consola) cada uno lleva su plazo y su nivel, con una sola lectura de umbrales para la hoja."""
    filas = s.execute(_BULTOS, {"h": hoja_id}).mappings().all()
    bultos = [_bulto(f) for f in filas]
    if ahora is None:
        return bultos
    horas = horas_amarillo_por_cuenta(s, list({f["cuenta_id"] for f in filas}))
    for b, f in zip(bultos, filas, strict=True):
        b.fecha_limite = f["fecha_limite"]
        b.nivel = nivel_del_bulto(
            f["estado"], f["estado_envio"], f["fecha_limite"], horas[f["cuenta_id"]], ahora
        )
    return bultos


def detalle_interno(s: Session, hoja_id: uuid.UUID, *, ver_recaudo: bool) -> HojaOut:
    """Cabecera, bultos por recibir y recibidos y avisos: los de aptitud en la fecha de la hoja (D-16), el
    repartidor sin municipios (P5) y, ya con la salida, los asignados que no recibió (P3). Con `ver_recaudo`,
    el recaudo en poder de la hoja (D-24 de 3.3) y el del repartidor en todas sus hojas (D-13 de 3.4).
    Público para el cierre de la hoja (fase 3.4), que relee el detalle tras el regreso."""
    h = s.execute(_DETALLE, {"h": hoja_id}).mappings().one_or_none()
    if h is None:
        raise HojaNoEncontrada()
    ahora = datetime.now(UTC)
    bultos = bultos_de_hoja(s, hoja_id, ahora)
    asignados = [b for b in bultos if b.estado == EstadoOperativo.ASIGNADO]
    recibidos = [b for b in bultos if b.estado != EstadoOperativo.ASIGNADO]

    # `aptitud` solo avisa *_POR_VENCER; los bloqueos de hoy (p. ej. un SOAT vencido después de crear la hoja)
    # los vuelven a exigir el cambio de vehículo y la salida.
    apta = evaluar_aptitud(
        s, vehiculo_id=h["vehiculo_id"], repartidor_id=h["repartidor_id"], fecha=h["fecha"]
    )
    avisos = [AvisoHojaOut(codigo=a) for a in apta.avisos]
    if h["sin_municipios"] is not False:
        avisos.append(AvisoHojaOut(codigo="SIN_MUNICIPIOS"))
    if h["estado"] != _ABIERTA and asignados:
        avisos.append(AvisoHojaOut(codigo="ASIGNADOS_SIN_RECIBIR", cantidad=len(asignados)))

    cabecera = {k: v for k, v in h.items() if k != "sin_municipios"}
    if ver_recaudo:
        cabecera["recaudo_en_poder"] = recaudo_en_poder_por_hoja(s, [hoja_id])[hoja_id]
        repartidor = h["repartidor_id"]
        cabecera["recaudo_en_poder_repartidor"] = recaudo_en_poder_por_repartidor(s, [repartidor])[repartidor]
    return HojaOut(**cabecera, asignados=asignados, recibidos=recibidos, avisos=avisos, calculado_en=ahora)


# --- escrituras ------------------------------------------------------------------------------------------


def escribir_hoja(
    s: Session,
    principal: Principal,
    *,
    ambito: str,
    clave: str,
    cuerpo: dict[str, Any],
    ejecutar: Callable[[uuid.UUID, bool], HojaOut],
) -> HojaOut:
    """Envoltorio común de las escrituras de la hoja: contexto, idempotencia con solo el id guardado y
    relectura del detalle (con el recaudo en poder solo si el principal tiene `recaudo.ver`). Público: el
    cierre de la hoja (fase 3.4) lo reutiliza en vez de copiarlo."""
    fijar_contexto(s, principal)
    actor = uuid.UUID(principal.user_id)
    ver_recaudo = _ve_recaudo(principal)
    hoja, _ = idempotente_sin_datos(
        s,
        ambito=ambito,
        clave=clave,
        cuerpo=cuerpo,
        ejecutar=lambda: ejecutar(actor, ver_recaudo),
        releer=lambda i: detalle_interno(s, i, ver_recaudo=ver_recaudo),
    )
    return hoja


def _exigir_apto(s: Session, *, vehiculo_id: uuid.UUID, repartidor_id: uuid.UUID, fecha: date) -> None:
    apta = evaluar_aptitud(s, vehiculo_id=vehiculo_id, repartidor_id=repartidor_id, fecha=fecha)
    if not apta.apta:
        raise VehiculoNoApto(apta.bloqueos)


def _hoja_del_dia(s: Session, repartidor_id: uuid.UUID, fecha: date) -> uuid.UUID | None:
    hoja = s.execute(_HOJA_DEL_DIA, {"r": repartidor_id, "f": fecha}).scalar_one_or_none()
    return None if hoja is None else uuid.UUID(str(hoja))


def _sin_hoja_del_dia(s: Session, repartidor_id: uuid.UUID, fecha: date) -> None:
    existente = _hoja_del_dia(s, repartidor_id, fecha)
    if existente is not None:
        raise HojaYaExiste(existente)


def crear_hoja(s: Session, principal: Principal, datos: HojaIn, clave: str) -> HojaOut:
    """Crea la hoja ABIERTA; reenviar con la misma clave y cuerpo devuelve la misma hoja."""
    return escribir_hoja(
        s,
        principal,
        ambito="hojas_ruta.crear",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda actor, ver: _crear(s, actor, datos, ver),
    )


def _crear(s: Session, actor: uuid.UUID, datos: HojaIn, ver_recaudo: bool) -> HojaOut:
    hoy = hoy_bogota()
    fecha = datos.fecha or hoy
    if not hoy <= fecha <= hoy + timedelta(days=MAX_DIAS_ADELANTE):
        raise FechaInvalida()
    repartidor = datos.repartidor_id
    if s.execute(_REPARTIDOR_CON_USUARIO, {"r": repartidor}).first() is None:
        raise RepartidorSinUsuario()

    if datos.vehiculo_id is None:
        _sin_hoja_del_dia(s, repartidor, fecha)
        por_defecto = s.execute(_POR_DEFECTO, {"r": repartidor}).scalar_one_or_none()
        if por_defecto is None:
            raise SinVehiculoPorDefecto()
        vehiculo = uuid.UUID(str(por_defecto))
        _exigir_apto(s, vehiculo_id=vehiculo, repartidor_id=repartidor, fecha=fecha)
    else:
        vehiculo = datos.vehiculo_id
        _exigir_apto(s, vehiculo_id=vehiculo, repartidor_id=repartidor, fecha=fecha)
        _sin_hoja_del_dia(s, repartidor, fecha)

    def _ya_existe() -> HojaYaExiste:  # carrera: la otra transacción ya confirmó su hoja
        existente = s.execute(_HOJA_DEL_DIA, {"r": repartidor, "f": fecha}).scalar_one()
        return HojaYaExiste(uuid.UUID(str(existente)))

    with savepoint(s, _UNICA, _ya_existe):
        hoja_id = uuid.UUID(
            str(s.execute(_INSERTAR, {"r": repartidor, "f": fecha, "v": vehiculo, "c": actor}).scalar_one())
        )
    auditar(
        s,
        actor_id=actor,
        accion="HOJA_CREADA",
        objeto=OBJETO,
        objeto_id=hoja_id,
        antes=None,
        despues={"repartidor_id": str(repartidor), "fecha": fecha.isoformat(), "vehiculo_id": str(vehiculo)},
        motivo=None,
    )
    return detalle_interno(s, hoja_id, ver_recaudo=ver_recaudo)


def cambiar_vehiculo(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: CambioVehiculoIn, clave: str
) -> HojaOut:
    """Cambia el vehículo de una hoja ABIERTA por uno apto en su fecha (D-06, D-15)."""
    return escribir_hoja(
        s,
        principal,
        ambito="hojas_ruta.vehiculo",
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), **datos.model_dump(mode="json")},
        ejecutar=lambda actor, ver: _cambiar_vehiculo(s, actor, hoja_id, datos.vehiculo_id, ver),
    )


def _cambiar_vehiculo(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, vehiculo: uuid.UUID, ver_recaudo: bool
) -> HojaOut:
    h = hoja_para_actualizar(s, hoja_id)
    if h.estado != _ABIERTA:
        raise HojaNoAbierta()
    _exigir_apto(s, vehiculo_id=vehiculo, repartidor_id=h.repartidor_id, fecha=h.fecha)
    if vehiculo != h.vehiculo_id:
        s.execute(_CAMBIAR_VEHICULO, {"v": vehiculo, "h": hoja_id})
        auditar(
            s,
            actor_id=actor,
            accion="HOJA_VEHICULO_CAMBIADO",
            objeto=OBJETO,
            objeto_id=hoja_id,
            antes={"vehiculo_id": str(h.vehiculo_id)},
            despues={"vehiculo_id": str(vehiculo)},
            motivo=None,
        )
    return detalle_interno(s, hoja_id, ver_recaudo=ver_recaudo)


def registrar_salida(
    s: Session, principal: Principal, hoja_id: uuid.UUID, datos: SalidaIn, clave: str
) -> HojaOut:
    """Registra la salida (D-17): la hoja pasa a EN_CURSO; sin evento del envío. El cuerpo canónico no lleva
    la hora del dispositivo (vale la de la primera vez)."""
    return escribir_hoja(
        s,
        principal,
        ambito="hojas_ruta.salida",
        clave=clave,
        cuerpo={"hoja_ruta_id": str(hoja_id), "km": datos.km},
        ejecutar=lambda actor, ver: _salida(s, actor, hoja_id, datos, ver),
    )


def _salida(
    s: Session, actor: uuid.UUID, hoja_id: uuid.UUID, datos: SalidaIn, ver_recaudo: bool = False
) -> HojaOut:
    h: Hoja = hoja_para_actualizar(s, hoja_id)
    if h.estado != _ABIERTA:
        raise SalidaYaRegistrada()
    if h.fecha < hoy_bogota():  # una hoja de un día pasado no sale (WR-04; P6 y §4 de ADR-029)
        raise FechaInvalida()
    conteos = s.execute(_CONTEOS, {"h": hoja_id, "asignado": _ASIGNADO, "en_poder": _EN_PODER}).one()
    if conteos.en_poder == 0:
        raise SalidaSinBultos()
    _exigir_apto(s, vehiculo_id=h.vehiculo_id, repartidor_id=h.repartidor_id, fecha=h.fecha)
    s.execute(_SALIDA, {"a": actor, "hd": datos.hora_dispositivo, "km": datos.km, "h": hoja_id})
    auditar(
        s,
        actor_id=actor,
        accion="HOJA_SALIDA",
        objeto=OBJETO,
        objeto_id=hoja_id,
        antes={"estado": _ABIERTA},
        despues={
            "estado": "EN_CURSO",
            "km": datos.km,
            "en_poder": int(conteos.en_poder),
            "asignados_sin_recibir": int(conteos.asignados),
        },
        motivo=None,
    )
    return detalle_interno(s, hoja_id, ver_recaudo=ver_recaudo)
