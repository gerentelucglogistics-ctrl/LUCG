"""Fábricas de envíos; las fixtures de sesión (`engine_lucg`, `sesion_lucg`) viven en tests/conftest.py.

`app.eventos` no admite DELETE: las pruebas limpian con el rollback de la transacción de `sesion_lucg`.
`crear_cuenta`, `crear_contrato` y `fijar_contexto` viven en `tests/fabricas.py`; `nuevo_evento` y
`datos_envio` arman las entradas de `registrar_evento`; `actores`/`actor_para` dan el usuario real con el
permiso del tipo (D-06) y `UBICACION` la bodega del catálogo (D-11). `eventos_aplicables`,
`proyeccion_guardada`, `bultos_guardados` y `bultos_detalle` leen lo guardado para compararlo con
`derivar_estado`/`derivar_envio` (`derivar_guardado`, `comparar_con_derivacion`; D-05 de 2.2).
`cuenta_todo` y `cuenta_dos` son cuentas con las fixtures IMILE importadas una vez por módulo (seguimiento).
`zona_activa`/`zona_de_catalogo` y `payload_bodega` dan el payload que exige el servicio a CLASIFICADO,
BLOQUEADO y DESBLOQUEADO (ADR-028); `ZONA_PURA` es la zona fija de las pruebas sin base.
`crear_hoja_ruta` siembra un vehículo y una hoja real para la hoja vigente del bulto (ADR-029 §2); `hoja_de`
obtiene o crea la hoja de hoy de un repartidor y `payload_rutas` arma los payloads de ADR-029 §3 con ella
(`llevar_a_ruta` y las pruebas que registran eventos de rutas los usan, Pitfall 3). `registrar_salida_prueba`
pasa la hoja a EN_CURSO por el módulo `hojas_ruta` (D-02 de 3.3: sin salida no hay ruta ni entrega) y
`entregar_bulto` registra el INTENTO_EXITOSO de un bulto EN_RUTA con la hoja vigente. `llevar_a_novedad`
lleva a CON_NOVEDAD con el INTENTO_FALLIDO de la hoja vigente (D-01 de 3.4) y `retornar_bulto` registra el
RETORNO_BODEGA a la bodega principal.
"""

