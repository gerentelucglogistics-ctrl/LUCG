"""Cuánto tarda leer los indicadores, con datos sintéticos que se revierten (ADR-037 §11).

`lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.operacion.medir_indicadores` contra la base
local. No lo recoge pytest. Siembra como `postgres` en una transacción, mide como `lucg_api`, con el contexto
de un coordinador, la lectura (`candidatos` más `leer`) y la consulta completa (`indicadores`: además
identidades y las tres tablas) y revierte. Al final, `vacuum analyze` para que no queden las
filas muertas ni las estadísticas de la siembra.

La mitad de los envíos son de la app (6 eventos, con hoja de ruta) y la otra mitad de IMILE (3 eventos),
repartidos entre 18 repartidores (N01) con sus equivalencias de IMILE confirmadas.
"""

import os
import statistics
import time
import uuid
from datetime import date, datetime, timedelta
from datetime import time as datetime_time

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:55321")
os.environ.setdefault("SUPABASE_JWKS_URL", "http://127.0.0.1:55321/auth/v1/.well-known/jwks.json")

from app.core.auth import Principal
from app.modules.envios.plazos import BOGOTA
from app.modules.operacion import reporte_indicadores
from app.modules.operacion.lectura import (
    CANDIDATOS,
    candidatos,
    leer,
    parametros_de_candidatos,
)
from app.modules.operacion.reporte_indicadores import indicadores
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta
from tests.fabricas_rutas import crear_repartidor_con_usuario

#: Solo la base local: la siembra necesita `postgres`.
URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55322/postgres"
INICIO = date(2041, 1, 1)
DIAS = 92
REPETICIONES = 3
REPARTIDORES = 18
COORDINADOR = Principal(user_id=str(uuid.uuid4()), org_tipo="lucg", org_id=None, roles=["coordinador"])
INDICES = ("eventos_cuenta_tipo_hora_efectiva", "envios_fecha_limite_completo")

_SEMILLA = (
    "create temp table m on commit drop as select gen_random_uuid() as envio, gen_random_uuid() as bulto,"
    " (cast(:cuentas as uuid[]))[1 + g % 3] as cuenta, g % 2 = 0 as propio, gen_random_uuid() as hoja,"
    " (cast(:usuarios as uuid[]))[1 + g % 18] as usuario, g,"
    " (cast(:inicio as date) + g % :dias)::timestamp at time zone 'America/Bogota' as dia"
    " from generate_series(1, :n) g",
    "insert into app.envios (id, cuenta_id, municipio_codigo, fecha_limite)"
    " select envio, cuenta, '05045', dia + interval '2 days 23 hours 59 minutes' from m",
    "insert into app.bultos (id, envio_id, cuenta_id, codigo)"
    " select bulto, envio, cuenta, 'MED-' || envio from m",
    "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, hora_dispositivo, actor_tipo,"
    " actor_id, payload)"
    " select gen_random_uuid(), m.envio, m.cuenta, cast(v.tipo as app.tipo_evento), m.dia + v.hora,"
    " m.dia + v.hora, cast(v.actor as app.actor_tipo), m.usuario,"
    " case when v.tipo in ('ASIGNADO', 'CUSTODIA_REPARTIDOR', 'INTENTO_EXITOSO')"
    "  then jsonb_build_object('hoja_ruta_id', m.hoja)"
    "  when v.tipo = 'IMILE_ENTREGA' then jsonb_build_object('da_normalizado', 'repartidor ' || m.g % 18)"
    "  else '{}'::jsonb end"
    " from m join (values"
    "  (null::boolean, 'IMILE_LLEGADA', interval '6 hours', 'CONECTOR'),"
    "  (null, 'CLASIFICADO', interval '7 hours', 'USUARIO'),"
    "  (true, 'ASIGNADO', interval '7 hours 30 minutes', 'USUARIO'),"
    "  (true, 'CUSTODIA_REPARTIDOR', interval '8 hours', 'USUARIO'),"
    "  (true, 'RUTA_INICIADA', interval '9 hours', 'USUARIO'),"
    "  (true, 'INTENTO_EXITOSO', interval '14 hours', 'USUARIO'),"
    "  (false, 'IMILE_ENTREGA', interval '15 hours', 'CONECTOR')"
    " ) as v(propio, tipo, hora, actor) on v.propio is null or v.propio = m.propio",
)


