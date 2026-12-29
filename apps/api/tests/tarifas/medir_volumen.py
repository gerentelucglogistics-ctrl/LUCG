"""Cuánto tarda importar llegadas IMILE, corregir una tarifa y confirmar un mes, con datos que se revierten.

Contra la base local, con el candado de pytest (no lo recoge pytest):

    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion \
        --filas 600 --repetir 3 [--precio con-tarifa]
    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen correccion \
        --envios 2000 --repetir 3        # o `confirmacion`, con las mismas opciones

`importacion`: cada repetición crea, como `lucg_api`, una cuenta IMILE con contrato y una importación, y
procesa las filas con `_procesar_fila`, la función por fila del worker, sobre una transacción que se revierte.
Solo se mide ese
ciclo (sin leer el Excel ni Storage) y se imprimen la mediana y el rango. Cada fila es un savepoint y no una
transacción confirmada: las cifras sirven para comparar antes y después de un cambio, no como tiempo real de
producción. Por defecto no crea tarifas y los envíos quedan SIN_TARIFA; con `con-tarifa`, la cuenta tiene una
desde hoy con una excepción por municipio activo, y las llegadas son de hoy y no de ayer, porque como
`lucg_api` una tarifa no puede ser retroactiva. Dice si la base ya tiene una general. Montos ficticios.
`sin-precio` apaga el cálculo: es el control de la medida base.

`correccion`: cada repetición siembra por conjuntos los envíos aceptados hoy, les da precio con el alta real
de la tarifa y mide por separado `ver_efecto` y `corregir`, que vuelve a calcular el efecto. Es el peor caso:
la corrección cambia el cobro de todos. Lo sembrado no está en las estadísticas de la base y no hay COMMIT.

`confirmacion`: registra una vez, con `registrar_evento`, la llegada y la entrega de cada envío, y confirma
ese mes en cada repetición sobre un savepoint que se revierte, con el mes siguiente como `ahora`. Mide el
total y cuánto pasa desde que se toma el candado compartido de las tarifas, que en la API dura hasta el
COMMIT.
"""

import argparse
import os
import statistics
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from datetime import datetime, timedelta
from datetime import time as hora_del_dia
from typing import Any, Literal, get_args

from sqlalchemy import Connection, create_engine, text
from sqlalchemy.orm import Session

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres")
os.environ.setdefault("SUPABASE_URL", "http://127.0.0.1:55321")
os.environ.setdefault("SUPABASE_JWKS_URL", "http://127.0.0.1:55321/auth/v1/.well-known/jwks.json")

from app.core.db import fijar_contexto
from app.modules.conectores.imile import columnas as c
from app.modules.conectores.imile import payloads, servicio
from app.modules.conectores.imile.lectura import FilaLeida
from app.modules.conectores.imile.normalizacion import Catalogos
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.plazos import BOGOTA
from app.modules.envios.servicio import registrar_evento
from app.modules.liquidacion.calculo import periodo_de, periodo_siguiente
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.reportes import confirmacion
from app.modules.tarifas import correccion, precios, vigencia
from app.modules.tarifas.esquemas import TarifaCuentaIn
from app.modules.tarifas.esquemas_correccion import EfectoCorreccionIn
from tests.envios.conftest import UBICACION, datos_envio, nuevo_evento
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta_imile, crear_usuario

