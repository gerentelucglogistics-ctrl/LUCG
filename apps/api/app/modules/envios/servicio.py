"""registrar_evento: único escritor de eventos y de la proyección (regla 3; D-01, D-03..D-07, D-11, D-12).

Contrato de transacción: todo ocurre dentro de la transacción de la sesión recibida; no hace commit propio.
La sesión trae el contexto RLS (`app.set_contexto`); sin contexto interno el envío no es visible para
`FOR UPDATE` y el resultado es EnvioNoEncontrado (404).

Orden (RESEARCH, Patrón 4):
1. `bulto_id` → EventoPorBultoNoSoportado (D-06); sin `envio_id` ni `envio_nuevo` → PayloadInvalido.
2. Idempotencia temprana (D-11): si el id ya existe, duplicado o EventoIdReutilizado ANTES de crear o validar
   nada, así un reenvío nunca crea un envío ni falla como transición inválida.
3. En un SAVEPOINT (cualquier error lo revierte: no queda envío, bulto, referencia ni evento; D-05):
   creación serializada por `pg_advisory_xact_lock` (cuenta, tipo y valor de la primera referencia), bloqueo
   `FOR UPDATE` del envío (D-04), idempotencia otra vez (red ante carreras), reglas del contrato vigente,
   `aplicar`, INSERT del evento y UPDATE de la proyección del envío y de todos sus bultos (D-06),
   anunciando el evento en `app.evento_en_curso` (D-02) y limpiándolo al terminar.
   CORRECCION (D-09, D-10): `corrige_evento_id` se toma de la columna o del payload (deben coincidir) antes de
   la idempotencia; tras ella, rol interno coordinador o superadministrador (CorreccionSinPermiso, 403, sin
   escribir nada); en el savepoint, payload validado (`leer_correccion`), el evento corregido debe ser del
   mismo envío (CorreccionInvalida) y una fila en `app.auditoria` con la proyección antes y después y el
   motivo.
4. Carreras: si el id aparece con el envío bloqueado o el INSERT choca con la PK de eventos, el savepoint se
   revierte (no queda el envío recién creado) y se resuelve como en el paso 2; si el id no es visible (otra
   cuenta), EventoIdReutilizado. Si al crear el envío una referencia o un bulto ya es de otro envío de la
   cuenta (unicidad por cuenta), CodigoDeOtroEnvio (409); se detecta por la restricción, sin consulta previa,
   así no hay ventana de carrera ni depende de lo que la RLS deje ver.

Decisiones:
- `hora_servidor` = greatest(clock_timestamp(), última del envío + 1 µs), calculada con el envío bloqueado:
  estrictamente creciente por envío aunque haya varios eventos en una transacción (D-03, Pitfall 2).
- Contrato vigente: el de la fecha de Bogotá del registro. Reglas mal tipadas (las rechaza
  `calcular_fecha_limite` o `evento_facturable` fuera del catálogo) → ReglasContratoInvalidas (409): la
  solicitud es válida y lo que falla es la configuración del contrato; nunca un 500.
- `fecha_limite` se fija cuando IMILE_LLEGADA crea el envío (A6), desde `hora_dispositivo` (Scan Time) o, si
  falta, `hora_servidor`. Ninguna condición depende del nombre de la cuenta (D-07 de 0.4).
- Lo que agrega el servidor al payload va bajo `_servidor` y no participa en la comparación de idempotencia
  (Pitfall 4); tampoco `hora_servidor`. El payload se compara con igualdad de jsonb en Postgres (los números
  se normalizan) y, si llega `envio_nuevo`, su primera referencia debe ser del envío del evento guardado.
"""

