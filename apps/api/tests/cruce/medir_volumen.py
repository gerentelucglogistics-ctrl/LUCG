"""Cuánto tarda el cruce con el volumen de diseño (N01), con datos sintéticos que se revierten.

Contra la base local, con el candado de pytest (no lo recoge pytest):

    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.cruce.medir_volumen lector
    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.cruce.medir_volumen dia
    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.cruce.medir_volumen todo

`lector` lee un original de 2.000 filas y otro de 60.000 (sin base). `dia` siembra 60 días y mide un día
reciente y uno viejo, con y sin reconteo, y el barrido. `todo` además mide los 60 días, los vuelve a medir y
lee lo que pide la consola. Siembra como `postgres` en una transacción, mide como `lucg_api` y revierte; al
final, `vacuum analyze` para que no queden las filas muertas ni las estadísticas de la siembra.

La siembra es una cuenta con 2.000 llegadas y 2.000 entregas al día. El 2 % se entrega al día siguiente, el
0,5 % nunca y cada archivo de entregas trae un 1 % de guías que la plataforma no tiene. `--regimen` dice
cuándo se registró cada evento (`hora_servidor`; la hora del hecho va siempre en `hora_dispositivo`):
`carga`, la inicial de D-03, todo hace una hora y en el orden de los hechos; `operacion`, el día a día, a la
hora del hecho.
"""

import argparse
import os
import resource
import sys
import time
import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:55321")
os.environ.setdefault("SUPABASE_JWKS_URL", "http://127.0.0.1:55321/auth/v1/.well-known/jwks.json")

from app.core.db import fijar_contexto as fijar_contexto_app
from app.modules.cruce import archivos, barrido, consulta, lector, medicion
from app.modules.cruce.tipos import Hecho, TipoArchivoCruce
from app.modules.envios.plazos import BOGOTA
from tests.cruce import libros
from tests.fabricas import crear_actor, crear_cuenta_imile, fijar_contexto

#: La hora del hecho de cada evento de la siembra.
_HECHO = (
    "m.dia + v.hora + case when v.tipo = 'IMILE_ENTREGA' then make_interval(days => m.demora)"
    " else interval '0' end"
)
#: `hora_servidor` de cada evento, según `--regimen`.
REGISTRO = {"carga": "now() - interval '1 hour' + v.hora / 1000", "operacion": _HECHO}

#: Solo la base local: la siembra necesita `postgres`.
URL = "postgresql+psycopg://postgres:postgres@127.0.0.1:55322/postgres"
TABLAS = (
    "cuentas",
    "envios",
    "bultos",
    "referencias_externas",
    "eventos",
    "importaciones",
    "cruce_archivos",
    "cruce_hechos",
    "cruce_mediciones",
    "cruce_diferencias",
    "cruce_inicios",
    "cruce_logros",
    "cruce_revisiones",
)