import json
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.core.permisos import PERMISOS
from app.modules.envios.derivacion import EventoAplicable, Proyeccion, ProyeccionEnvio, derivar_envio
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo, EventoRegistrado
from app.modules.envios.estados import (
    ActorTipo,
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.permisos_evento import PERMISO_EVENTO
from app.modules.envios.servicio import registrar_evento
from app.modules.hojas_ruta import hojas
from app.modules.hojas_ruta.esquemas import SalidaIn
from app.modules.liquidacion.repartidores import hoy_bogota
from tests.conectores.imile.conftest import ARCHIVOS_FIXTURES, importar_todas
from tests.fabricas import BODEGA_PRINCIPAL, crear_actor, crear_cuenta_imile, sesion_en
from tests.fabricas_rutas import crear_hoja, vehiculo_apto

#: Bodega de los eventos que dejan custodia BODEGA (D-11): la principal del catálogo (0014).
UBICACION = BODEGA_PRINCIPAL
#: Roles internos con un actor en `actores`, en el orden en que `actor_para` los prefiere.
ROLES_ACTOR = ("bodega", "repartidor", "coordinador", "superadministrador")
#: Payload mínimo de un SINIESTRO de usuario (D-09): valor cobrado en texto decimal y soporte.
PAYLOAD_SINIESTRO: dict[str, Any] = {"valor_cobrado": "0", "soporte": "prueba"}
#: Zona de las pruebas puras: la derivación no consulta el catálogo de zonas.
ZONA_PURA = uuid.UUID(int=301)
#: Observación de los payloads de bodega (BLOQUEADO con motivo OTRO y DESBLOQUEADO la exigen, D-16).
OBSERVACION = "prueba"

Actores = dict[str, uuid.UUID]


def crear_actores(s: Session) -> Actores:
    """Un usuario ACTIVO por rol interno de `ROLES_ACTOR` (el repartidor con ficha activa). No confirma."""
    return {rol: crear_actor(s, rol) for rol in ROLES_ACTOR}


@pytest.fixture
def actores(sesion_lucg: Session) -> Actores:
    """Actores reales (rol → id de app.usuarios) en la transacción de `sesion_lucg`."""
    return crear_actores(sesion_lucg)


def zona_de_catalogo(s: Session) -> uuid.UUID:
    """La primera zona activa de `app.zonas` (sembrada por 0005, una por municipio)."""
    zona: uuid.UUID = s.execute(
        text("select id from app.zonas where activo order by codigo limit 1")
    ).scalar_one()
    return zona


@pytest.fixture
def zona_activa(sesion_lucg: Session) -> uuid.UUID:
    """Una zona activa real del catálogo, para los payloads de bodega."""
    return zona_de_catalogo(sesion_lucg)


def payload_bodega(tipo: TipoEvento, zona: uuid.UUID) -> dict[str, Any]:
    """Payload que exige el servicio (ADR-028): CLASIFICADO {zona_id}, BLOQUEADO {motivo OTRO, observacion},
    DESBLOQUEADO {observacion, zona_id} (la zona por si el envío aún no tiene; siempre la misma). `{}` para
    los demás tipos, así un recorrido de varios tipos lo usa sin distinguir."""
    if tipo is TipoEvento.CLASIFICADO:
        return {"zona_id": str(zona)}
    if tipo is TipoEvento.BLOQUEADO:
        return {"motivo": "OTRO", "observacion": OBSERVACION}
    if tipo is TipoEvento.DESBLOQUEADO:
        return {"observacion": OBSERVACION, "zona_id": str(zona)}
    return {}


@pytest.fixture
def coordinador(actores: Actores) -> uuid.UUID:
    """Actor real de las correcciones (`envios.corregir`), también del reverso de un cargo."""
    return actor_para(actores, TipoEvento.CORRECCION)


def actor_para(actores: Actores, tipo: TipoEvento) -> uuid.UUID:
    """Actor del primer rol de `ROLES_ACTOR` con `PERMISO_EVENTO[tipo]` (la misma fuente del servicio, D-06).

    `KeyError` si el tipo no es de USUARIO (IMILE_*, CARGO_GENERADO) o ningún rol interno lo tiene."""
    roles = PERMISOS[PERMISO_EVENTO[tipo]]
    for rol in ROLES_ACTOR:
        if rol in roles:
            return actores[rol]
    raise KeyError(f"ningún rol interno registra {tipo}")


def nuevo_evento(tipo: TipoEvento, actor: ActorTipo, **kw: Any) -> EventoNuevo:
    """EventoNuevo con id aleatorio y hora del dispositivo actual (aware); `kw` pisa cualquier campo."""
    datos: dict[str, Any] = {
        "id": uuid.uuid4(),
        "tipo": tipo,
        "actor_tipo": actor,
        "hora_dispositivo": datetime.now(UTC),
        **kw,
    }
    return EventoNuevo.model_validate(datos)


def datos_envio(cuenta_id: uuid.UUID, guia: str, **kw: Any) -> DatosEnvioNuevo:
    """Envío nuevo de un aliado: referencia guia_aliado y un bulto con la guía tal cual (D-07)."""
    datos: dict[str, Any] = {
        "cuenta_id": cuenta_id,
        "referencias": [("guia_aliado", guia)],
        "bultos": [guia],
        **kw,
    }
    return DatosEnvioNuevo.model_validate(datos)


# --- envíos de varios bultos (D-01..D-05 de 2.2) ----------------------------------------------------


def envio_dos_bultos(s: Session, cuenta_id: uuid.UUID) -> tuple[uuid.UUID, list[uuid.UUID]]:
    """Envío de dos bultos recibido en bodega por el conector: (envío, ids de bultos en orden de código)."""
    guia = f"GUIA{uuid.uuid4().hex[:10].upper()}"
    r = registrar_evento(
        s,
        nuevo_evento(TipoEvento.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
        envio_nuevo=datos_envio(cuenta_id, guia, bultos=[guia, f"{guia}-2"]),
    )
    return r.envio_id, [b["id"] for b in bultos_detalle(s, r.envio_id)]


def de_usuario(actores: Actores, tipo: TipoEvento, **kw: Any) -> EventoNuevo:
    """Evento USUARIO registrado por el actor real con el permiso del tipo (D-06)."""
    return nuevo_evento(tipo, ActorTipo.USUARIO, actor_id=actor_para(actores, tipo), **kw)


def llevar_a_ruta(
    s: Session, actores: Actores, envio_id: uuid.UUID, bulto_id: uuid.UUID | None = None
) -> None:
    """De RECIBIDO_BODEGA a EN_RUTA por la matriz (CLASIFICADO, ASIGNADO, custodia del repartidor, ruta), con
    la hoja de hoy del repartidor de `actores` (ADR-029 §3). La salida de la hoja se registra una sola vez,
    después de la primera custodia y antes de RUTA_INICIADA (D-02 de 3.3)."""
    zona = zona_de_catalogo(s)
    repartidor = actores["repartidor"]
    hoja = hoja_de(s, repartidor)
    for tipo in (TipoEvento.CLASIFICADO, TipoEvento.ASIGNADO):
        payload = payload_bodega(tipo, zona) | payload_rutas(tipo, hoja)
        ev = de_usuario(actores, tipo, envio_id=envio_id, bulto_id=bulto_id, payload=payload)
        registrar_evento(s, ev)
    for tipo in (TipoEvento.CUSTODIA_REPARTIDOR, TipoEvento.RUTA_INICIADA):
        if tipo is TipoEvento.RUTA_INICIADA:
            registrar_salida_prueba(s, hoja)
        ev = nuevo_evento(
            tipo,
            ActorTipo.USUARIO,
            actor_id=repartidor,
            envio_id=envio_id,
            bulto_id=bulto_id,
            payload=payload_rutas(tipo, hoja),
        )
        registrar_evento(s, ev)


def registrar_novedad(
    s: Session,
    actores: Actores,
    envio_id: uuid.UUID,
    bulto_id: uuid.UUID | None = None,
    *,
    causa: str = "AUSENTE",
    hora: datetime | None = None,
) -> EventoRegistrado:
    """INTENTO_FALLIDO del repartidor de `actores` sobre un bulto EN_RUTA o CON_NOVEDAD (o todo el envío) con
    su hoja de hoy y la `causa`; `hora` es la del dispositivo (ahora por defecto)."""
    repartidor = actores["repartidor"]
    payload = payload_rutas(TipoEvento.INTENTO_FALLIDO, hoja_de(s, repartidor)) | {"causa": causa}
    ev = nuevo_evento(
        TipoEvento.INTENTO_FALLIDO,
        ActorTipo.USUARIO,
        actor_id=repartidor,
        envio_id=envio_id,
        bulto_id=bulto_id,
        payload=payload,
        hora_dispositivo=hora or datetime.now(UTC),
    )
    return registrar_evento(s, ev)


def llevar_a_novedad(
    s: Session,
    actores: Actores,
    envio_id: uuid.UUID,
    bulto_id: uuid.UUID | None = None,
    *,
    causa: str = "AUSENTE",
    hora: datetime | None = None,
) -> EventoRegistrado:
    """De RECIBIDO_BODEGA a CON_NOVEDAD: `llevar_a_ruta` y el INTENTO_FALLIDO del repartidor de `actores`
    con la hoja vigente EN_CURSO y la custodia (D-01 de 3.4)."""
    llevar_a_ruta(s, actores, envio_id, bulto_id)
    return registrar_novedad(s, actores, envio_id, bulto_id, causa=causa, hora=hora)


def retornar_bulto(
    s: Session,
    actores: Actores,
    envio_id: uuid.UUID,
    bulto_id: uuid.UUID | None,
    hoja: "HojaPrueba | None" = None,
) -> EventoRegistrado:
    """RETORNO_BODEGA a la bodega principal (`ubicacion_id`, D-11 de 2.2) por el actor con
    `envios.retornar`; con `hoja`, su `hoja_ruta_id` en el payload. Deja la hoja vigente en None (D-10)."""
    payload = {} if hoja is None else {"hoja_ruta_id": str(hoja.id)}
    ev = de_usuario(
        actores,
        TipoEvento.RETORNO_BODEGA,
        envio_id=envio_id,
        bulto_id=bulto_id,
        ubicacion_id=UBICACION,
        payload=payload,
    )
    return registrar_evento(s, ev)


def entregar_bulto(
    s: Session, actores: Actores, envio_id: uuid.UUID, bulto_id: uuid.UUID | None = None
) -> EventoRegistrado:
    """INTENTO_EXITOSO del repartidor de `actores` sobre un bulto EN_RUTA (o todo el envío, sin `bulto_id`)
    con su hoja de hoy (D-05 de 3.3: entrega por bulto)."""
    repartidor = actores["repartidor"]
    payload = payload_rutas(TipoEvento.INTENTO_EXITOSO, hoja_de(s, repartidor))
    ev = nuevo_evento(
        TipoEvento.INTENTO_EXITOSO,
        ActorTipo.USUARIO,
        actor_id=repartidor,
        envio_id=envio_id,
        bulto_id=bulto_id,
        payload=payload,
    )
    return registrar_evento(s, ev)


_SIN_LICENCIA = text(
    "select not exists (select 1 from jsonb_array_elements(coalesce(documentos, '[]'::jsonb)) d"
    " where d->>'tipo' = 'LICENCIA') from app.repartidores where id = :r"
)


def registrar_salida_prueba(s: Session, hoja: "HojaPrueba | uuid.UUID") -> None:
    """Registra la salida de la hoja ABIERTA por el módulo `hojas_ruta` (la hoja pasa a EN_CURSO; nunca un
    UPDATE de la prueba); con la hoja ya EN_CURSO o CERRADA no hace nada (una sola salida por hoja). Exige
    al menos un bulto EN_PODER_REPARTIDOR en la hoja y un vehículo apto (los de `hoja_de`). La ficha de
    `crear_actor` nace sin documentos: si no tiene licencia, se le da una A2 vigente (como
    `crear_repartidor_con_usuario`). Acepta la `HojaPrueba` o el id de la hoja. Corre con el contexto de la
    sesión; no confirma."""
    hoja_id = hoja if isinstance(hoja, uuid.UUID) else hoja.id
    estado, ficha = s.execute(
        text("select estado::text, repartidor_id from app.hojas_ruta where id = :h"), {"h": hoja_id}
    ).one()
    if estado != "ABIERTA":
        return
    if s.execute(_SIN_LICENCIA, {"r": ficha}).scalar_one():
        licencia = {
            "tipo": "LICENCIA",
            "numero": f"LIC-PRUEBA-{uuid.uuid4().hex[:8].upper()}",
            "categoria": "A2",
            "vence": (hoy_bogota() + timedelta(days=365)).isoformat(),
        }
        s.execute(
            text(
                "update app.repartidores set documentos = coalesce(documentos, '[]'::jsonb)"
                " || jsonb_build_array(cast(:d as jsonb)) where id = :r"
            ),
            {"d": json.dumps(licencia), "r": ficha},
        )
    usuario = s.execute(
        text("select usuario_id from app.repartidores where id = :r"), {"r": ficha}
    ).scalar_one()
    hojas._salida(s, uuid.UUID(str(usuario)), hoja_id, SalidaIn())


@dataclass(frozen=True)
class HojaPrueba:
    """Hoja de ruta sembrada para las pruebas de la hoja vigente (ADR-029 §2). `repartidor_ficha_id` es
    `repartidores.id`, no el usuario de la custodia (Pitfall 12)."""

    id: uuid.UUID
    numero: int
    fecha: date
    repartidor_nombre: str
    vehiculo_placa: str
    vehiculo_id: uuid.UUID
    repartidor_ficha_id: uuid.UUID


_HOJA_PRUEBA = text(
    "select h.id, h.numero, h.fecha, r.nombre, v.placa, h.vehiculo_id, h.repartidor_id"
    " from app.hojas_ruta h join app.repartidores r on r.id = h.repartidor_id"
    " join app.vehiculos v on v.id = h.vehiculo_id where h.id = :h"
)


def _hoja_prueba(s: Session, hoja_id: uuid.UUID) -> HojaPrueba:
    return HojaPrueba(*s.execute(_HOJA_PRUEBA, {"h": hoja_id}).one())


def hoja_de(s: Session, usuario_id: uuid.UUID) -> HojaPrueba:
    """Hoja de hoy (Bogotá) del repartidor con ese usuario: la que ya tenga su ficha o, si no, una ABIERTA
    con un vehículo apto del que la ficha es conductor autorizado (`tests/fabricas_rutas.py`). La misma en
    llamadas repetidas de una prueba; también con la ficha inactiva (la ficha la mira el custodio, no la
    hoja). Escribe con el contexto interno de la sesión (RLS `interno_*` de 0021). No confirma."""
    ficha = s.execute(
        text("select id from app.repartidores where usuario_id = :u"), {"u": usuario_id}
    ).scalar_one()
    hoja = s.execute(
        text("select id from app.hojas_ruta where repartidor_id = :r and fecha = :f"),
        {"r": ficha, "f": hoy_bogota()},
    ).scalar_one_or_none()
    if hoja is None:
        vehiculo = vehiculo_apto(s, conductores=[ficha])
        hoja = crear_hoja(s, repartidor_id=ficha, vehiculo_id=vehiculo, creada_por=usuario_id)
    return _hoja_prueba(s, hoja)


def payload_rutas(tipo: TipoEvento, hoja: HojaPrueba, *, entrega: uuid.UUID | None = None) -> dict[str, Any]:
    """Payload de ADR-029 §3 con la hoja: ASIGNADO {hoja, vehículo, ficha}, DESASIGNADO y REPROGRAMADO
    {hoja} (D-08 de 3.4), CUSTODIA_REPARTIDOR, RUTA_INICIADA, INTENTO_EXITOSO e INTENTO_FALLIDO {hoja,
    vehículo} (D-02 de 3.3, D-01 de 3.4) y TRANSFERENCIA
    {hoja, vehículo, entrega_repartidor_id} (`entrega`, el `usuarios.id` del custodio anterior,
    obligatorio); `{}` para los demás tipos. Los
    orígenes H5 (acta de recogida, troncal) van sin hoja: no lo uses ahí."""
    en_hoja = {"hoja_ruta_id": str(hoja.id), "vehiculo_id": str(hoja.vehiculo_id)}
    if tipo is TipoEvento.ASIGNADO:
        return en_hoja | {"repartidor_id": str(hoja.repartidor_ficha_id)}
    if tipo in (TipoEvento.DESASIGNADO, TipoEvento.REPROGRAMADO):
        return {"hoja_ruta_id": str(hoja.id)}
    if tipo in (
        TipoEvento.CUSTODIA_REPARTIDOR,
        TipoEvento.RUTA_INICIADA,
        TipoEvento.INTENTO_EXITOSO,
        TipoEvento.INTENTO_FALLIDO,
    ):
        return en_hoja
    if tipo is TipoEvento.TRANSFERENCIA:
        if entrega is None:
            raise ValueError("la TRANSFERENCIA con hoja exige el custodio anterior (entrega)")
        return en_hoja | {"entrega_repartidor_id": str(entrega)}
    return {}


def crear_hoja_ruta(s: Session, usuario_repartidor: uuid.UUID, fecha: date | None = None) -> HojaPrueba:
    """Vehículo y hoja ABIERTA del repartidor (por su usuario) con el contexto interno de `s`. No confirma.

    Sin pasar por el módulo `hojas_ruta` (plan 05): solo hace falta una hoja real para la llave foránea de
    `bultos.hoja_ruta_id`; la validación de los payloads de ruta llega en el plan 07.
    """
    placa = f"ZZZ{uuid.uuid4().hex[:6].upper()}"
    repartidor = s.execute(
        text("select id from app.repartidores where usuario_id = :u"), {"u": usuario_repartidor}
    ).scalar_one()
    vehiculo = s.execute(
        text(
            "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo,"
            " categoria_licencia_requerida, soat_vence, rtm_vence, creado_por)"
            " values (:pl, 'MOTO', 30, 'LUCG', 'A2', current_date + 365, current_date + 365, :u) returning id"
        ),
        {"pl": placa, "u": usuario_repartidor},
    ).scalar_one()
    hoja = s.execute(
        text(
            "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
            " values (:r, coalesce(cast(:f as date), (now() at time zone 'America/Bogota')::date), :v, :u)"
            " returning id"
        ),
        {"r": repartidor, "f": fecha, "v": vehiculo, "u": usuario_repartidor},
    ).scalar_one()
    return _hoja_prueba(s, hoja)


def envio_imile_legado(s: Session, cuenta_id: uuid.UUID, codigos: list[str]) -> uuid.UUID:
    """Envío como los del conector IMILE anteriores a 0014 (D-15): IMILE_LLEGADA sin `ubicacion_id` y
    proyección RECIBIDO_BODEGA en BODEGA con `custodia_id` nulo (envío y bultos).

    Exige una sesión sobre la conexión `postgres` con `set local role lucg_api` (como en test_custodia):
    escribe como `postgres`, anuncia el evento (ADR-011, el trigger de la proyección lo exige) y vuelve a
    `lucg_api`. Hora del servidor clock_timestamp() (Pitfall 8)."""
    s.execute(text("reset role"))
    try:
        envio = s.execute(
            text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta_id}
        ).scalar_one()
        for codigo in codigos:
            s.execute(
                text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :k)"),
                {"e": envio, "c": cuenta_id, "k": codigo},
            )
        evento = uuid.uuid4()
        s.execute(
            text(
                "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, hora_dispositivo,"
                " actor_tipo, payload) values (:id, :e, :c, 'IMILE_LLEGADA', clock_timestamp(), :h,"
                " 'CONECTOR', '{}'::jsonb)"
            ),
            {"id": evento, "e": envio, "c": cuenta_id, "h": datetime.now(UTC)},
        )
        s.execute(text("select set_config('app.evento_en_curso', :id, true)"), {"id": str(evento)})
        s.execute(
            text(
                "update app.envios set estado_operativo = 'RECIBIDO_BODEGA', custodia_tipo = 'BODEGA'"
                " where id = :e"
            ),
            {"e": envio},
        )
        s.execute(
            text(
                "update app.bultos set estado = 'RECIBIDO_BODEGA', custodia_tipo = 'BODEGA'"
                " where envio_id = :e"
            ),
            {"e": envio},
        )
        s.execute(text("select set_config('app.evento_en_curso', '', true)"))
    finally:
        s.execute(text("set local role lucg_api"))
    return uuid.UUID(str(envio))