import json
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.envios.derivacion import (
    EVENTO_FACTURABLE_DEFECTO,
    EventoAplicable,
    Proyeccion,
    aplicar,
    inicial,
    leer_correccion,
)
from app.modules.envios.errores import (
    CodigoDeOtroEnvio,
    CorreccionInvalida,
    CorreccionSinPermiso,
    EnvioNoEncontrado,
    EventoIdReutilizado,
    EventoPorBultoNoSoportado,
    PayloadInvalido,
    ReglasContratoInvalidas,
)
from app.modules.envios.esquemas import (
    CLAVE_SERVIDOR,
    DatosEnvioNuevo,
    EventoNuevo,
    EventoRegistrado,
    serializar_json,
)
from app.modules.envios.estados import (
    EstadoFacturacion,
    EstadoOperativo,
    EstadoRecaudo,
    TipoCustodia,
    TipoEvento,
)
from app.modules.envios.plazos import calcular_fecha_limite


@dataclass(frozen=True)
class _EnvioBloqueado:
    id: uuid.UUID
    cuenta_id: uuid.UUID
    proyeccion: Proyeccion


def registrar_evento(
    s: Session, ev: EventoNuevo, *, envio_nuevo: DatosEnvioNuevo | None = None
) -> EventoRegistrado:
    """Registra un evento y actualiza la proyección del envío y sus bultos en la transacción de `s`."""
    if ev.bulto_id is not None:
        raise EventoPorBultoNoSoportado()
    if ev.envio_id is None and envio_nuevo is None:
        raise PayloadInvalido("El evento necesita envio_id o los datos del envío nuevo")
    if ev.tipo is TipoEvento.CORRECCION:
        ev = _con_corrige_evento_id(ev)

    existente = _evento_existente(s, ev.id)
    if existente is not None:
        return _duplicado(s, existente, ev, envio_nuevo)
    if ev.tipo is TipoEvento.CORRECCION:
        _exigir_rol_correccion(s)

    try:
        return _registrar(s, ev, envio_nuevo)
    except _YaRegistrado:
        pass
    except IntegrityError as e:
        if _restriccion(e) in _UNICAS_DE_CODIGO:
            raise CodigoDeOtroEnvio() from None
        if _restriccion(e) != _PK_EVENTOS:
            raise
    # Carrera: otra transacción registró el id entre la idempotencia temprana y el INSERT. El savepoint ya
    # se revirtió (no queda el envío que se hubiera creado); se resuelve como reenvío con lo guardado.
    existente = _evento_existente(s, ev.id)
    if existente is None:  # el id existe pero la RLS no lo deja ver: es de otra cuenta
        raise EventoIdReutilizado(ev.id)
    return _duplicado(s, existente, ev, envio_nuevo)


class _YaRegistrado(Exception):
    """Interna: el id del evento apareció con el envío bloqueado; revierte el savepoint al propagarse."""


_PK_EVENTOS = "eventos_pkey"
# Unicidad por cuenta de referencias y códigos de bulto: chocar al crear el envío es un error de dominio.
_UNICAS_DE_CODIGO = frozenset(
    {"referencias_externas_cuenta_id_tipo_valor_key", "bultos_cuenta_id_codigo_key"}
)