_SEMILLA = (
    # g: el envío; k: su día; se entrega el mismo día, el 2 % al siguiente y el 0,5 % nunca.
    "create temp table m on commit drop as select gen_random_uuid() as envio,"
    " 'VOL' || :marca || lpad(g::text, 7, '0') as guia, g / :por_dia as k,"
    " (cast(:inicio as date) + g / :por_dia)::timestamp at time zone 'America/Bogota' as dia,"
    " case when g % 200 = 1 then null when g % 50 = 0 and g / :por_dia < :dias - 1 then 1 else 0 end"
    "   as demora from generate_series(0, cast(:dias as int) * cast(:por_dia as int) - 1) g",
    "insert into app.envios (id, cuenta_id, municipio_codigo, fecha_limite, estado_operativo)"
    " select envio, :cuenta, '05045', dia + interval '2 days',"
    " cast(case when demora is null then 'DISPONIBLE_ASIGNACION' else 'ENTREGADO' end"
    "   as app.estado_operativo) from m",
    "insert into app.bultos (envio_id, cuenta_id, codigo) select envio, :cuenta, guia from m",
    "insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
    " select envio, :cuenta, 'guia_aliado', guia from m",
    "insert into app.eventos (id, envio_id, cuenta_id, tipo, hora_servidor, hora_dispositivo, actor_tipo,"  # noqa: S608 (constantes)
    " actor_id, payload)"
    " select gen_random_uuid(), m.envio, :cuenta, cast(v.tipo as app.tipo_evento), {registro},"
    f" {_HECHO},"
    " cast(v.actor as app.actor_tipo), case when v.actor = 'USUARIO' then cast(:actor as uuid) end, '{}'"
    " from m join (values ('IMILE_LLEGADA', interval '6 hours', 'CONECTOR'),"
    "  ('CLASIFICADO', interval '7 hours', 'USUARIO'),"
    "  ('IMILE_ENTREGA', interval '15 hours', 'CONECTOR')) as v(tipo, hora, actor)"
    "  on v.tipo <> 'IMILE_ENTREGA' or m.demora is not null",
    # Un original de llegada y otro de entregas por día, cargados a la mañana siguiente.
    "create temp table f on commit drop as select gen_random_uuid() as importacion,"
    " gen_random_uuid() as archivo, t.tipo, k, cast(:inicio as date) + k as dia,"
    " (cast(:inicio as date) + k + 1)::timestamp at time zone 'America/Bogota' + interval '5 minutes'"
    "   as cargado from generate_series(0, :dias - 1) k, (values ('LLEGADA'), ('ENTREGAS')) t(tipo)",
    "insert into app.importaciones (id, cuenta_id, tipo, origen, sha256, nombre_archivo, ruta_storage,"
    " estado) select importacion, :cuenta, tipo, 'CLI', md5(importacion::text) || md5(archivo::text),"
    " 'x.xlsx', 'medicion/' || importacion, 'COMPLETADA' from f",
    "insert into app.cruce_archivos (id, cuenta_id, importacion_id, tipo, sha256, cargado_en, filas,"
    " primer_dia, ultimo_dia) select archivo, :cuenta, importacion, tipo,"
    " md5(importacion::text) || md5(archivo::text), cargado, :por_dia, dia, dia from f",
    "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
    " select :cuenta, f.archivo, f.tipo, m.guia, m.dia + interval '6 hours', f.dia"
    " from m join f on f.k = m.k and f.tipo = 'LLEGADA'",
    "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
    " select :cuenta, f.archivo, f.tipo, m.guia,"
    " m.dia + make_interval(days => m.demora) + interval '15 hours', f.dia"
    " from m join f on f.k = m.k + m.demora and f.tipo = 'ENTREGAS' where m.demora is not null",
    "insert into app.cruce_hechos (cuenta_id, archivo_id, tipo, guia, hora, dia)"
    " select :cuenta, f.archivo, f.tipo, 'EXTRA' || :marca || f.k || '-' || g,"
    " f.dia::timestamp at time zone 'America/Bogota' + interval '16 hours', f.dia"
    " from f, generate_series(1, :por_dia / 100) g where f.tipo = 'ENTREGAS'",
)


def _memoria_mb() -> float:
    bruto = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return bruto / (1024 * 1024 if sys.platform == "darwin" else 1024)


def _medir[T](nombre: str, funcion: Callable[[], T], detalle: Callable[[T], str] = lambda _: "") -> T:
    antes = time.perf_counter()
    salida = funcion()
    print(f"{nombre}: {time.perf_counter() - antes:.2f} s {detalle(salida)}".rstrip(), flush=True)
    return salida


# --- el lector ------------------------------------------------------------------------------------------