@dataclass(frozen=True)
class EventoSembrado:
    """Un evento de `sembrar_envio`: `bulto` es el índice del bulto (None = del envío); `servidor` va en
    `payload._servidor` (marca de hora descartada, conflicto); `hora_servidor` por defecto = `hora`;
    `payload`: el resto del payload (p. ej. la CORRECCION de conflicto de 3.5)."""

    tipo: TipoEvento
    hora: datetime
    bulto: int | None = None
    servidor: dict[str, Any] | None = None
    hora_servidor: datetime | None = None
    payload: dict[str, Any] | None = None


def sembrar_envio(
    s: Session,
    cuenta_id: uuid.UUID,
    eventos: list[EventoSembrado],
    *,
    estado: EstadoOperativo,
    fecha_limite: datetime | None = None,
    bultos: int = 1,
) -> uuid.UUID:
    """Envío con eventos insertados tal cual (sin `registrar_evento`) para las lecturas de seguimiento y
    entregas: horas del pasado o del futuro, marcas del servidor y estados sin recorrer la matriz.

    Corre como `lucg_api` en el contexto interno de la sesión: el ENVIO_CREADO ancla (clock_timestamp(),
    ADR-011) anuncia la proyección (`estado`, `fecha_limite`) y después se insertan los eventos pedidos."""
    envio = uuid.UUID(
        str(
            s.execute(
                text("insert into app.envios (cuenta_id) values (:c) returning id"), {"c": cuenta_id}
            ).scalar_one()
        )
    )
    ids = [
        uuid.UUID(
            str(
                s.execute(
                    text(
                        "insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :k)"
                        " returning id"
                    ),
                    {"e": envio, "c": cuenta_id, "k": f"B{i}-{uuid.uuid4().hex[:8]}"},
                ).scalar_one()
            )
        )
        for i in range(bultos)
    ]
    insertar = text(
        "insert into app.eventos (id, envio_id, cuenta_id, bulto_id, tipo, hora_servidor, hora_dispositivo,"
        " actor_tipo, payload) values (:id, :e, :c, :b, cast(:t as app.tipo_evento),"
        " coalesce(:hs, clock_timestamp()), :hd, 'CONECTOR', cast(:p as jsonb))"
    )
    ancla = uuid.uuid4()
    s.execute(
        insertar,
        {
            "id": ancla,
            "e": envio,
            "c": cuenta_id,
            "b": None,
            "t": "ENVIO_CREADO",
            "hs": None,
            "hd": None,
            "p": "{}",
        },
    )
    s.execute(text("select set_config('app.evento_en_curso', :id, true)"), {"id": str(ancla)})
    s.execute(
        text(
            "update app.envios set estado_operativo = cast(:s as app.estado_operativo), fecha_limite = :f"
            " where id = :e"
        ),
        {"s": estado.value, "f": fecha_limite, "e": envio},
    )
    s.execute(text("select set_config('app.evento_en_curso', '', true)"))
    for ev in eventos:
        payload = {**(ev.payload or {}), **({} if ev.servidor is None else {"_servidor": ev.servidor})}
        s.execute(
            insertar,
            {
                "id": uuid.uuid4(),
                "e": envio,
                "c": cuenta_id,
                "b": None if ev.bulto is None else ids[ev.bulto],
                "t": ev.tipo.value,
                "hs": ev.hora_servidor or ev.hora,
                "hd": ev.hora,
                "p": json.dumps(payload),
            },
        )
    return envio