def _sembrar(con: Connection, n: int) -> None:
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        cuentas = [crear_cuenta(s, f"Medición {i} de {n}") for i in range(3)]
        personas = [crear_repartidor_con_usuario(s, con_licencia=False) for _ in range(REPARTIDORES)]
        parametros = {
            "cuentas": cuentas,
            "usuarios": [p.usuario_id for p in personas],
            "inicio": INICIO,
            "dias": DIAS,
            "n": n,
        }
        for sentencia in _SEMILLA:
            s.execute(text(sentencia), parametros)
        for i, persona in enumerate(personas):
            s.execute(
                text(
                    "insert into app.equivalencias_repartidor"
                    " (cuenta_id, nombre_externo_normalizado, repartidor_id, confirmado)"
                    " select c, :da, :r, true from unnest(cast(:cuentas as uuid[])) c"
                ),
                {"cuentas": cuentas, "da": f"repartidor {i}", "r": persona.repartidor_id},
            )
        s.commit()
    con.execute(text("analyze app.envios, app.bultos, app.eventos"))


def _como_coordinador(s: Session) -> None:
    s.execute(text("set local role lucg_api"))
    s.execute(text("select app.set_contexto(:t, :o, :r, null)"), CONTEXTO_COORDINADOR)


def _medir(s: Session, dias: int) -> None:
    hasta = INICIO + timedelta(days=dias - 1)
    tiempos = []
    for _ in range(REPETICIONES):
        antes = time.perf_counter()
        lectura = leer(s, candidatos(s, INICIO, hasta, None))
        envios = eventos = 0
        for e in lectura:
            envios += 1
            eventos += len(e.pasos)
        tiempos.append(time.perf_counter() - antes)
        assert lectura.no_derivables == 0, f"no derivables: {lectura.no_derivables}"
    print(
        f"envios={envios} eventos={eventos} dias={dias}"
        f" p50_s={statistics.median(tiempos):.2f} max_s={max(tiempos):.2f}",
        flush=True,
    )
    _medir_completa(s, hasta, dias)


def _medir_completa(s: Session, hasta: date, dias: int) -> None:
    ahora = datetime.combine(INICIO + timedelta(days=DIAS + 10), datetime_time(), BOGOTA)
    tiempos = []
    for _ in range(REPETICIONES):
        antes = time.perf_counter()
        r = indicadores(s, COORDINADOR, desde=INICIO, hasta=hasta, cuenta_id=None, ahora=ahora)
        r.model_dump_json()
        tiempos.append(time.perf_counter() - antes)
    print(
        f"completa dias={dias} filas_repartidor={len(r.por_repartidor)}"
        f" recibidos={sum(f.recibidos for f in r.por_cuenta)}"
        f" entregados={sum(f.entregados for f in r.por_cuenta)}"
        f" p50_s={statistics.median(tiempos):.2f} max_s={max(tiempos):.2f}",
        flush=True,
    )


def _explicar(s: Session, dias: int) -> None:
    parametros = parametros_de_candidatos(s, INICIO, INICIO + timedelta(days=dias - 1), None)
    plan = "\n".join(s.execute(text(f"explain {CANDIDATOS.text}"), parametros).scalars())
    usados = ", ".join(f"{i}={'sí' if i in plan else 'no'}" for i in INDICES)
    print(f"explain dias={dias}: {usados}", flush=True)


def main() -> None:
    # Solo aquí: se sigue midiendo el rango de 92 días aunque la API admita menos.
    reporte_indicadores.MAX_DIAS_INDICADORES = DIAS
    motor = create_engine(URL)
    contar = text("select count(*) from app.envios")
    with motor.connect() as con:
        previos = con.execute(contar).scalar_one()
    try:
        for n, rangos in ((30_000, (92, 31)), (55_000, (92,))):
            with motor.connect() as con:
                transaccion = con.begin()
                try:
                    # Como la fixture `conexion`: para el SET ROLE; se revierte con la siembra.
                    con.execute(text("grant lucg_api to postgres"))
                    _sembrar(con, n)
                    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
                        _como_coordinador(s)
                        print(f"# sembrados={n}", flush=True)
                        for dias in rangos:
                            _medir(s, dias)
                        _explicar(s, 1)
                finally:
                    transaccion.rollback()
    finally:
        with motor.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
            con.execute(text("vacuum analyze app.envios, app.bultos, app.eventos, app.cuentas"))
            print(f"envios_antes={previos} envios_despues={con.execute(contar).scalar_one()}", flush=True)
        motor.dispose()


if __name__ == "__main__":
    main()