def medir_lector() -> None:
    base = datetime.now(BOGOTA).replace(tzinfo=None, microsecond=0) - timedelta(days=40)
    for n in (2_000, 60_000):
        datos = libros.llegada(
            [(f"VOL{i:09d}", base + timedelta(days=i * 30 // n, seconds=i % 3600)) for i in range(n)]
        )
        leido = _medir(
            f"leer original de {n} filas ({len(datos) / 1e6:.1f} MB)",
            lambda d=datos: lector.leer(d),
            lambda a: f"hechos={len(a.hechos)} ilegibles={len(a.ilegibles)}",
        )
        assert len(leido.hechos) == n
    print(f"memoria máxima del proceso: {_memoria_mb():.0f} MB (incluye generar los libros)", flush=True)


# --- la base --------------------------------------------------------------------------------------------


def _sembrar(
    con: Connection, dias: int, por_dia: int, inicio: date, regimen: str
) -> tuple[uuid.UUID, uuid.UUID]:
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        cuenta = crear_cuenta_imile(s, "Medición del cruce")
        fijar_contexto(s, "lucg", None, ["coordinador"])
        actor = crear_actor(s, "coordinador")
        s.commit()
    parametros = {
        "cuenta": cuenta,
        "actor": actor,
        "inicio": inicio,
        "dias": dias,
        "por_dia": por_dia,
        "marca": uuid.uuid4().hex[:6].upper(),
    }
    # La proyección solo la fija `registrar_evento` (trigger): aquí se siembra ya derivada, sin disparadores.
    con.execute(text("set local session_replication_role = replica"))
    for sentencia in _SEMILLA:
        con.execute(text(sentencia.replace("{registro}", REGISTRO[regimen])), parametros)
    con.execute(text("set local session_replication_role = origin"))
    con.execute(text("analyze " + ", ".join(f"app.{t}" for t in TABLAS)))
    return cuenta, actor


def _como_api[T](con: Connection, trabajo: Callable[[Session], T]) -> T:
    """`trabajo` como `lucg_api` y con el contexto de sistema, en un savepoint que se conserva."""
    with Session(bind=con, join_transaction_mode="create_savepoint") as s:
        s.execute(text("set local role lucg_api"))
        fijar_contexto_app(s, None)
        salida = trabajo(s)
        s.execute(text("reset role"))
        s.commit()
    return salida


def _un_dia(con: Connection, cuenta: uuid.UUID, dia: date, rotulo: str) -> float:
    def medir(s: Session) -> tuple[bool, str, str, int]:
        nueva = medicion.medir_dia(s, cuenta, dia, motivo="MANUAL")
        f = s.execute(
            text(
                "select resultado, contenido ->> 'reconteo' as reconteo, diferencias"
                " from app.cruce_mediciones where cuenta_id = :c and dia = :d order by numero desc limit 1"
            ),
            {"c": cuenta, "d": dia},
        ).one()
        if rotulo:
            grupos = s.execute(
                text(
                    "select concepto, situacion, coalesce(valor_propio::text, '') as propio, count(*) as n"
                    " from app.cruce_diferencias where medicion_id = (select id from app.cruce_mediciones"
                    " where cuenta_id = :c and dia = :d order by numero desc limit 1) group by 1, 2, 3"
                    " order by n desc limit 6"
                ),
                {"c": cuenta, "d": dia},
            )
            print("   " + "; ".join(f"{g.concepto}/{g.situacion} {g.propio[:80]}={g.n}" for g in grupos))
        return nueva, f.resultado, f.reconteo, f.diferencias

    antes = time.perf_counter()
    nueva, resultado, reconteo, diferencias = _como_api(con, medir)
    t = time.perf_counter() - antes
    if rotulo:
        print(
            f"medir_dia {rotulo}: {t:.2f} s nueva={nueva} resultado={resultado} reconteo={reconteo}"
            f" diferencias={diferencias}",
            flush=True,
        )
    return t


def _pasada(con: Connection, cuenta: uuid.UUID, dias: list[date], rotulo: str) -> None:
    antes = time.perf_counter()
    tiempos = []
    for i, dia in enumerate(dias, 1):
        tiempos.append(_un_dia(con, cuenta, dia, ""))
        if i % 10 == 0:
            print(f"  {rotulo}: {i} días, {time.perf_counter() - antes:.0f} s", flush=True)
    print(
        f"{rotulo} de {len(dias)} días: {(time.perf_counter() - antes) / 60:.1f} min;"
        f" por día mín {min(tiempos):.2f} s, máx {max(tiempos):.2f} s",
        flush=True,
    )


def _barrido(con: Connection, cuenta: uuid.UUID) -> None:
    ahora = datetime.now(BOGOTA)

    def correr(rotulo: str) -> Callable[[Session], None]:
        def trabajo(s: Session) -> None:
            por_medir = _medir(
                f"dias_por_medir ({rotulo})",
                lambda: barrido.dias_por_medir(s, ahora),
                lambda p: f"de la cuenta={sum(x.cuenta_id == cuenta for x in p)} de todas={len(p)}",
            )
            _medir(f"importaciones_por_leer ({rotulo})", lambda: barrido.importaciones_por_leer(s, ahora))
            fijar_contexto_app(s, None)
            barrido.marcar(s, ahora, [p for p in por_medir if p.cuenta_id == cuenta], [])

        return trabajo

    # En un savepoint aparte que se revierte: las marcas de otras cuentas no se tocan y no hay nada que dejar.
    punto = con.begin_nested()
    _como_api(con, correr("primera vuelta"))
    _como_api(con, correr("vuelta siguiente"))
    punto.rollback()


def _guardar_hechos(con: Connection, cuenta: uuid.UUID) -> None:
    hora = datetime.now(BOGOTA) - timedelta(days=200)
    hechos = tuple(Hecho(TipoArchivoCruce.LLEGADA, f"HEC{i:09d}", hora, hora.date()) for i in range(60_000))
    archivo = con.execute(
        text("select id from app.cruce_archivos where cuenta_id = :c limit 1"), {"c": cuenta}
    ).scalar_one()
    punto = con.begin_nested()
    _como_api(
        con,
        lambda s: _medir(
            "guardar 60000 hechos", lambda: archivos._guardar_hechos(s, cuenta, archivo, hechos)
        ),
    )
    punto.rollback()


def _lecturas(con: Connection, cuenta: uuid.UUID, dia: date) -> None:
    permisos = ("cruce.ver", "cruce.anotar", "cruce.corregir_error")

    def leer(s: Session) -> None:
        def salida(o: object) -> str:
            return f"{len(o.model_dump_json()) / 1e3:.0f} kB"  # type: ignore[attr-defined]

        for rotulo, funcion in (
            ("GET avance", lambda: consulta.leer_avance(s, cuenta, permisos=permisos)),
            (
                "GET dias",
                lambda: consulta.listar_dias(s, cuenta, resultado=None, posicion=0, limite=50),
            ),
            ("GET dias/{dia}", lambda: consulta.leer_dia(s, cuenta, dia, permisos=permisos)),
            (
                "GET diferencias",
                lambda: consulta.listar_diferencias(
                    s,
                    cuenta,
                    dia,
                    situacion=None,
                    causa=None,
                    posicion=0,
                    limite=200,
                    permisos=permisos,
                ),
            ),
        ):
            _medir(rotulo, funcion, salida)

    _como_api(con, leer)


def _muchas_diferencias(con: Connection, cuenta: uuid.UUID, por_dia: int) -> None:
    """Otra medición de cada día con `por_dia` diferencias: el peor caso de las lecturas."""
    con.execute(
        text(
            "with nuevas as (insert into app.cruce_mediciones (cuenta_id, dia, numero, huella, motivo,"
            " resultado, contenido, diferencias) select distinct on (dia) cuenta_id, dia, numero + 1,"
            " repeat('0', 64), 'MANUAL', 'POR_EXPLICAR', contenido, :n from app.cruce_mediciones"
            " where cuenta_id = :c order by dia, numero desc returning id, dia)"
            " insert into app.cruce_diferencias (cuenta_id, medicion_id, dia, guia, concepto, situacion)"
            " select :c, id, dia, 'MUCHAS' || g, 'ENTREGAS', 'ARCHIVO_SIN_PLATAFORMA'"
            " from nuevas, generate_series(1, cast(:n as int)) g"
        ),
        {"c": cuenta, "n": por_dia},
    )
    con.execute(text("analyze app.cruce_mediciones, app.cruce_diferencias"))


def _inicio(con: Connection, cuenta: uuid.UUID, actor: uuid.UUID, dia: date) -> None:
    con.execute(
        text("insert into app.cruce_inicios (cuenta_id, dia, actor_id) values (:c, :d, :a)"),
        {"c": cuenta, "d": dia, "a": actor},
    )


def medir_base(dias: int, por_dia: int, regimen: str, *, todo: bool) -> None:
    motor = create_engine(URL)
    contar = text(" union all ".join(f"select '{t}', count(*) from app.{t}" for t in TABLAS))  # noqa: S608
    with motor.connect() as con:
        previos = dict(con.execute(contar).all())
    try:
        with motor.connect() as con:
            transaccion = con.begin()
            try:
                if not con.execute(text("select pg_has_role('lucg_api', 'set')")).scalar_one():
                    con.execute(text("grant lucg_api to postgres"))
                hoy = con.execute(text("select (now() at time zone 'America/Bogota')::date")).scalar_one()
                inicio = hoy - timedelta(days=dias)
                calendario = [inicio + timedelta(days=k) for k in range(dias)]
                cuenta, actor = _medir("siembra", lambda: _sembrar(con, dias, por_dia, inicio, regimen))
                print(
                    f"# dias={dias} por_dia={por_dia} envios={dias * por_dia} regimen={regimen}", flush=True
                )

                reciente, medio, viejo = calendario[-2], calendario[dias // 2], calendario[1]
                if todo:
                    _pasada(con, cuenta, calendario, "primera medición")
                    con.execute(text("analyze app.cruce_mediciones, app.cruce_diferencias"))
                    _lecturas(con, cuenta, medio)
                    _pasada(con, cuenta, calendario, "volver a medir")
                    _inicio(con, cuenta, actor, calendario[0])
                    _un_dia(con, cuenta, viejo, "viejo, con reconteo (inicio registrado)")
                    _lecturas(con, cuenta, viejo)
                    _muchas_diferencias(con, cuenta, 2_000)
                    print("# con 2.000 diferencias en cada día", flush=True)
                    _lecturas(con, cuenta, medio)
                else:
                    _barrido(con, cuenta)
                    _guardar_hechos(con, cuenta)
                    _un_dia(con, cuenta, reciente, "reciente, con reconteo, primera")
                    _un_dia(con, cuenta, reciente, "reciente, con reconteo, sin cambios")
                    _un_dia(con, cuenta, medio, "medio, primera")
                    _un_dia(con, cuenta, viejo, "viejo, primera")
                    _inicio(con, cuenta, actor, calendario[0])
                    _un_dia(con, cuenta, viejo, "viejo, con reconteo (inicio registrado)")
                    con.execute(text("analyze app.cruce_mediciones, app.cruce_diferencias"))
                    _lecturas(con, cuenta, viejo)
                print(f"memoria máxima del proceso: {_memoria_mb():.0f} MB", flush=True)
            finally:
                transaccion.rollback()
    finally:
        with motor.connect().execution_options(isolation_level="AUTOCOMMIT") as con:
            con.execute(text("vacuum analyze " + ", ".join(f"app.{t}" for t in TABLAS)))
            despues = dict(con.execute(contar).all())
            cambiadas = {t: (previos[t], n) for t, n in despues.items() if previos[t] != n}
            print(f"conteos antes y después: {'iguales' if not cambiadas else cambiadas}", flush=True)
            print("  " + " ".join(f"{t}={n}" for t, n in despues.items()), flush=True)
        motor.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("modo", choices=("lector", "dia", "todo"))
    p.add_argument("--dias", type=int, default=60)
    p.add_argument("--por-dia", type=int, default=2_000)
    p.add_argument("--regimen", choices=tuple(REGISTRO), default="carga")
    a = p.parse_args()
    print(f"# carga de la máquina al empezar: {os.getloadavg()[0]:.1f}", flush=True)
    if a.modo == "lector":
        medir_lector()
    else:
        medir_base(a.dias, a.por_dia, a.regimen, todo=a.modo == "todo")
    print(f"# carga de la máquina al terminar: {os.getloadavg()[0]:.1f}", flush=True)


if __name__ == "__main__":
    main()