#: Solo la base local, con el rol de la API.
URL = "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres"
_ESTADO = (
    "select (select count(*) from app.referencias_externas where valor like 'VOL%') as vol,"
    " (select count(*) from app.eventos) as eventos,"
    " (select count(*) from app.tarifas_cuenta where cuenta_id is null) as generales"
)
_PRECIOS = (
    "select p.situacion_precio, count(*) from app.importacion_filas f"
    " join app.precios_envio p on p.envio_id = f.envio_id where f.importacion_id = :i group by 1"
)
#: Envíos de un bulto, repartidos entre los municipios activos y con peso de 1 a 12 kg, en GUIA_CREADA: la
#: corrección no mira el estado salvo para lo anulado y lo devuelto. La fila de precio nace SIN_TARIFA y con
#: la fecha de hoy; el precio se lo da `vigencia.crear`.
_SEMBRAR = (
    "with m as (select array_agg(codigo order by codigo) as codigos from app.municipios where activo),"
    " e as (insert into app.envios (cuenta_id, municipio_codigo, servicio, peso_kg)"
    "   select :c, m.codigos[1 + i % cardinality(m.codigos)], 'ULTIMA_MILLA', 1 + i % 12"
    "   from m cross join generate_series(1, :n) i returning id, cuenta_id, guia_lucg, peso_kg),"
    " b as (insert into app.bultos (envio_id, cuenta_id, codigo)"
    "   select id, cuenta_id, 'VOL' || guia_lucg from e),"
    " r as (insert into app.referencias_externas (envio_id, cuenta_id, tipo, valor)"
    "   select id, cuenta_id, 'guia_imile', 'VOL' || guia_lucg from e)"
    " insert into app.precios_envio (envio_id, cuenta_id, situacion_precio, fecha_aceptacion)"
    " select id, cuenta_id, 'SIN_TARIFA', :hoy from e"
)
_CORREGIDOS = "select count(*) from app.precios_envio_historial where cuenta_id = :c and causa = 'CORRECCION'"
#: `sin-precio` apaga `precios.al_registrar`: es el control para saber si la medida base, tomada otro día,
#: sigue siendo comparable.
Modo = Literal["con-tarifa", "sin-tarifa", "sin-precio"]
#: Cobra el kilo adicional, para que el precio recorra toda la fórmula.
VALORES = {"base": 8000, "kilos_incluidos": 5, "kilo_adicional": 500, "bulto_adicional": 2000}


def _valores(s: Session, subida: int = 0) -> dict[str, Any]:
    """El precio de todos los destinos y una excepción por municipio activo, cada una con otra base."""
    municipios = s.execute(text("select codigo from app.municipios where activo order by codigo")).scalars()
    return {
        "valores": VALORES | {"base": VALORES["base"] + subida},
        "excepciones": [
            VALORES | {"municipio_codigo": m, "base": VALORES["base"] + 100 * i + subida}
            for i, m in enumerate(municipios, start=1)
        ],
    }