# --- lectura de lo guardado ------------------------------------------------------------------------


def eventos_aplicables(s: Session, envio_id: uuid.UUID) -> list[EventoAplicable]:
    """Eventos guardados del envío en el orden de la derivación (hora_servidor, id)."""
    filas = s.execute(
        text(
            "select id, tipo, actor_tipo, hora_servidor, actor_id, ubicacion_id, payload, bulto_id"
            " from app.eventos where envio_id = :id order by hora_servidor, id"
        ),
        {"id": envio_id},
    ).mappings()
    return [
        EventoAplicable(
            id=f["id"],
            tipo=TipoEvento(f["tipo"]),
            actor_tipo=ActorTipo(f["actor_tipo"]),
            hora_servidor=f["hora_servidor"],
            actor_id=f["actor_id"],
            ubicacion_id=f["ubicacion_id"],
            payload=f["payload"],
            bulto_id=f["bulto_id"],
        )
        for f in filas
    ]


def proyeccion_guardada(s: Session, envio_id: uuid.UUID) -> Proyeccion:
    """Proyección tal como quedó en la fila de `app.envios`."""
    e = s.execute(text("select * from app.envios where id = :id"), {"id": envio_id}).mappings().one()
    return Proyeccion(
        EstadoOperativo(e["estado_operativo"]),
        TipoCustodia(e["custodia_tipo"]),
        e["custodia_id"],
        EstadoRecaudo(e["estado_recaudo"]),
        EstadoFacturacion(e["estado_facturacion"]),
        frozenset(e["marcas"]),
    )