def _restriccion(e: IntegrityError) -> str | None:
    diag = getattr(e.orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def _registrar(s: Session, ev: EventoNuevo, envio_nuevo: DatosEnvioNuevo | None) -> EventoRegistrado:
    """Paso 3: todo en un SAVEPOINT; cualquier excepción (incluida _YaRegistrado) lo revierte (D-05)."""
    with s.begin_nested():
        envio_id = _resolver_o_crear(s, ev, envio_nuevo) if envio_nuevo is not None else ev.envio_id
        assert envio_id is not None  # garantizado por la validación de registrar_evento
        envio = _bloquear(s, envio_id)
        if _evento_existente(s, ev.id) is not None:  # con el envío bloqueado: otra transacción pudo ganarnos
            raise _YaRegistrado()

        reglas = _reglas_vigentes(s, envio.cuenta_id)
        hora = _hora_servidor(s, envio.id)
        correccion = leer_correccion(ev.payload) if ev.tipo is TipoEvento.CORRECCION else None
        if correccion is not None and ev.corrige_evento_id is not None:
            _exigir_evento_del_envio(s, ev.corrige_evento_id, envio.id)
        resultado = aplicar(envio.proyeccion, _aplicable(ev, hora), evento_facturable=_facturable(reglas))
        nueva = resultado.proyeccion
        assert nueva.estado is not None  # aplicar siempre deja un estado o lanza
        fecha_limite = (
            _fecha_limite(ev.hora_dispositivo or hora, reglas)
            if envio.proyeccion.estado is None and ev.tipo is TipoEvento.IMILE_LLEGADA
            else None
        )

        payload = dict(ev.payload)
        if resultado.conflicto is not None:
            payload[CLAVE_SERVIDOR] = {"conflicto": resultado.conflicto, "estado_actual": nueva.estado.value}
        _insertar_evento(s, ev, envio, hora, payload)
        _actualizar_proyeccion(s, envio.id, nueva, fecha_limite, ev.id)
        if correccion is not None:
            _auditar_correccion(s, ev, envio, nueva, correccion.motivo)

    return EventoRegistrado(
        evento_id=ev.id,
        envio_id=envio.id,
        hora_servidor=hora,
        duplicado=False,
        conflicto=resultado.conflicto,
        estado_operativo=nueva.estado,
        marcas=sorted(nueva.marcas),
    )


# --- CORRECCION (D-09, D-10) -----------------------------------------------------------------------


def _con_corrige_evento_id(ev: EventoNuevo) -> EventoNuevo:
    """`corrige_evento_id` puede llegar en la columna o en el payload; si vienen ambos deben coincidir.

    Se normaliza antes de la idempotencia para que la columna guardada y la del reenvío se comparen igual.
    """
    valor = ev.payload.get("corrige_evento_id")
    if valor is None:
        return ev
    try:
        en_payload = uuid.UUID(str(valor))
    except ValueError:
        raise CorreccionInvalida("corrige_evento_id no es un UUID válido") from None
    if ev.corrige_evento_id not in (None, en_payload):
        raise CorreccionInvalida("corrige_evento_id del evento y del payload no coinciden")
    return ev.model_copy(update={"corrige_evento_id": en_payload})


def _exigir_rol_correccion(s: Session) -> None:
    """D-10: solo usuarios internos coordinador o superadministrador (A4: «admin» = superadministrador)."""
    permitido: bool = s.execute(
        text(
            "select coalesce(app.es_interno() and"
            " (app.tiene_rol('coordinador') or app.tiene_rol('superadministrador')), false)"
        )
    ).scalar_one()
    if not permitido:
        raise CorreccionSinPermiso()


def _exigir_evento_del_envio(s: Session, evento_id: uuid.UUID, envio_id: uuid.UUID) -> None:
    """El evento corregido debe ser del mismo envío (T-01.1-25); otro envío o inexistente: 422."""
    existe = s.execute(
        text("select exists (select 1 from app.eventos where id = :id and envio_id = :e)"),
        {"id": evento_id, "e": envio_id},
    ).scalar_one()
    if not existe:
        raise CorreccionInvalida(f"corrige_evento_id {evento_id} no es un evento de este envío")


def _proyeccion_json(p: Proyeccion) -> str:
    return json.dumps(
        {
            "estado": p.estado.value if p.estado is not None else None,
            "custodia_tipo": p.custodia_tipo.value,
            "custodia_id": p.custodia_id,
            "estado_recaudo": p.estado_recaudo.value,
            "estado_facturacion": p.estado_facturacion.value,
            "marcas": sorted(p.marcas),
        },
        default=str,
    )


def _auditar_correccion(
    s: Session, ev: EventoNuevo, envio: _EnvioBloqueado, nueva: Proyeccion, motivo: str
) -> None:
    """D-09: rastro con la proyección antes y después, en la misma transacción del evento."""
    s.execute(
        text(
            "insert into app.auditoria"
            " (actor_id, accion, objeto, objeto_id, valor_anterior, valor_nuevo, motivo)"
            " values (:actor, 'CORRECCION', 'envios', :envio, cast(:antes as jsonb),"
            " cast(:despues as jsonb), :motivo)"
        ),
        {
            "actor": ev.actor_id,
            "envio": envio.id,
            "antes": _proyeccion_json(envio.proyeccion),
            "despues": _proyeccion_json(nueva),
            "motivo": motivo,
        },
    )


# --- idempotencia (D-11) ---------------------------------------------------------------------------


def _evento_existente(s: Session, evento_id: uuid.UUID) -> Any:
    return (
        s.execute(
            text(
                "select envio_id, bulto_id, tipo::text as tipo, actor_tipo::text as actor_tipo, actor_id,"
                " hora_dispositivo, hora_servidor, ubicacion_id, coordenadas[0] as cx, coordenadas[1] as cy,"
                " dispositivo_id, payload, corrige_evento_id"
                " from app.eventos where id = :id"
            ),
            {"id": evento_id},
        )
        .mappings()
        .one_or_none()
    )


def _iso(hora: datetime | None) -> str | None:
    return hora.astimezone(UTC).isoformat() if hora is not None else None


def _huella(contenido: Mapping[str, Any]) -> str:
    """JSON canónico (mismo criterio que core/idempotency.py)."""
    return json.dumps(contenido, sort_keys=True, separators=(",", ":"), default=str)


def _contenido_guardado(fila: Any) -> dict[str, Any]:
    coordenadas = [fila["cx"], fila["cy"]] if fila["cx"] is not None else None
    return {
        "envio_id": fila["envio_id"],
        "bulto_id": fila["bulto_id"],
        "tipo": fila["tipo"],
        "actor_tipo": fila["actor_tipo"],
        "actor_id": fila["actor_id"],
        "hora_dispositivo": _iso(fila["hora_dispositivo"]),
        "ubicacion_id": fila["ubicacion_id"],
        "coordenadas": coordenadas,
        "dispositivo_id": fila["dispositivo_id"],
        "corrige_evento_id": fila["corrige_evento_id"],
    }


def _contenido_entrada(ev: EventoNuevo, envio_guardado: uuid.UUID) -> dict[str, Any]:
    # Sin envio_id (el conector reenvía con envio_nuevo) el envío lo identifica la primera referencia, que
    # `_mismo_contenido` compara aparte contra las referencias del envío guardado.
    return {
        "envio_id": ev.envio_id or envio_guardado,
        "bulto_id": ev.bulto_id,
        "tipo": ev.tipo.value,
        "actor_tipo": ev.actor_tipo.value,
        "actor_id": ev.actor_id,
        "hora_dispositivo": _iso(ev.hora_dispositivo),
        "ubicacion_id": ev.ubicacion_id,
        "coordenadas": list(ev.coordenadas) if ev.coordenadas is not None else None,
        "dispositivo_id": ev.dispositivo_id,
        "corrige_evento_id": ev.corrige_evento_id,
    }


def _mismo_contenido(s: Session, fila: Any, ev: EventoNuevo, d: DatosEnvioNuevo | None) -> bool:
    if _huella(_contenido_guardado(fila)) != _huella(_contenido_entrada(ev, fila["envio_id"])):
        return False
    if d is not None:
        # El envío que identifica envio_nuevo (cuenta + primera referencia) debe ser el del evento guardado.
        tipo, valor = d.referencias[0]
        mismo_envio = s.execute(
            text(
                "select exists (select 1 from app.referencias_externas"
                " where envio_id = :e and cuenta_id = :c and tipo = :t and valor = :v)"
            ),
            {"e": fila["envio_id"], "c": d.cuenta_id, "t": tipo, "v": valor},
        ).scalar_one()
        if not mismo_envio:
            return False
    # El payload se compara en Postgres: JSONB normaliza los números (1e20 vuelve como
    # 100000000000000000000) y el texto no coincidiría. `_servidor` no participa (Pitfall 4).
    igual: bool = s.execute(
        text("select (payload - :clave) = cast(:p as jsonb) from app.eventos where id = :id"),
        {"clave": CLAVE_SERVIDOR, "p": serializar_json(ev.payload), "id": ev.id},
    ).scalar_one()
    return igual


def _duplicado(s: Session, fila: Any, ev: EventoNuevo, d: DatosEnvioNuevo | None) -> EventoRegistrado:
    if not _mismo_contenido(s, fila, ev, d):
        raise EventoIdReutilizado(ev.id)
    envio = (
        s.execute(
            text("select estado_operativo::text as estado, marcas from app.envios where id = :id"),
            {"id": fila["envio_id"]},
        )
        .mappings()
        .one()
    )
    servidor = fila["payload"].get(CLAVE_SERVIDOR) or {}
    return EventoRegistrado(
        evento_id=ev.id,
        envio_id=fila["envio_id"],
        hora_servidor=fila["hora_servidor"],
        duplicado=True,
        conflicto=servidor.get("conflicto"),
        estado_operativo=EstadoOperativo(envio["estado"]),
        marcas=sorted(envio["marcas"]),
    )


# --- envío: creación y bloqueo (D-04, D-07) --------------------------------------------------------


def _resolver_o_crear(s: Session, ev: EventoNuevo, d: DatosEnvioNuevo) -> uuid.UUID:
    """Envío de la cuenta con la primera referencia; si no existe, lo crea con la proyección inicial.

    `envio_nuevo` solo se aplica al crear: si el envío ya existe, sus demás referencias, bultos y datos
    se ignoran (no se concilian; eso lo decide el conector de la fase 1.2).
    """
    tipo, valor = d.referencias[0]
    s.execute(
        text("select pg_advisory_xact_lock(hashtextextended(:clave, 0))"),
        {"clave": f"{d.cuenta_id}:{tipo}:{valor}"},
    )
    encontrado = s.execute(
        text(
            "select envio_id from app.referencias_externas where cuenta_id = :c and tipo = :t and valor = :v"
        ),
        {"c": d.cuenta_id, "t": tipo, "v": valor},
    ).scalar_one_or_none()
    if encontrado is not None:
        envio_id = uuid.UUID(str(encontrado))
    else:
        envio_id = _crear_envio(s, d)
    if ev.envio_id is not None and ev.envio_id != envio_id:
        raise PayloadInvalido("envio_id no corresponde al envío de la referencia")
    return envio_id


def _crear_envio(s: Session, d: DatosEnvioNuevo) -> uuid.UUID:
    """INSERT con la proyección por defecto (el trigger de D-02 lo exige); el primer evento la fija."""
    envio_id = uuid.UUID(
        str(
            s.execute(
                text(
                    "insert into app.envios (cuenta_id, destinatario, direccion, municipio_codigo, servicio,"
                    " monto_recaudo, valor_declarado, estado_recaudo)"
                    " values (:c, cast(:dest as jsonb), :dir, :mun, :serv, :monto, :valor,"
                    " cast(:recaudo as app.estado_recaudo)) returning id"
                ),
                {
                    "c": d.cuenta_id,
                    "dest": serializar_json(d.destinatario),
                    "dir": d.direccion,
                    "mun": d.municipio_codigo,
                    "serv": d.servicio,
                    "monto": d.monto_recaudo,
                    "valor": d.valor_declarado,
                    # El trigger de D-02 exige el recaudo inicial que corresponde al monto.
                    "recaudo": inicial(d.monto_recaudo).estado_recaudo.value,
                },
            ).scalar_one()
        )
    )
    s.execute(
        text(
            "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor) values (:e, :c, :t, :v)"
        ),
        [{"e": envio_id, "c": d.cuenta_id, "t": t, "v": v} for t, v in d.referencias],
    )
    # D-07: el código del bulto es el del origen tal cual; nunca se reetiqueta.
    s.execute(
        text("insert into app.bultos (envio_id, cuenta_id, codigo) values (:e, :c, :cod)"),
        [{"e": envio_id, "c": d.cuenta_id, "cod": codigo} for codigo in d.bultos],
    )
    return envio_id


def _bloquear(s: Session, envio_id: uuid.UUID) -> _EnvioBloqueado:
    fila = (
        s.execute(
            text(
                "select e.cuenta_id, e.monto_recaudo, e.estado_operativo::text as estado,"
                " e.custodia_tipo::text as custodia_tipo, e.custodia_id,"
                " e.estado_recaudo::text as estado_recaudo, e.estado_facturacion::text as estado_facturacion,"
                " e.marcas, exists (select 1 from app.eventos v where v.envio_id = e.id) as tiene_eventos"
                " from app.envios e where e.id = :id for update of e"
            ),
            {"id": envio_id},
        )
        .mappings()
        .one_or_none()
    )
    if fila is None:  # no existe o la RLS no lo deja ver ni bloquear
        raise EnvioNoEncontrado(envio_id)
    cuenta_id = uuid.UUID(str(fila["cuenta_id"]))
    if not fila["tiene_eventos"]:
        # Antes del primer evento el estado es None, aunque la columna diga GUIA_CREADA.
        monto: Decimal | None = fila["monto_recaudo"]
        return _EnvioBloqueado(envio_id, cuenta_id, inicial(monto))
    proyeccion = Proyeccion(
        EstadoOperativo(fila["estado"]),
        TipoCustodia(fila["custodia_tipo"]),
        fila["custodia_id"],
        EstadoRecaudo(fila["estado_recaudo"]),
        EstadoFacturacion(fila["estado_facturacion"]),
        frozenset(fila["marcas"]),
    )
    return _EnvioBloqueado(envio_id, cuenta_id, proyeccion)


# --- reglas del contrato ---------------------------------------------------------------------------


def _reglas_vigentes(s: Session, cuenta_id: uuid.UUID) -> Mapping[str, Any]:
    """Reglas del contrato vigente en la fecha de Bogotá; sin contrato, {} (defaults del dominio)."""
    reglas = s.execute(
        text(
            "select reglas from app.contratos where cuenta_id = :c"
            " and vigente_desde <= (now() at time zone 'America/Bogota')::date"
            " and (vigente_hasta is null or vigente_hasta >= (now() at time zone 'America/Bogota')::date)"
            " order by vigente_desde desc limit 1"
        ),
        {"c": cuenta_id},
    ).scalar_one_or_none()
    if reglas is None:
        return {}
    if not isinstance(reglas, Mapping):
        raise ReglasContratoInvalidas("las reglas deben ser un objeto JSON")
    return reglas


def _facturable(reglas: Mapping[str, Any]) -> str:
    valor = reglas.get("evento_facturable", EVENTO_FACTURABLE_DEFECTO)
    if not isinstance(valor, str) or valor not in EstadoOperativo.__members__:
        raise ReglasContratoInvalidas(f"evento_facturable no es un estado operativo: {valor!r}")
    return str(valor)


def _fecha_limite(llegada: datetime, reglas: Mapping[str, Any]) -> datetime | None:
    try:
        return calcular_fecha_limite(llegada, reglas)
    except ValueError as e:
        raise ReglasContratoInvalidas(str(e)) from None


# --- escritura -------------------------------------------------------------------------------------


def _hora_servidor(s: Session, envio_id: uuid.UUID) -> datetime:
    """Estrictamente creciente por envío (D-03, Pitfall 2); segura porque el envío está bloqueado."""
    hora: datetime = s.execute(
        text(
            "select greatest(clock_timestamp(),"
            " (select max(hora_servidor) from app.eventos where envio_id = :e) + interval '1 microsecond')"
        ),
        {"e": envio_id},
    ).scalar_one()
    return hora


def _aplicable(ev: EventoNuevo, hora: datetime) -> EventoAplicable:
    return EventoAplicable(
        id=ev.id,
        tipo=ev.tipo,
        actor_tipo=ev.actor_tipo,
        hora_servidor=hora,
        actor_id=ev.actor_id,
        ubicacion_id=ev.ubicacion_id,
        payload=ev.payload,
    )


def _insertar_evento(
    s: Session, ev: EventoNuevo, envio: _EnvioBloqueado, hora: datetime, payload: Mapping[str, Any]
) -> None:
    cx, cy = ev.coordenadas if ev.coordenadas is not None else (None, None)
    s.execute(
        text(
            "insert into app.eventos (id, envio_id, bulto_id, cuenta_id, tipo, hora_servidor,"
            " hora_dispositivo, actor_tipo, actor_id, ubicacion_id, coordenadas, dispositivo_id, payload,"
            " corrige_evento_id)"
            " values (:id, :envio, null, :cuenta, cast(:tipo as app.tipo_evento), :hora, :hd,"
            " cast(:actor as app.actor_tipo), :actor_id, :ubicacion,"
            " point(cast(:cx as float8), cast(:cy as float8)), :disp, cast(:payload as jsonb), :corrige)"
        ),
        {
            "id": ev.id,
            "envio": envio.id,
            "cuenta": envio.cuenta_id,
            "tipo": ev.tipo.value,
            "hora": hora,
            "hd": ev.hora_dispositivo,
            "actor": ev.actor_tipo.value,
            "actor_id": ev.actor_id,
            "ubicacion": ev.ubicacion_id,
            "cx": cx,
            "cy": cy,
            "disp": ev.dispositivo_id,
            "payload": serializar_json(payload),
            "corrige": ev.corrige_evento_id,
        },
    )


def _actualizar_proyeccion(
    s: Session, envio_id: uuid.UUID, p: Proyeccion, fecha_limite: datetime | None, evento_id: uuid.UUID
) -> None:
    """D-01 y D-06: envío y todos sus bultos al mismo estado y custodia, con el evento anunciado (D-02)."""
    assert p.estado is not None
    s.execute(text("select set_config('app.evento_en_curso', :id, true)"), {"id": str(evento_id)})
    try:
        s.execute(
            text(
                "update app.envios set estado_operativo = cast(:estado as app.estado_operativo),"
                " custodia_tipo = cast(:ct as app.tipo_custodia), custodia_id = :cid,"
                " estado_recaudo = cast(:recaudo as app.estado_recaudo),"
                " estado_facturacion = cast(:facturacion as app.estado_facturacion), marcas = :marcas,"
                " fecha_limite = coalesce(cast(:fl as timestamptz), fecha_limite)"
                " where id = :id"
            ),
            {
                "id": envio_id,
                "estado": p.estado.value,
                "ct": p.custodia_tipo.value,
                "cid": p.custodia_id,
                "recaudo": p.estado_recaudo.value,
                "facturacion": p.estado_facturacion.value,
                "marcas": sorted(p.marcas),
                "fl": fecha_limite,
            },
        )
        s.execute(
            text(
                "update app.bultos set estado = cast(:estado as app.estado_operativo),"
                " custodia_tipo = cast(:ct as app.tipo_custodia), custodia_id = :cid where envio_id = :id"
            ),
            {"id": envio_id, "estado": p.estado.value, "ct": p.custodia_tipo.value, "cid": p.custodia_id},
        )
    finally:
        # Sin esto, otro UPDATE de la proyección en la misma transacción pasaría el trigger (D-02).
        s.execute(text("select set_config('app.evento_en_curso', '', true)"))