def _crear_tarifa(s: Session, cuenta: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """La tarifa de la cuenta desde hoy, con el servicio real, y el superadministrador que la crea."""
    actor = crear_usuario(s, ["superadministrador"])
    hoy = hoy_bogota()
    datos = TarifaCuentaIn.model_validate(_valores(s) | {"vigente_desde": hoy})
    return vigencia.crear(s, cuenta, datos, hoy=hoy, actor_id=actor), actor


@contextmanager
def _sin_precio() -> Iterator[None]:
    original = precios.al_registrar
    precios.al_registrar = lambda *_, **__: None  # type: ignore[assignment]
    try:
        yield
    finally:
        precios.al_registrar = original


def _filas(n: int, *, de_hoy: bool) -> list[FilaLeida]:
    marca = uuid.uuid4().hex[:6].upper()
    hora = datetime.now(BOGOTA).replace(tzinfo=None, microsecond=0) - timedelta(days=1)
    if de_hoy:
        hora = datetime.combine(hoy_bogota(), hora_del_dia())
    return [
        FilaLeida(
            i + 2,
            {
                c.LL_GUIA: f"VOL{marca}{i:07d}",
                c.LL_HORA: hora + timedelta(seconds=i % 3600),
                c.LL_TIPO_ESCANEO: c.ESCANEO_LLEGADA,
                c.LL_LOTE: str(uuid.uuid4()),
                c.LL_CLIENTE_CODIGO: "CLIENTE-PRUEBA",
                c.LL_CLIENTE_NOMBRE: "Cliente de prueba",
                c.LL_MUNICIPIO: "Apartadó",
                c.LL_CODIGO_POSTAL: "057840",
                c.LL_OPERADOR: "Operador de prueba",
            },
        )
        for i in range(n)
    ]


def _estado(con: Connection) -> tuple[int, int, int]:
    """Guías `VOL…`, eventos y tarifas generales que ve la API; no deja nada."""
    with con.begin() as t:
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        fila = con.execute(text(_ESTADO)).one()
        t.rollback()
    return fila.vol, fila.eventos, fila.generales


def _contexto(s: Session, cuenta: uuid.UUID) -> servicio._Contexto:
    importacion = uuid.uuid4()
    sha256 = uuid.uuid4().hex * 2
    s.execute(
        text(
            "insert into app.importaciones (id, cuenta_id, tipo, origen, sha256, ruta_storage, estado)"
            " values (:i, :c, 'LLEGADA', 'CLI', :sha, :ruta, 'PROCESANDO')"
        ),
        {"i": importacion, "c": cuenta, "sha": sha256, "ruta": f"medicion/{importacion}"},
    )
    bodega = servicio._bodega_principal(s)
    assert bodega is not None, "la base no tiene bodega principal activa"
    return servicio._Contexto(
        importacion_id=importacion,
        cuenta_id=cuenta,
        tipo=c.TipoArchivo.LLEGADA,
        origen=payloads.Origen(importacion_id=importacion, sha256=sha256),
        catalogos=Catalogos(
            municipios=servicio._catalogo(s, "municipios"),
            receptores=servicio._catalogo(s, "tipos_receptor"),
        ),
        bodega_principal=bodega,
    )


def _una_vez(con: Connection, filas: list[FilaLeida], modo: Modo) -> float:
    """Segundos de procesar `filas` como envíos nuevos; revierte todo."""
    transaccion = con.begin()
    try:
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        with Session(bind=con, join_transaction_mode="create_savepoint") as s:
            cuenta = crear_cuenta_imile(s, "Medición de la importación")
            if modo == "con-tarifa":
                _crear_tarifa(s, cuenta)
            ctx = _contexto(s, cuenta)
            s.commit()
            with _sin_precio() if modo == "sin-precio" else nullcontext():
                antes = time.perf_counter()
                for fila in filas:
                    servicio._procesar_fila(s, ctx, fila)
                segundos = time.perf_counter() - antes
            fijar_contexto(s, None)
            resultados = s.execute(
                text(
                    "select resultado, count(*) from app.importacion_filas"
                    " where importacion_id = :i group by 1"
                ),
                {"i": ctx.importacion_id},
            ).all()
            # Una fila que falla es mucho más rápida que una que crea el envío: la cifra no valdría.
            assert dict(resultados) == {"creada": len(filas)}, f"filas sin crear envío: {resultados}"
            situaciones = s.execute(text(_PRECIOS), {"i": ctx.importacion_id}).all()
            esperado = {
                "con-tarifa": {"CON_PRECIO": len(filas)},
                "sin-tarifa": {"SIN_TARIFA": len(filas)},
                "sin-precio": {},
            }[modo]
            assert dict(situaciones) == esperado, f"precios: {situaciones}"
    finally:
        transaccion.rollback()
    return segundos


def _imprimir(que: str, tiempos: list[float]) -> None:
    print(
        f"{que}: mediana {statistics.median(tiempos):.2f} s, rango {min(tiempos):.2f}-{max(tiempos):.2f} s",
        flush=True,
    )


def medir_importacion(n: int, repetir: int, modo: Modo) -> None:
    motor = create_engine(URL)
    filas = _filas(n, de_hoy=modo == "con-tarifa")
    try:
        with motor.connect() as con:
            vol, eventos, generales = _estado(con)
            print(f"# antes: VOL={vol} eventos={eventos} tarifas generales={generales}", flush=True)
            tiempos = []
            for i in range(1, repetir + 1):
                tiempos.append(_una_vez(con, filas, modo))
                print(f"  {i}/{repetir}: {tiempos[-1]:.2f} s carga={os.getloadavg()[0]:.1f}", flush=True)
            vol, eventos, _ = _estado(con)
            print(f"# después: VOL={vol} eventos={eventos}", flush=True)
    finally:
        motor.dispose()
    _imprimir(f"importación de {n} filas, {modo}", tiempos)


def _comprobar_lo_aplazado(s: Session) -> None:
    """Corre ya lo que la base deja para el COMMIT, que aquí no llega."""
    s.execute(text("set constraints all immediate"))
    s.execute(text("set constraints all deferred"))


def _corregir_una_vez(con: Connection, n: int) -> tuple[float, float]:
    """Segundos de ver el efecto y de aplicar una corrección que cambia `n` envíos; revierte todo."""
    transaccion = con.begin()
    try:
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        with Session(bind=con, join_transaction_mode="create_savepoint") as s:
            hoy = hoy_bogota()
            cuenta = crear_cuenta_imile(s, "Medición de la corrección")
            s.execute(text(_SEMBRAR), {"c": cuenta, "n": n, "hoy": hoy})
            tarifa, actor = _crear_tarifa(s, cuenta)
            _comprobar_lo_aplazado(s)
            s.commit()
            nuevos = EfectoCorreccionIn.model_validate(_valores(s, subida=1000))

            antes = time.perf_counter()
            efecto = correccion.ver_efecto(s, tarifa, nuevos, hoy=hoy)
            ver = time.perf_counter() - antes
            assert (efecto.envios, efecto.total_despues - efecto.total_antes) == (n, 1000 * n), efecto.envios

            antes = time.perf_counter()
            correccion.corregir(
                s,
                tarifa,
                nuevos,
                motivo="Medición de una corrección grande",
                huella_vista=efecto.huella,
                revision_vista=1,
                hoy=hoy,
                actor_id=actor,
            )
            _comprobar_lo_aplazado(s)
            aplicar = time.perf_counter() - antes
            assert s.execute(text(_CORREGIDOS), {"c": cuenta}).scalar_one() == n
    finally:
        transaccion.rollback()
    return ver, aplicar


def medir_correccion(n: int, repetir: int) -> None:
    motor = create_engine(URL)
    try:
        with motor.connect() as con:
            print(f"# antes: VOL={_estado(con)[0]}", flush=True)
            tiempos = []
            for i in range(1, repetir + 1):
                tiempos.append(_corregir_una_vez(con, n))
                ver, aplicar = tiempos[-1]
                tiempo = f"efecto {ver:.2f} s, aplicar {aplicar:.2f} s"
                print(f"  {i}/{repetir}: {tiempo} carga={os.getloadavg()[0]:.1f}", flush=True)
            print(f"# después: VOL={_estado(con)[0]}", flush=True)
    finally:
        motor.dispose()
    _imprimir(f"corrección de {n} envíos, efecto", [v for v, _ in tiempos])
    _imprimir(f"corrección de {n} envíos, aplicar", [a for _, a in tiempos])


def _sembrar_entregados(s: Session, cuenta: uuid.UUID, n: int) -> None:
    """`n` envíos llegados y entregados ahora, repartidos entre los municipios activos y con peso."""
    marca = uuid.uuid4().hex[:6].upper()
    municipios = [e["municipio_codigo"] for e in _valores(s)["excepciones"]]
    for i in range(n):
        datos = {"municipio_codigo": municipios[i % len(municipios)], "peso_kg": 1 + i % 12}
        llegada = registrar_evento(
            s,
            nuevo_evento(TipoEvento.IMILE_LLEGADA, ActorTipo.CONECTOR, ubicacion_id=UBICACION),
            envio_nuevo=datos_envio(cuenta, f"VOL{marca}{i:07d}", **datos),
        )
        entrega = nuevo_evento(TipoEvento.IMILE_ENTREGA, ActorTipo.CONECTOR, envio_id=llegada.envio_id)
        registrar_evento(s, entrega)


@contextmanager
def _anotar_candado() -> Iterator[list[float]]:
    """La hora en que se tomó cada candado compartido de las tarifas."""
    original, tomado = precios.compartir, []

    def compartir(s: Session) -> None:
        original(s)
        tomado.append(time.perf_counter())

    precios.compartir = compartir
    try:
        yield tomado
    finally:
        precios.compartir = original


def _confirmar_una_vez(
    s: Session, cuenta: uuid.UUID, actor: uuid.UUID, n: int, periodo: str
) -> tuple[float, float]:
    """Segundos de confirmar el mes y, de ellos, los que tiene el candado compartido; revierte la lista."""
    anio, mes = (int(x) for x in periodo_siguiente(periodo).split("-"))
    ahora = datetime(anio, mes, 2, tzinfo=BOGOTA)
    vista = confirmacion.obtener_lista(s, cuenta, periodo, ahora=ahora)
    assert (len(vista.contenido.facturables), vista.puede_confirmar) == (n, True)
    punto = s.begin_nested()
    try:
        with _anotar_candado() as tomado:
            antes = time.perf_counter()
            confirmacion.confirmar_lista(
                s, cuenta, periodo, huella_vista=vista.huella, actor_id=actor, ahora=ahora
            )
            fin = time.perf_counter()
    finally:
        punto.rollback()
    return fin - antes, fin - tomado[0]


def medir_confirmacion(n: int, repetir: int) -> None:
    motor = create_engine(URL)
    try:
        with motor.connect() as con:
            print(f"# antes: VOL={_estado(con)[0]}", flush=True)
            transaccion = con.begin()
            try:
                con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
                with Session(bind=con, join_transaction_mode="create_savepoint") as s:
                    cuenta = crear_cuenta_imile(s, "Medición de la confirmación")
                    _, actor = _crear_tarifa(s, cuenta)
                    periodo = periodo_de(hoy_bogota())
                    _sembrar_entregados(s, cuenta, n)
                    s.commit()
                    tiempos = []
                    for i in range(1, repetir + 1):
                        tiempos.append(_confirmar_una_vez(s, cuenta, actor, n, periodo))
                        total, candado = tiempos[-1]
                        tiempo = f"total {total:.2f} s, con el candado {candado:.2f} s"
                        print(f"  {i}/{repetir}: {tiempo} carga={os.getloadavg()[0]:.1f}", flush=True)
            finally:
                transaccion.rollback()
            print(f"# después: VOL={_estado(con)[0]}", flush=True)
    finally:
        motor.dispose()
    _imprimir(f"confirmación de {n} envíos, total", [t for t, _ in tiempos])
    _imprimir(f"confirmación de {n} envíos, con el candado", [c for _, c in tiempos])


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("modo", choices=("importacion", "correccion", "confirmacion"))
    p.add_argument("--filas", type=int, default=600)
    p.add_argument("--envios", type=int, default=2000)
    p.add_argument("--repetir", type=int, default=3)
    p.add_argument("--precio", choices=get_args(Modo), default="sin-tarifa")
    a = p.parse_args()
    print(f"# carga de la máquina al empezar: {os.getloadavg()[0]:.1f}", flush=True)
    if a.modo == "importacion":
        medir_importacion(a.filas, a.repetir, a.precio)
    elif a.modo == "correccion":
        medir_correccion(a.envios, a.repetir)
    else:
        medir_confirmacion(a.envios, a.repetir)
    print(f"# carga de la máquina al terminar: {os.getloadavg()[0]:.1f}", flush=True)


if __name__ == "__main__":
    main()