def bultos_guardados(s: Session, envio_id: uuid.UUID) -> list[tuple[Any, ...]]:
    """(estado, custodia_tipo, custodia_id) de cada bulto del envío, ordenados por código."""
    sql = "select estado, custodia_tipo, custodia_id from app.bultos where envio_id = :id order by codigo"
    return [tuple(b) for b in s.execute(text(sql), {"id": envio_id})]


def bultos_detalle(s: Session, envio_id: uuid.UUID) -> list[dict[str, Any]]:
    """id, codigo, estado, custodia_tipo, custodia_id y hoja_ruta_id de cada bulto, en orden (codigo, id)
    (D-01)."""
    sql = (
        "select id, codigo, estado::text as estado, custodia_tipo::text as custodia_tipo, custodia_id,"
        " hoja_ruta_id from app.bultos where envio_id = :id order by codigo, id"
    )
    return [dict(b) for b in s.execute(text(sql), {"id": envio_id}).mappings()]


def derivar_guardado(s: Session, envio_id: uuid.UUID) -> ProyeccionEnvio:
    """`derivar_envio` sobre los bultos y eventos guardados del envío (D-05)."""
    monto = s.execute(
        text("select monto_recaudo from app.envios where id = :id"), {"id": envio_id}
    ).scalar_one()
    bultos = [(b["id"], b["codigo"]) for b in bultos_detalle(s, envio_id)]
    return derivar_envio(bultos, eventos_aplicables(s, envio_id), monto_recaudo=monto)


