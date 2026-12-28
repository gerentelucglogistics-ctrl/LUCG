"""Cuánto tarda importar llegadas IMILE nuevas, con datos sintéticos que se revierten.

Contra la base local, con el candado de pytest (no lo recoge pytest):

    lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion \
        --filas 600 --repetir 3

Cada repetición crea, como `lucg_api`, una cuenta IMILE con contrato y una importación, y procesa las filas
con `_procesar_fila`, la función por fila del worker, sobre una transacción que se revierte. Solo se mide ese
ciclo (sin leer el Excel ni Storage) y se imprimen la mediana y el rango. Cada fila es un savepoint y no una
transacción confirmada: las cifras sirven para comparar antes y después de un cambio, no como tiempo real de
producción. No crea tarifas; dice si la base ya tiene una general.
"""

import argparse
import os
import statistics
import time
import uuid
from datetime import datetime, timedelta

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
from tests.fabricas import CONTEXTO_COORDINADOR, crear_cuenta_imile

#: Solo la base local, con el rol de la API.
URL = "postgresql+psycopg://lucg_api:lucg_api@127.0.0.1:55322/postgres"
_ESTADO = (
    "select (select count(*) from app.referencias_externas where valor like 'VOL%') as vol,"
    " (select count(*) from app.eventos) as eventos,"
    " (select count(*) from app.tarifas_cuenta where cuenta_id is null) as generales"
)


def _filas(n: int) -> list[FilaLeida]:
    marca = uuid.uuid4().hex[:6].upper()
    hora = datetime.now(BOGOTA).replace(tzinfo=None, microsecond=0) - timedelta(days=1)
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


def _una_vez(con: Connection, filas: list[FilaLeida]) -> float:
    """Segundos de procesar `filas` como envíos nuevos; revierte todo."""
    transaccion = con.begin()
    try:
        con.execute(text("select app.set_contexto(:t, :o, :r)"), CONTEXTO_COORDINADOR)
        with Session(bind=con, join_transaction_mode="create_savepoint") as s:
            ctx = _contexto(s, crear_cuenta_imile(s, "Medición de la importación"))
            s.commit()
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
    finally:
        transaccion.rollback()
    return segundos


def medir_importacion(n: int, repetir: int) -> None:
    motor = create_engine(URL)
    filas = _filas(n)
    try:
        with motor.connect() as con:
            vol, eventos, generales = _estado(con)
            print(f"# antes: VOL={vol} eventos={eventos} tarifas generales={generales}", flush=True)
            tiempos = []
            for i in range(1, repetir + 1):
                tiempos.append(_una_vez(con, filas))
                print(f"  {i}/{repetir}: {tiempos[-1]:.2f} s carga={os.getloadavg()[0]:.1f}", flush=True)
            vol, eventos, _ = _estado(con)
            print(f"# después: VOL={vol} eventos={eventos}", flush=True)
    finally:
        motor.dispose()
    print(
        f"importación de {n} filas: mediana {statistics.median(tiempos):.2f} s,"
        f" rango {min(tiempos):.2f}-{max(tiempos):.2f} s",
        flush=True,
    )


def main() -> None:
    p = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    p.add_argument("modo", choices=("importacion",))
    p.add_argument("--filas", type=int, default=600)
    p.add_argument("--repetir", type=int, default=3)
    a = p.parse_args()
    print(f"# carga de la máquina al empezar: {os.getloadavg()[0]:.1f}", flush=True)
    medir_importacion(a.filas, a.repetir)
    print(f"# carga de la máquina al terminar: {os.getloadavg()[0]:.1f}", flush=True)


if __name__ == "__main__":
    main()
