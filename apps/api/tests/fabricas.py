"""Fábricas de cuentas y contratos y el contexto RLS de las pruebas (módulo normal, se importa arriba).

No importa `app`: tests/conftest.py fija el entorno antes de cargarla y puede importar este módulo primero.
"""

import json
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

#: Contexto RLS con que empieza cada prueba con `sesion_lucg`.
CONTEXTO_COORDINADOR = {"t": "lucg", "o": None, "r": ["coordinador"]}
#: Reglas del contrato de las cuentas IMILE de prueba: plazo de 2 días con corte a fin de día.
PLAZO_IMILE = {"plazo_dias": 2, "plazo_corte": "fin_de_dia"}
#: Id de la bodega principal APARTADO sembrada por la migración 0014 (D-11). Solo pruebas: `app/` la busca
#: por `principal`, nunca por id.
BODEGA_PRINCIPAL = uuid.UUID("b0de9a00-0000-4000-8000-000000000001")


def fijar_contexto(
    s: Session,
    org_tipo: str,
    org_id: uuid.UUID | None,
    roles: list[str],
    usuario_id: uuid.UUID | None = None,
) -> None:
    s.execute(
        text("select app.set_contexto(:t, :o, :r, :u)"),
        {"t": org_tipo, "o": org_id, "r": roles, "u": usuario_id},
    )


