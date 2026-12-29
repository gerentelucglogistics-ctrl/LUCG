"""Cuánto tarda importar llegadas IMILE nuevas, con datos sintéticos que se revierten.

Contra la base local, con el candado de pytest (no lo recoge pytest):

    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion \
        --filas 600 --repetir 3 [--precio con-tarifa]

Cada repetición crea, como `lucg_api`, una cuenta IMILE con contrato y una importación, y procesa las filas
con `_procesar_fila`, la función por fila del worker, sobre una transacción que se revierte. Solo se mide ese
ciclo (sin leer el Excel ni Storage) y se imprimen la mediana y el rango. Cada fila es un savepoint y no una
transacción confirmada: las cifras sirven para comparar antes y después de un cambio, no como tiempo real de
producción. Por defecto no crea tarifas y los envíos quedan SIN_TARIFA; con `con-tarifa`, la cuenta tiene una
desde hoy con una excepción por municipio activo, y las llegadas son de hoy y no de ayer, porque como
`lucg_api` una tarifa no puede ser retroactiva. Dice si la base ya tiene una general. Montos ficticios.
`sin-precio` apaga el cálculo: es el control de la medida base.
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
from app.modules.envios.plazos import BOGOTA
from app.modules.liquidacion.repartidores import hoy_bogota
from app.modules.tarifas import precios, vigencia
from app.modules.tarifas.esquemas import TarifaCuentaIn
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


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("modo", choices=("importacion",))
    p.add_argument("--filas", type=int, default=600)
    p.add_argument("--repetir", type=int, default=3)
    p.add_argument("--precio", choices=get_args(Modo), default="sin-tarifa")
    a = p.parse_args()
    print(f"# carga de la máquina al empezar: {os.getloadavg()[0]:.1f}", flush=True)
    medir_importacion(a.filas, a.repetir, a.precio)
    print(f"# carga de la máquina al terminar: {os.getloadavg()[0]:.1f}", flush=True)


if __name__ == "__main__":
    main()