def comparar_con_derivacion(s: Session, envio_id: uuid.UUID) -> None:
    """D-05: cada bulto guardado (con su hoja vigente, ADR-029 §2) y la fila del envío son iguales a
    `derivar_envio` sobre lo guardado."""
    derivada = derivar_guardado(s, envio_id)
    assert [
        (b["id"], b["estado"], b["custodia_tipo"], b["custodia_id"], b["hoja_ruta_id"])
        for b in bultos_detalle(s, envio_id)
    ] == [
        (b.id, b.estado.value if b.estado else None, b.custodia_tipo.value, b.custodia_id, b.hoja_ruta_id)
        for b in derivada.bultos
    ]
    assert proyeccion_guardada(s, envio_id) == derivada.como_proyeccion()
    zona = s.execute(text("select zona_id from app.envios where id = :id"), {"id": envio_id}).scalar_one()
    assert zona == derivada.zona_id, "la zona guardada no es la derivada (ADR-028 §1)"


# --- datos de seguimiento compartidos por módulo (ver `conexion_compartida` en tests/conftest.py) ---------


def _cuenta_con_fixtures(con: Connection, *nombres: str) -> uuid.UUID:
    with sesion_en(con) as s:
        cuenta = crear_cuenta_imile(s)
        importar_todas(s, cuenta, *nombres)
    return cuenta


@pytest.fixture(scope="module")
def cuenta_todo(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> uuid.UUID:
    """Cuenta IMILE (`PLAZO_IMILE`) con llegada, entregas del día y entregas del mes importadas."""
    return _cuenta_con_fixtures(conexion_compartida, *ARCHIVOS_FIXTURES)


@pytest.fixture(scope="module")
def cuenta_dos(conexion_compartida: Connection, storage_compartido: dict[str, bytes]) -> uuid.UUID:
    """Cuenta IMILE (`PLAZO_IMILE`) con llegada y entregas del día importadas."""
    return _cuenta_con_fixtures(conexion_compartida, *ARCHIVOS_FIXTURES[:2])