def crear_usuario(
    s: Session,
    roles: list[str],
    *,
    org_tipo: str = "lucg",
    cuenta_id: uuid.UUID | None = None,
    estado: str = "ACTIVO",
    usuario_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Fila de app.usuarios (la fuente de roles y estado desde D-01). No confirma."""
    usuario = usuario_id or uuid.uuid4()
    s.execute(
        text(
            "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
            " values (:i, :o, :c, 'Usuario de prueba', :r, :e)"
        ),
        {"i": usuario, "o": org_tipo, "c": cuenta_id, "r": roles, "e": estado},
    )
    return usuario


def crear_bodega(
    s: Session,
    *,
    codigo: str,
    nombre: str = "Bodega de prueba",
    activo: bool = True,
    principal: bool = False,
) -> uuid.UUID:
    """Fila de app.bodegas (catálogo de 0014). Corre como `postgres`: `lucg_api` solo lee. No confirma."""
    fila = s.execute(
        text(
            "insert into app.bodegas (codigo, nombre, activo, principal) values (:c, :n, :a, :p) returning id"
        ),
        {"c": codigo, "n": nombre, "a": activo, "p": principal},
    ).scalar_one()
    return uuid.UUID(str(fila))


def crear_repartidor(
    s: Session,
    usuario_id: uuid.UUID,
    *,
    activo: bool = True,
    nombre: str = "Repartidor de prueba",
) -> uuid.UUID:
    """Ficha de app.repartidores enlazada al usuario (una por usuario, índice de 0013). No confirma."""
    fila = s.execute(
        text(
            "insert into app.repartidores (usuario_id, nombre, vinculacion, activo)"
            " values (:u, :n, 'POR_ENTREGA', :a) returning id"
        ),
        {"u": usuario_id, "n": nombre, "a": activo},
    ).scalar_one()
    return uuid.UUID(str(fila))


def crear_actor(
    s: Session,
    rol: str,
    *,
    cuenta_id: uuid.UUID | None = None,
    estado: str = "ACTIVO",
    ficha_activa: bool = True,
) -> uuid.UUID:
    """Usuario real con un rol: interno (`lucg`) o externo (`cuenta`, con `cuenta_id` obligatorio) según el
    ámbito del rol en app.roles. Con `repartidor` crea además su ficha (`activo=ficha_activa`).
    No confirma."""
    ambito = s.execute(
        text("select ambito from app.roles where codigo = :r"), {"r": rol}
    ).scalar_one_or_none()
    if ambito is None:
        raise ValueError(f"rol fuera del catálogo: {rol}")
    if ambito == "cuenta" and cuenta_id is None:
        raise ValueError(f"el rol {rol} es de cuenta: falta cuenta_id")
    usuario = crear_usuario(
        s, [rol], org_tipo=ambito, cuenta_id=cuenta_id if ambito == "cuenta" else None, estado=estado
    )
    if rol == "repartidor":
        crear_repartidor(s, usuario, activo=ficha_activa)
    return usuario


@contextmanager
def sesion_en(con: Connection) -> Iterator[Session]:
    """Sesión sobre una transacción compartida; al salir deja el contexto de coordinador (como `sesion_lucg`).

    Sirve para armar los datos de un módulo: lo que se escribe queda en la transacción del módulo.
    """
    s = Session(bind=con, join_transaction_mode="create_savepoint")
    try:
        yield s
    finally:
        s.close()
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)


def crear_cuenta(s: Session, nombre: str | None = None, tipo: str = "ALIADO") -> uuid.UUID:
    nombre = nombre or f"Cuenta de prueba {uuid.uuid4().hex[:8]}"
    fila = s.execute(
        text("insert into app.cuentas (tipo, nombre) values (cast(:t as app.tipo_cuenta), :n) returning id"),
        {"t": tipo, "n": nombre},
    ).scalar_one()
    return uuid.UUID(str(fila))


def poner_estado_cuenta(s: Session, cuenta_id: uuid.UUID, estado: str) -> None:
    """Cambia `app.cuentas.estado` (ACTIVA o INACTIVA, D-11 de 2.1) en la transacción de la prueba."""
    s.execute(text("update app.cuentas set estado = :e where id = :c"), {"e": estado, "c": cuenta_id})


def crear_contrato(
    s: Session,
    cuenta_id: uuid.UUID,
    reglas: Mapping[str, Any] | None = None,
    vigente_desde: date | None = None,
    vigente_hasta: date | None = None,
) -> uuid.UUID:
    """Contrato vigente. `vigente_desde` queda 30 días en el pasado por defecto, para que la diferencia entre
    la fecha UTC y la de Bogotá a medianoche no lo deje fuera de vigencia. Con `reglas` None usa el default
    de la columna. Con `vigente_hasta` el contrato nace cerrado. Puede escribir historia pasada."""
    desde = vigente_desde or date.today() - timedelta(days=30)
    params: dict[str, Any] = {"c": cuenta_id, "d": desde, "h": vigente_hasta}
    if reglas is None:
        sql = (
            "insert into app.contratos (cuenta_id, vigente_desde, vigente_hasta) "
            "values (:c, :d, :h) returning id"
        )
    else:
        sql = (
            "insert into app.contratos (cuenta_id, vigente_desde, vigente_hasta, reglas) "
            "values (:c, :d, :h, cast(:r as jsonb)) returning id"
        )
        params["r"] = json.dumps(dict(reglas))
    # Historia pasada: `t_contratos_inmutables` rechaza un contrato retroactivo en una cuenta con contratos
    # salvo con `app.contratos_historia` (solo pruebas, WR-03). Se apaga enseguida para no tapar lo que la
    # prueba ejercita.
    s.execute(text("select set_config('app.contratos_historia', 'on', true)"))
    contrato = uuid.UUID(str(s.execute(text(sql), params).scalar_one()))
    s.execute(text("select set_config('app.contratos_historia', 'off', true)"))
    return contrato


def _fusionar(base: Mapping[str, Any], cambios: Mapping[str, Any]) -> dict[str, Any]:
    """`base` con `cambios` encima, objeto por objeto: crea los niveles que falten y conserva los hermanos."""
    salida = dict(base)
    for clave, valor in cambios.items():
        actual = salida.get(clave)
        if isinstance(valor, Mapping) and isinstance(actual, Mapping):
            salida[clave] = _fusionar(actual, valor)
        else:
            salida[clave] = valor
    return salida


def versionar_reglas(s: Session, cuenta_id: uuid.UUID, cambios: Mapping[str, Any]) -> uuid.UUID:
    """Solo en pruebas: nueva versión del contrato de la cuenta con `cambios` fusionados (recursivo).

    D-07: las reglas de un contrato vigente no se editan (trigger `t_contratos_inmutables`); un cambio es un
    contrato nuevo. Cierra el contrato abierto en hoy Bogotá - 1 y crea otro desde hoy con las reglas
    fusionadas y los mismos `formato_reporte`, `modalidad_legal` y `operador_responsable`.
    """
    fila = (
        s.execute(
            text(
                "select id, reglas, formato_reporte, modalidad_legal, operador_responsable,"
                " (vigente_desde < (now() at time zone 'America/Bogota')::date) as ya_empezo,"
                " (now() at time zone 'America/Bogota')::date as hoy"
                " from app.contratos where cuenta_id = :c and vigente_hasta is null for update"
            ),
            {"c": cuenta_id},
        )
        .mappings()
        .one()
    )
    assert fila["ya_empezo"], "una versión por cuenta y día: crea la cuenta con sus reglas o usa otra cuenta"
    hoy = fila["hoy"]
    s.execute(
        text("update app.contratos set vigente_hasta = :h where id = :i"),
        {"h": hoy - timedelta(days=1), "i": fila["id"]},
    )
    operador = fila["operador_responsable"]
    nuevo = s.execute(
        text(
            "insert into app.contratos (cuenta_id, vigente_desde, reglas, formato_reporte, modalidad_legal,"
            " operador_responsable) values (:c, :d, cast(:r as jsonb), cast(:f as jsonb), :m,"
            " cast(:o as jsonb)) returning id"
        ),
        {
            "c": cuenta_id,
            "d": hoy,
            "r": json.dumps(_fusionar(fila["reglas"] or {}, cambios)),
            "f": json.dumps(fila["formato_reporte"]),
            "m": fila["modalidad_legal"],
            "o": json.dumps(operador) if operador is not None else None,
        },
    ).scalar_one()
    return uuid.UUID(str(nuevo))


def crear_cuenta_imile(s: Session, nombre: str = "IMILE prueba") -> uuid.UUID:
    """Cuenta ALIADO nueva con contrato vigente `PLAZO_IMILE`."""
    cuenta = crear_cuenta(s, f"{nombre} {uuid.uuid4().hex[:8]}")
    crear_contrato(s, cuenta, PLAZO_IMILE)
    return cuenta


def _hoy_bogota(s: Session) -> date:
    return s.execute(text("select (now() at time zone 'America/Bogota')::date")).scalar_one()


def _tarifas_historia(s: Session, valor: str) -> None:
    """Salida de `t_tarifas_cuenta_inmutables` para pruebas; una conexión `lucg_api` la ignora."""
    s.execute(text("select set_config('app.tarifas_historia', :v, true)"), {"v": valor})


def crear_tarifa_cuenta(
    s: Session,
    cuenta_id: uuid.UUID | None,
    desde: date,
    valores: Mapping[str, Any],
    excepciones: Sequence[Mapping[str, Any]] = (),
    *,
    vigente_hasta: date | None = None,
) -> uuid.UUID:
    """Tarifa de una cuenta (None: la general) con su revisión 1. Montos ficticios. No confirma.

    `valores` es el precio de todos los destinos (`base` obligatorio; `kilos_incluidos`, `kilo_adicional`,
    `bulto_adicional`, `devolucion`); cada excepción trae además `municipio_codigo` y, si aplica, `zona_id`.
    Puede escribir historia pasada salvo en una conexión `lucg_api`.
    """
    actor = crear_usuario(s, ["superadministrador"])
    _tarifas_historia(s, "on")
    tarifa = s.execute(
        text(
            "insert into app.tarifas_cuenta (cuenta_id, vigente_desde, vigente_hasta, creado_por)"
            " values (:c, :d, :h, :u) returning id"
        ),
        {"c": cuenta_id, "d": desde, "h": vigente_hasta, "u": actor},
    ).scalar_one()
    _tarifas_historia(s, "off")
    revision = s.execute(
        text(
            "insert into app.tarifa_revisiones (tarifa_id, cuenta_id, numero, tipo, creado_por)"
            " values (:t, :c, 1, 'CREADA', :u) returning id"
        ),
        {"t": tarifa, "c": cuenta_id, "u": actor},
    ).scalar_one()
    defecto = {
        "municipio_codigo": None,
        "zona_id": None,
        "kilos_incluidos": None,
        "kilo_adicional": 0,
        "bulto_adicional": 0,
        "devolucion": None,
    }
    for fila in (valores, *excepciones):
        s.execute(
            text(
                "insert into app.tarifa_valores (revision_id, cuenta_id, municipio_codigo, zona_id, base,"
                " kilos_incluidos, kilo_adicional, bulto_adicional, devolucion) values (:r, :c,"
                " :municipio_codigo, :zona_id, :base, :kilos_incluidos, :kilo_adicional, :bulto_adicional,"
                " :devolucion)"
            ),
            defecto | dict(fila) | {"r": revision, "c": cuenta_id},
        )
    return uuid.UUID(str(tarifa))


def crear_precio_envio(
    s: Session,
    envio_id: uuid.UUID,
    cuenta_id: uuid.UUID,
    *,
    tarifa_id: uuid.UUID | None = None,
    total: int | None = None,
) -> None:
    """Fila de app.precios_envio aceptada hoy: SIN_TARIFA o, con `tarifa_id`, CON_PRECIO con el precio de
    todos los destinos (`total` por defecto, la base). No confirma."""
    p: dict[str, Any] = {"e": envio_id, "c": cuenta_id, "d": _hoy_bogota(s), "t": tarifa_id, "total": total}
    if tarifa_id is None:
        sql = (
            "insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion)"
            " values (:e, :c, 'SIN_TARIFA', :d)"
        )
    else:
        sql = (
            "insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion,"
            " tarifa_id, valores_id, base, kilos_incluidos, kilo_adicional, bulto_adicional, devolucion,"
            " total) select :e, :c, 'CON_PRECIO', :d, t.id, v.id, v.base, v.kilos_incluidos,"
            " v.kilo_adicional, v.bulto_adicional, v.devolucion, coalesce(cast(:total as bigint), v.base)"
            " from app.tarifas_cuenta t"
            " join app.tarifa_revisiones r on r.tarifa_id = t.id and r.numero = t.revision_actual"
            " join app.tarifa_valores v on v.revision_id = r.id and v.municipio_codigo is null"
            " where t.id = :t"
        )
    assert s.execute(text(sql), p).rowcount == 1, "la tarifa no tiene precio de todos los destinos"


def apartar_tarifa_general(s: Session) -> None:
    """Deja la transacción sin tarifa general: pasa las que haya a una cuenta de prueba nueva.

    Una general no se borra y el e2e local deja una, así que las pruebas que crean o esperan una general la
    llaman antes. Solo en una transacción que se revierte. Escribe como `postgres` y vuelve al rol que había.
    """
    conexion, rol = s.execute(text("select session_user, current_user")).one()
    if conexion == "lucg_api":
        raise RuntimeError(
            "apartar_tarifa_general no sirve con una conexión lucg_api: usa una `sesion_lucg` sobre"
            " `conexion`, como `tests/bodega/conftest.py`"
        )
    s.execute(text("reset role"))
    if s.execute(text("select 1 from app.tarifas_cuenta where cuenta_id is null limit 1")).first():
        cuenta = crear_cuenta(s, tipo="DIRECTO")
        _tarifas_historia(s, "on")
        s.execute(text("update app.tarifas_cuenta set cuenta_id = :c where cuenta_id is null"), {"c": cuenta})
        _tarifas_historia(s, "off")
    s.execute(text("select set_config('role', :r, true)"), {"r": rol})


def sembrar_cuenta_completa(s: Session, cuenta_id: uuid.UUID) -> dict[str, uuid.UUID]:
    """Deja al menos una fila de la cuenta en cada tabla de `app` que tiene `cuenta_id` (prueba D-19).

    La cuenta ya existe con su contrato (`crear_cuenta_imile`). Envíos, bultos, referencias, eventos,
    importaciones, hallazgos y cálculos de calidad salen de importar las fixtures IMILE anonimizadas; los
    eventos de cargo, de `registrar_evento` dentro de `generar_cargos_cuenta` (regla 3: nunca se insertan
    eventos a mano). Lo demás (auditoría, idempotencia, reporte de cierre, prueba de campo, usuarios) se
    inserta directo. Requiere `storage_compartido` o `storage_falso` activo y corre como `postgres` (sin
    RLS). No confirma. Devuelve el id del usuario de cada rol externo de la cuenta.
    """
    # Importes diferidos: este módulo no importa `app` al cargarse (tests/conftest.py fija el entorno antes).
    from datetime import UTC

    from app.modules.liquidacion.cargos_servicio import generar_cargos_cuenta
    from tests.conectores.imile.conftest import ARCHIVOS_FIXTURES, importar_todas, recalcular_todo
    from tests.liquidacion.conftest import T1, confirmar_da, crear_repartidor, crear_tarifa, marcar_cerrado

    fijar_contexto(s, "lucg", None, ["coordinador"])
    importar_todas(s, cuenta_id, *ARCHIVOS_FIXTURES)
    recalcular_todo(s, cuenta_id)  # hallazgos_calidad y calculos_calidad

    repartidor = crear_repartidor(s, f"Repartidor RLS {uuid.uuid4().hex[:8]}")
    crear_tarifa(s, repartidor, T1, date(2026, 10, 1))
    confirmar_da(s, cuenta_id, "repartidor 01", repartidor)  # equivalencias_repartidor
    generar_cargos_cuenta(s, cuenta_id)  # cargos (+ eventos CARGO_GENERADO)

    usuarios = {
        rol: crear_usuario(s, [rol], org_tipo="cuenta", cuenta_id=cuenta_id)
        for rol in ("administrador", "operador", "consulta")
    }

    periodo = "2026-09"
    cerrado = s.execute(
        text("select 1 from app.periodos_liquidacion where periodo = :p and estado = 'CERRADO'"),
        {"p": periodo},
    ).first()
    if cerrado is None:  # el periodo es global: la segunda cuenta sembrada lo reutiliza
        marcar_cerrado(s, periodo)
    ahora = datetime.now(UTC)
    s.execute(
        text(
            "insert into app.reportes_cierre_imile (cuenta_id, periodo, corte, reporte, huella, cerrado_por,"
            " cerrado_en) values (:c, :p, :t, cast('{}' as jsonb), :h, :u, :t)"
        ),
        {"c": cuenta_id, "p": periodo, "t": ahora, "h": "0" * 64, "u": usuarios["administrador"]},
    )
    s.execute(
        text(
            "insert into app.auditoria (actor_id, accion, objeto, objeto_id, motivo, cuenta_id)"
            " values (:u, 'PRUEBA_RLS', 'cuenta', :c, 'semilla de la prueba de RLS', :c)"
        ),
        {"u": usuarios["administrador"], "c": cuenta_id},
    )
    s.execute(
        text(
            "insert into app.idempotencia (clave, hash_cuerpo, respuesta, expira_en, cuenta_id)"
            " values (:k, :h, cast('{}' as jsonb), now() + interval '1 day', :c)"
        ),
        {"k": f"rls-{uuid.uuid4()}", "h": "0" * 64, "c": cuenta_id},
    )
    # Un texto legal sintético (el catálogo real está vacío hasta que un abogado publique) y una aceptación.
    s.execute(
        text(
            "insert into app.textos_legales (codigo, version, hash_texto)"
            " values ('TEXTO_RLS', 'v0', repeat('0', 64)) on conflict do nothing"
        )
    )
    s.execute(
        text(
            "insert into app.aceptaciones_legales (cuenta_id, usuario_id, texto_codigo, version, hash_texto)"
            " values (:c, :u, 'TEXTO_RLS', 'v0', repeat('0', 64))"
        ),
        {"c": cuenta_id, "u": usuarios["operador"]},
    )
    evento_campo = uuid.uuid4()
    s.execute(
        text(
            "insert into app.prueba_campo_eventos (id, cuenta_id, lote_id, tipo, envio_ref, hora_dispositivo,"
            " usuario_id, dispositivo_id) values (:id, :c, :l, 'PASO_PRUEBA', 'ENV-RLS', now(), :u,"
            " 'disp-rls')"
        ),
        {"id": evento_campo, "c": cuenta_id, "l": uuid.uuid4(), "u": usuarios["operador"]},
    )
    s.execute(
        text("insert into app.prueba_campo_fotos (id, evento_id, cuenta_id, ruta) values (:id, :e, :c, :r)"),
        {"id": uuid.uuid4(), "e": evento_campo, "c": cuenta_id, "r": f"prueba/{uuid.uuid4()}.jpg"},
    )
    _sembrar_recepcion(s, cuenta_id, usuarios["administrador"], ahora)
    _sembrar_hoja_ruta(s, repartidor, usuarios["administrador"])
    _sembrar_telefono(s)
    _sembrar_evidencia(s, cuenta_id, usuarios["administrador"])
    _sembrar_conflicto(s, cuenta_id, usuarios["administrador"])
    _sembrar_devoluciones(s, cuenta_id, usuarios["administrador"])
    _sembrar_reportes(s, cuenta_id, usuarios["administrador"])
    _sembrar_pqr(s, cuenta_id, usuarios["administrador"])
    _sembrar_cruce(s, cuenta_id, usuarios["administrador"])
    _sembrar_tarifas(s, cuenta_id, usuarios["administrador"])
    # `generar_cargos_cuenta` ya hizo commit (libera el savepoint de la sesión): lo escrito después se
    # perdería al cerrar la sesión si no se libera también. Nada se confirma de verdad: la externa sigue.
    s.commit()
    return usuarios


def _sembrar_recepcion(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID, ahora: datetime) -> None:
    """Una fila por tabla de la recepción (0015) y de la auditoría de impresión (0019), como `postgres`.

    La cuenta sembrada es IMILE y el servicio de relaciones la rechazaría (Pitfall 13): no se pasa por él.
    """
    p: dict[str, Any] = {"c": cuenta_id, "u": actor, "t": ahora, "h": "0" * 64}
    p["r"] = s.execute(
        text(
            "insert into app.relaciones (cuenta_id, nombre_archivo, sha256, formato, ruta_original,"
            " fecha_anunciada, estado, creado_por) values (:c, 'relacion-rls.xlsx', :h, 'XLSX',"
            " 'relaciones/rls.xlsx', current_date, 'ABIERTA', :u) returning id"
        ),
        p,
    ).scalar_one()
    bulto = s.execute(
        text("select id, envio_id from app.bultos where cuenta_id = :c order by codigo limit 1"), p
    ).one()
    p["b"], p["e"] = bulto.id, bulto.envio_id
    s.execute(
        text(
            "insert into app.relacion_filas (relacion_id, cuenta_id, fila, resultado, envio_id)"
            " values (:r, :c, 2, 'creada', :e)"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.relacion_bultos (relacion_id, cuenta_id, envio_id, bulto_id, posicion,"
            " codigo_propio) values (:r, :c, :e, :b, 1, false)"
        ),
        p,
    )
    p["a"] = s.execute(
        text(
            "insert into app.actas_recepcion (cuenta_id, relacion_id, numero, tipo, contenido, huella,"
            " cerrada_por, cerrada_en) values (:c, :r, 1, 'PRINCIPAL', cast('{}' as jsonb), :h, :u, :t)"
            " returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.recepcion_novedades (cuenta_id, relacion_id, tipo, codigo_leido, registrado_por,"
            " registrado_en, acta_id) values (:c, :r, 'SOBRANTE', 'SOBRANTE-RLS', :u, :t, :a)"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.acta_renglones (acta_id, cuenta_id, orden, tipo, envio_id, bulto_id)"
            " values (:a, :c, 1, 'RECIBIDO', :e, :b)"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.impresiones_etiqueta (cuenta_id, envio_id, bulto_ids, motivo, lote, impreso_por)"
            " values (:c, :e, array[cast(:b as uuid)], 'PRIMERA', gen_random_uuid(), :u)"
        ),
        p,
    )
    s.execute(text("insert into app.notificaciones (cuenta_id, acta_id) values (:c, :a)"), p)
    _sembrar_conteo(s, p)


def _sembrar_hoja_ruta(s: Session, repartidor: uuid.UUID, actor: uuid.UUID) -> None:
    """Vehículo, conductor autorizado por defecto y hoja ABIERTA de hoy en Bogotá (0021, sin `cuenta_id`,
    ADR-029), como `postgres`. El repartidor es el sintético de cada cuenta: las dos hojas no chocan."""
    p: dict[str, Any] = {"pl": f"ZZZ{uuid.uuid4().hex[:6].upper()}", "r": repartidor, "u": actor}
    p["v"] = s.execute(
        text(
            "insert into app.vehiculos (placa, tipo, capacidad, propietario_tipo,"
            " categoria_licencia_requerida, soat_vence, rtm_vence, creado_por)"
            " values (:pl, 'MOTO', 30, 'LUCG', 'A2', current_date + 365, current_date + 365, :u) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.vehiculo_conductores (vehiculo_id, repartidor_id, por_defecto)"
            " values (:v, :r, true)"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.hojas_ruta (repartidor_id, fecha, vehiculo_id, creada_por)"
            " values (:r, (now() at time zone 'America/Bogota')::date, :v, :u)"
        ),
        p,
    )


def _sembrar_telefono(s: Session) -> None:
    """Un teléfono ACTIVO (0022, sin `cuenta_id`, ADR-030) de un usuario repartidor sintético nuevo, como
    `postgres`: cada cuenta sembrada trae el suyo y no chocan con `dispositivos_un_activo`."""
    s.execute(
        text(
            "insert into app.dispositivos_repartidor (usuario_id, dispositivo_id, sesion_id)"
            " values (:u, :d, gen_random_uuid())"
        ),
        {"u": crear_usuario(s, ["repartidor"]), "d": f"disp-rls-{uuid.uuid4().hex[:8]}"},
    )


def _sembrar_evidencia(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID) -> None:
    """Una evidencia declarada y pendiente de subir (0024) sobre un evento ya importado de la cuenta, como
    `postgres` (solo interna: la cuenta no la ve)."""
    s.execute(
        text(
            "insert into app.evidencias_entrega (id, cuenta_id, envio_id, entrega_id, evento_id, clase,"
            " sha256, bytes, declarada_por) select gen_random_uuid(), cuenta_id, envio_id,"
            " gen_random_uuid(), id, 'FOTO', repeat('0', 64), 1024, :u from app.eventos"
            " where cuenta_id = :c order by id limit 1"
        ),
        {"c": cuenta_id, "u": actor},
    )


def _sembrar_conflicto(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID) -> None:
    """Un conflicto de sincronización ABIERTO (0028) sobre un bulto de la cuenta, sin documento del receptor,
    y una evidencia declarada contra él (`evento_id` null, D-09), como `postgres` (solo interna, D-04)."""
    p: dict[str, Any] = {"c": cuenta_id, "u": actor, "id": uuid.uuid4()}
    s.execute(
        text(
            "insert into app.conflictos_sync (id, item_id, cuenta_id, envio_id, bultos, tipo, motivo,"
            " repartidor_usuario_id, dispositivo_id, lote_id, hora_dispositivo, huella, payload)"
            " select :id, :id, cuenta_id, envio_id, array[id], 'ENTREGA', 'NO_EN_TU_HOJA', :u, 'disp-rls',"
            " gen_random_uuid(), now(), repeat('0', 64), cast('{}' as jsonb) from app.bultos"
            " where cuenta_id = :c order by codigo limit 1"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.evidencias_entrega (id, cuenta_id, envio_id, entrega_id, conflicto_id, clase,"
            " sha256, bytes, declarada_por) select gen_random_uuid(), cuenta_id, envio_id, item_id, id,"
            " 'FOTO', repeat('0', 64), 1024, :u from app.conflictos_sync where id = :id"
        ),
        p,
    )


def _sembrar_conteo(s: Session, p: dict[str, Any]) -> None:
    """Conteo de inventario (0020): una cabecera compartida (sin `cuenta_id`, ADR-028; la segunda cuenta
    sembrada la reutiliza) y una lectura IDENTIFICADO del bulto de la cuenta, como `postgres`."""
    p["bp"] = BODEGA_PRINCIPAL
    abierto = (
        "select id from app.conteos_inventario where bodega_id = :bp and filtro_cuenta_id is null"
        " and filtro_zona_id is null and estado = 'ABIERTO'"
    )
    s.execute(
        text(
            "insert into app.conteos_inventario (bodega_id, abierto_por) select :bp, :u"
            f" where not exists ({abierto})"
        ),
        p,
    )
    p["k"] = s.execute(text(abierto), p).scalar_one()
    s.execute(
        text(
            "insert into app.conteo_lecturas (conteo_id, cuenta_id, codigo_leido, resultado, envio_id,"
            " bulto_id, leido_por) values (:k, :c, 'CONTEO-RLS', 'IDENTIFICADO', :e, :b, :u)"
        ),
        p,
    )


def _sembrar_devoluciones(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID) -> None:
    """Una fila por tabla de las devoluciones (0029) y la notificación del lote, como `postgres` (solo
    interna, ADR-035): los bultos se leen con el lote ABIERTO y después se cierra."""
    p: dict[str, Any] = {"c": cuenta_id, "u": actor, "h": "0" * 64}
    bulto = s.execute(
        text("select id, envio_id from app.bultos where cuenta_id = :c order by codigo limit 1"), p
    ).one()
    p["b"], p["e"] = bulto.id, bulto.envio_id
    p["l"] = s.execute(
        text("insert into app.lotes_devolucion (cuenta_id, abierto_por) values (:c, :u) returning id"), p
    ).scalar_one()
    p["d"] = s.execute(
        text(
            "insert into app.devoluciones (cuenta_id, envio_id, motivo_origen, motivo_codigo, decidido_por)"
            " values (:c, :e, 'CATALOGO', 'SOLICITADO_POR_CUENTA', :u) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.lote_devolucion_bultos (cuenta_id, lote_id, devolucion_id, envio_id, bulto_id,"
            " leido_por) values (:c, :l, :d, :e, :b, :u)"
        ),
        p,
    )
    s.execute(
        text(
            "update app.lotes_devolucion set estado = 'CERRADO', cerrado_por = :u, cerrado_en = now(),"
            " contenido = cast('{}' as jsonb), huella = :h where id = :l"
        ),
        p,
    )
    s.execute(text("update app.devoluciones set estado = 'EN_LOTE', lote_id = :l where id = :d"), p)
    p["r"] = s.execute(
        text(
            "insert into app.recibos_devolucion (cuenta_id, lote_id, recibio_nombre, fecha_recibo,"
            " archivo_ruta, archivo_sha256, archivo_mime, registrado_por) values (:c, :l,"
            " 'Persona de prueba', current_date, 'devoluciones/rls.jpg', :h, 'image/jpeg', :u) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.recibo_devolucion_bultos (cuenta_id, recibo_id, lote_id, bulto_id)"
            " values (:c, :r, :l, :b)"
        ),
        p,
    )
    s.execute(text("insert into app.notificaciones (cuenta_id, lote_devolucion_id) values (:c, :l)"), p)


def _sembrar_reportes(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID) -> None:
    """Una fila por tabla de los reportes (0030) y la notificación del reporte, como `postgres` (solo
    interna, ADR-036). El evento informado y el envío son los de la importación."""
    p: dict[str, Any] = {"c": cuenta_id, "u": actor, "h": "0" * 64}
    evento = s.execute(
        text("select id, envio_id from app.eventos where cuenta_id = :c order by id limit 1"), p
    ).one()
    p["ev"], p["e"] = evento.id, evento.envio_id
    p["r"] = s.execute(
        text(
            "insert into app.reportes_diarios (cuenta_id, dia, contenido, huella, totales, con_contenido,"
            " datos_hasta, datos_incompletos) values (:c, current_date - 1, cast('{}' as jsonb), :h,"
            " cast('{}' as jsonb), true, now(), false) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.reporte_diario_eventos (evento_id, reporte_id, cuenta_id) values (:ev, :r, :c)"
        ),
        p,
    )
    p["l"] = s.execute(
        text(
            "insert into app.listas_facturables (cuenta_id, periodo, evento_facturable, contenido, huella,"
            " confirmada_por) values (:c, '2026-09', 'ENTREGADO', cast('{}' as jsonb), :h, :u) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.lista_facturable_envios (lista_id, cuenta_id, envio_id, clase, hecho_en)"
            " values (:l, :c, :e, 'FACTURABLE', now())"
        ),
        p,
    )
    s.execute(text("insert into app.notificaciones (cuenta_id, reporte_diario_id) values (:c, :r)"), p)


def _sembrar_pqr(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID) -> None:
    """Una PQR de la cuenta con su registro y una nota (0031), como `postgres` (solo interna, ADR-037).
    Datos ficticios."""
    p: dict[str, Any] = {"c": cuenta_id, "u": actor}
    p["p"] = s.execute(
        text(
            "insert into app.pqr (cuenta_id, clase, descripcion, nombre, relacion, telefono, canal,"
            " recibida_en, inicio_plazo, plazo_habiles, vence_en, registrado_por) values (:c, 'PETICION',"
            " 'Petición de prueba', 'Persona de prueba', 'CUENTA', '3000000000', 'TELEFONO', current_date,"
            " current_date + 1, 15, current_date + 21, :u) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.pqr_movimientos (pqr_id, cuenta_id, tipo, actor_id)"
            " values (:p, :c, 'REGISTRO', :u), (:p, :c, 'NOTA', :u)"
        ),
        p,
    )


def _sembrar_cruce(s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID) -> None:
    """Una fila por tabla del cruce (0032) sobre una importación de la cuenta, como `postgres` (solo interna,
    ADR-038). Guías ficticias."""
    p: dict[str, Any] = {"c": cuenta_id, "u": actor, "h": "0" * 64}
    p["a"] = s.execute(
        text(
            "insert into app.cruce_archivos (cuenta_id, importacion_id, tipo, sha256, cargado_en, filas,"
            " primer_dia, ultimo_dia) select cuenta_id, id, tipo, sha256, creado_en, 1, current_date - 1,"
            " current_date - 1 from app.importaciones where cuenta_id = :c order by id limit 1 returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
            " values (:c, :a, 'ENTREGAS', 'CRUCE-RLS', now() - interval '1 day', current_date - 1)"
        ),
        p,
    )
    p["m"] = s.execute(
        text(
            "insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo, resultado, contenido,"
            " diferencias) values (:c, current_date - 1, 1, :h, 'PRIMERA', 'ERROR_PLATAFORMA',"
            " cast('{}' as jsonb), 1) returning id"
        ),
        p,
    ).scalar_one()
    s.execute(
        text(
            "insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion)"
            " values (:c, :m, current_date - 1, 'CRUCE-RLS', 'ENTREGAS', 'ARCHIVO_SIN_PLATAFORMA')"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.cruce_causas (cuenta_id, dia, guia, concepto, situacion, causa, nota,"
            " medicion_id, actor_id) values (:c, current_date - 1, 'CRUCE-RLS', 'ENTREGAS',"
            " 'ARCHIVO_SIN_PLATAFORMA', 'ERROR_PLATAFORMA', 'Causa ficticia de prueba', :m, :u)"
        ),
        p,
    )
    s.execute(
        text("insert into app.cruce_inicios (cuenta_id, dia, actor_id) values (:c, current_date - 1, :u)"),
        p,
    )
    s.execute(
        text(
            "insert into app.cruce_errores_corregidos (cuenta_id, dia, nota, actor_id)"
            " values (:c, current_date - 1, 'Corrección ficticia de prueba', :u)"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.cruce_logros (cuenta_id, completado_el, inicio)"
            " values (:c, current_date, current_date - 10)"
        ),
        p,
    )
    s.execute(
        text("insert into app.cruce_revisiones (cuenta_id, dia, marca) values (:c, current_date - 1, 'rls')"),
        p,
    )


def _sembrar_tarifas(
    s: Session, cuenta_id: uuid.UUID, actor: uuid.UUID, envio_id: uuid.UUID | None = None
) -> None:
    """Una fila en cada tabla de las tarifas (0034), como `postgres` (solo interna, ADR-040). El envío es el
    de los reportes, que ya está cobrado; su fila de precio se crea solo si falta y nunca se actualiza."""
    envio = (
        envio_id
        or s.execute(
            text("select envio_id from app.eventos where cuenta_id = :c order by id limit 1"),
            {"c": cuenta_id},
        ).scalar_one()
    )
    tarifa = crear_tarifa_cuenta(s, cuenta_id, _hoy_bogota(s), {"base": 8000})
    p: dict[str, Any] = {"c": cuenta_id, "e": envio, "u": actor}
    if s.execute(text("select 1 from app.precios_envio where envio_id = :e"), p).first() is None:
        crear_precio_envio(s, envio, cuenta_id, tarifa_id=tarifa)
    s.execute(
        text(
            "insert into app.precios_envio_historial (envio_id, cuenta_id, causa, despues, actor_id)"
            " values (:e, :c, 'INICIAL', cast('{}' as jsonb), :u)"
        ),
        p,
    )
    s.execute(
        text(
            "insert into app.pesos_envio (envio_id, cuenta_id, nuevo, origen, actor_id)"
            " values (:e, :c, 4.5, 'DECLARADO', :u)"
        ),
        p,
    )
