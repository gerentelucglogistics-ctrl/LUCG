"""Servicio de relaciones de llegada (fase 2.3, D-01..D-05; R30).

Corre en `sesion_lucg` (rollback al terminar) con `storage_falso`: los commits del servicio solo liberan
savepoints. Datos sintéticos de tests/fixtures/relaciones.
"""

import hashlib
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.conectores.imile.cierre_mes import IMPORTACIONES_EN_CURSO
from app.modules.conectores.imile.errores import ErrorFila
from app.modules.conectores.imile.normalizacion import clave_catalogo
from app.modules.envios.esquemas import DatosEnvioNuevo, EventoNuevo
from app.modules.envios.estados import ActorTipo, TipoEvento
from app.modules.envios.servicio import registrar_evento
from app.modules.recepcion import lecturas, plantilla, relaciones
from app.modules.recepcion.errores import CuentaConConector, RelacionNoEncontrada
from app.modules.recepcion.esquemas import DanoIn, RelacionOut
from tests.conftest import StorageFalso
from tests.fabricas import crear_contrato, crear_cuenta
from tests.recepcion.conftest import fila_csv, fixture_bytes, importar_relacion, poner_foto, principal

AHORA = datetime(2026, 12, 9, 15, 0, tzinfo=UTC)
FECHA = date(2026, 12, 10)
CABECERA_CSV = (
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo"
)


def _principal(usuario: uuid.UUID) -> Principal:
    return Principal(user_id=str(usuario), org_tipo="lucg", org_id=None, roles=["coordinador"])


def _crear(
    s: Session,
    usuario: uuid.UUID,
    cuenta: uuid.UUID,
    datos: bytes,
    *,
    formato: str = "XLSX",
    clave: str | None = None,
) -> relaciones.RelacionCreada:
    return relaciones.crear_relacion(
        s,
        principal=_principal(usuario),
        cuenta_id=cuenta,
        datos=datos,
        nombre_archivo=f"relacion.{formato.lower()}",
        formato=formato,  # type: ignore[arg-type]
        fecha_anunciada=FECHA,
        clave=clave,
        ahora=AHORA,
    )


def _importar(
    s: Session, usuario: uuid.UUID, cuenta: uuid.UUID, datos: bytes, *, formato: str = "XLSX"
) -> RelacionOut:
    creada = _crear(s, usuario, cuenta, datos, formato=formato)
    return relaciones.procesar_relacion(s, creada.relacion.id)


def _csv(*filas: str) -> bytes:
    return ("\r\n".join([CABECERA_CSV, *filas]) + "\r\n").encode()


def _filas(s: Session, relacion_id: uuid.UUID) -> dict[int, dict[str, Any]]:
    filas = s.execute(
        text("select * from app.relacion_filas where relacion_id = :r order by fila"), {"r": relacion_id}
    ).mappings()
    return {f["fila"]: dict(f) for f in filas}


def _eventos(s: Session, cuenta: uuid.UUID) -> int:
    return int(
        s.execute(text("select count(*) from app.eventos where cuenta_id = :c"), {"c": cuenta}).scalar_one()
    )


# --- crear -------------------------------------------------------------------------------------------


def test_crear_guarda_original_y_queda_importando(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    datos = fixture_bytes("valida.xlsx")
    creada = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos, clave="clave-rel-1")

    rel = creada.relacion
    sha = hashlib.sha256(datos).hexdigest()
    assert creada.encolar
    assert rel.estado == "IMPORTANDO"
    assert rel.formato == "XLSX"
    assert rel.fecha_anunciada == FECHA
    assert rel.creado_por == usuario_coordinador
    assert rel.sha256 == sha
    assert storage_falso["importaciones", f"relaciones/2026-12-09/{sha}.xlsx"] == datos


def test_misma_clave_devuelve_la_misma_relacion_y_no_reencola_si_termino(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    datos = fixture_bytes("valida.xlsx")
    primera = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos, clave="clave-rel-2")
    segunda = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos, clave="clave-rel-2")
    assert segunda.relacion.id == primera.relacion.id
    assert segunda.encolar  # sigue IMPORTANDO: caída entre el commit y el encolado

    relaciones.procesar_relacion(sesion_lucg, primera.relacion.id)
    tercera = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos, clave="clave-rel-2")
    assert tercera.relacion.id == primera.relacion.id
    assert not tercera.encolar
    total = sesion_lucg.execute(
        text("select count(*) from app.relaciones where cuenta_id = :c"), {"c": cuenta_directo}
    ).scalar_one()
    assert total == 1


def test_cuenta_imile_se_rechaza_sin_tocar_storage(
    sesion_lucg: Session, storage_falso: StorageFalso, cuenta_imile: uuid.UUID, usuario_coordinador: uuid.UUID
) -> None:
    with pytest.raises(CuentaConConector) as e:
        _crear(sesion_lucg, usuario_coordinador, cuenta_imile, fixture_bytes("valida.xlsx"))
    assert e.value.status == 409
    assert len(storage_falso) == 0


def test_cuenta_inactiva_o_sin_contrato_se_rechaza(
    sesion_lucg: Session, storage_falso: StorageFalso, usuario_coordinador: uuid.UUID
) -> None:
    sin_contrato = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    with pytest.raises(Exception) as e:
        _crear(sesion_lucg, usuario_coordinador, sin_contrato, fixture_bytes("valida.xlsx"))
    assert getattr(e.value, "codigo", None) == "CUENTA_SIN_CONTRATO"

    inactiva = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    crear_contrato(sesion_lucg, inactiva, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    sesion_lucg.execute(text("update app.cuentas set estado = 'INACTIVA' where id = :c"), {"c": inactiva})
    with pytest.raises(Exception) as e:
        _crear(sesion_lucg, usuario_coordinador, inactiva, fixture_bytes("valida.xlsx"))
    assert getattr(e.value, "codigo", None) == "CUENTA_INACTIVA"
    assert len(storage_falso) == 0


def test_archivo_sin_cabecera_es_422_antes_de_storage(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    with pytest.raises(Exception) as e:
        _crear(sesion_lucg, usuario_coordinador, cuenta_directo, b"a;b\r\n1;2\r\n", formato="CSV")
    assert getattr(e.value, "codigo", None) == "ARCHIVO_INVALIDO"
    assert len(storage_falso) == 0


# --- procesar ----------------------------------------------------------------------------------------


def test_procesar_crea_envios_bultos_y_lista_esperada(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))

    assert rel.estado == "ABIERTA"
    assert (rel.filas_total, rel.envios_creados, rel.filas_repetidas, rel.filas_error) == (3, 3, 0, 0)
    envios = (
        sesion_lucg.execute(
            text(
                "select e.id, e.estado_operativo::text as estado, r.tipo, r.valor from app.envios e"
                " join app.referencias_externas r on r.envio_id = e.id"
                " where e.cuenta_id = :c order by r.valor"
            ),
            {"c": cuenta_directo},
        )
        .mappings()
        .all()
    )
    assert [(e["estado"], e["tipo"], e["valor"]) for e in envios] == [
        ("GUIA_CREADA", relaciones.TIPO_REFERENCIA, "REL-0001"),
        ("GUIA_CREADA", relaciones.TIPO_REFERENCIA, "REL-0002"),
        ("GUIA_CREADA", relaciones.TIPO_REFERENCIA, "REL-0003"),
    ]
    bultos = sesion_lucg.execute(
        text(
            "select b.codigo, b.custodia_tipo::text as custodia, rb.posicion, rb.codigo_propio"
            " from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
            " where rb.relacion_id = :r order by b.codigo"
        ),
        {"r": rel.id},
    ).all()
    assert [(b.codigo, b.posicion, b.codigo_propio) for b in bultos] == [
        ("PROPIO-A", 1, True),
        ("PROPIO-B", 2, True),
        ("REL-0001", 1, False),
        ("REL-0002#1", 1, False),
        ("REL-0002#2", 2, False),
        ("REL-0002#3", 3, False),
    ]
    assert {b.custodia for b in bultos} == {"ALIADO"}
    filas = _filas(sesion_lucg, rel.id)
    assert [f["resultado"] for f in filas.values()] == ["creada"] * 3
    assert all(f["envio_id"] is not None for f in filas.values())


def test_evento_lleva_actor_usuario_y_payload_sin_datos_personales(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    eventos = (
        sesion_lucg.execute(
            text(
                "select id, tipo::text as tipo, actor_tipo::text as actor_tipo, actor_id, payload"
                " from app.eventos"
                " where cuenta_id = :c"
            ),
            {"c": cuenta_directo},
        )
        .mappings()
        .all()
    )
    assert len(eventos) == 3
    for ev in eventos:
        assert ev["tipo"] == "RELACION_IMPORTADA"
        assert ev["actor_tipo"] == "USUARIO"
        assert ev["actor_id"] == usuario_coordinador
        assert set(ev["payload"]) == {"relacion_id", "fila", "sha256"}
        assert ev["payload"]["relacion_id"] == str(rel.id)
    ids = {ev["id"] for ev in eventos}
    assert relaciones.id_evento(cuenta_directo, rel.id, "REL-0001") in ids


def test_destinatario_y_recaudo_quedan_en_el_envio(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    envio = (
        sesion_lucg.execute(
            text(
                "select e.destinatario, e.municipio_codigo, e.monto_recaudo, e.valor_declarado, e.direccion"
                " from app.envios e join app.referencias_externas r on r.envio_id = e.id"
                " where r.cuenta_id = :c and r.valor = 'REL-0002'"
            ),
            {"c": cuenta_directo},
        )
        .mappings()
        .one()
    )
    assert envio["destinatario"]["nombre"] == "Destinatario Prueba 2"
    assert envio["municipio_codigo"] == "05045"
    assert envio["monto_recaudo"] == 35000
    assert envio["valor_declarado"] == 120000
    sin_recaudo = sesion_lucg.execute(
        text(
            "select e.monto_recaudo, e.destinatario from app.envios e"
            " join app.referencias_externas r on r.envio_id = e.id"
            " where r.cuenta_id = :c and r.valor = 'REL-0003'"
        ),
        {"c": cuenta_directo},
    ).one()
    assert sin_recaudo.monto_recaudo is None
    assert sin_recaudo.destinatario["indicaciones"] == "Entregar en portería"


def test_reprocesar_y_reanudar_no_duplican(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    eventos = _eventos(sesion_lucg, cuenta_directo)

    otra_vez = relaciones.procesar_relacion(sesion_lucg, rel.id)  # ya ABIERTA: no se toca
    assert otra_vez.estado == "ABIERTA"
    # Caída antes de cerrar: la relación quedó IMPORTANDO con todas sus filas escritas.
    sesion_lucg.execute(text("update app.relaciones set estado = 'IMPORTANDO' where id = :r"), {"r": rel.id})
    reanudada = relaciones.procesar_relacion(sesion_lucg, rel.id)

    assert reanudada.estado == "ABIERTA"
    assert reanudada.envios_creados == 3
    assert _eventos(sesion_lucg, cuenta_directo) == eventos
    assert len(_filas(sesion_lucg, rel.id)) == 3
    esperados = sesion_lucg.execute(
        text("select count(*) from app.relacion_bultos where relacion_id = :r"), {"r": rel.id}
    ).scalar_one()
    assert esperados == 6


def test_referencia_ya_anunciada_es_error_sin_valores(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    eventos = _eventos(sesion_lucg, cuenta_directo)
    segunda = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))

    assert segunda.estado == "ABIERTA"
    assert (segunda.envios_creados, segunda.filas_error) == (0, 3)
    filas = _filas(sesion_lucg, segunda.id)
    assert {f["motivo"] for f in filas.values()} == {"ENVIO_YA_ANUNCIADO"}
    assert _eventos(sesion_lucg, cuenta_directo) == eventos
    assert relaciones.avance(sesion_lucg, segunda.id).esperados == 0


def test_con_errores_reporta_codigos_por_fila(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("con_errores.xlsx"))

    assert rel.estado == "ABIERTA"
    assert (rel.filas_total, rel.envios_creados, rel.filas_error) == (8, 1, 7)
    motivos = {n: f["motivo"] for n, f in _filas(sesion_lucg, rel.id).items()}
    assert motivos == {
        2: None,
        3: "REFERENCIA_REPETIDA",
        4: "BULTOS_FUERA_DE_RANGO",
        5: "BULTOS_FUERA_DE_RANGO",
        6: "CODIGOS_NO_COINCIDEN",
        7: "TELEFONO_INVALIDO",
        8: "MUNICIPIO_OBLIGATORIO",
        9: "RECAUDO_INVALIDO",
    }


def test_con_peso_guarda_el_declarado_y_reporta_el_ambiguo(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("con_peso.xlsx"))

    assert (rel.estado, rel.filas_total, rel.envios_creados, rel.filas_error) == ("ABIERTA", 4, 3, 1)
    assert _resultados(sesion_lucg, rel.id) == {
        2: ("creada", None),
        3: ("creada", None),
        4: ("creada", None),
        5: ("error", "PESO_INVALIDO"),
    }
    pesos = sesion_lucg.execute(
        text(
            "select r.valor, e.peso_kg, p.nuevo, p.origen from app.envios e"
            " join app.referencias_externas r on r.envio_id = e.id"
            " left join app.pesos_envio p on p.envio_id = e.id"
            " where e.cuenta_id = :c order by r.valor"
        ),
        {"c": cuenta_directo},
    ).all()
    assert [tuple(p) for p in pesos] == [
        ("PESO-0001", Decimal("4.5"), Decimal("4.5"), "DECLARADO"),
        ("PESO-0002", Decimal("7.25"), Decimal("7.25"), "DECLARADO"),
        ("PESO-0003", None, None, None),
    ]


def test_codigo_repetido_entre_relaciones_se_importa(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """D-01 (ADR-026): el código del bulto es único por envío; otra relación de la cuenta puede repetirlo."""
    primera = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("REF-A", 1, "CAJA-0001")
    )
    segunda = importar_relacion(
        sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("REF-B", 1, "CAJA-0001")
    )

    assert (primera.envios_creados, primera.filas_error) == (1, 0)
    assert (segunda.estado, segunda.envios_creados, segunda.filas_error) == ("ABIERTA", 1, 0)
    envios = sesion_lucg.execute(
        text("select envio_id from app.bultos where cuenta_id = :c and codigo = 'CAJA-0001'"),
        {"c": cuenta_directo},
    ).scalars()
    assert len(set(envios)) == 2  # dos bultos con el mismo código, uno por envío
    assert {f["motivo"] for f in _filas(sesion_lucg, segunda.id).values()} == {None}


#: Filas de un archivo con códigos que chocan entre filas (D-02): código↔código y código↔referencia.
FILAS_CODIGO_REPETIDO = (
    fila_csv("REF-A", 2, '"CAJA-0001;CAJA-0002"'),
    fila_csv("REF-B", 1, "CAJA-0002"),  # código de otra fila
    fila_csv("REF-C", 1, "REF-A"),  # referencia de otra fila
    fila_csv("REF-D"),
)
MOTIVOS_CODIGO_REPETIDO = {
    2: ("creada", None),
    3: ("error", "CODIGO_EN_OTRA_FILA"),
    4: ("error", "CODIGO_EN_OTRA_FILA"),
    5: ("creada", None),
}


def _resultados(s: Session, relacion_id: uuid.UUID) -> dict[int, tuple[str, str | None]]:
    return {n: (f["resultado"], f["motivo"]) for n, f in _filas(s, relacion_id).items()}


def test_codigo_repetido_en_el_archivo_reporta_otra_fila(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """D-02: dentro de una relación un código identifica un solo bulto; el motivo no copia el código."""
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, *FILAS_CODIGO_REPETIDO)

    assert (rel.envios_creados, rel.filas_error) == (2, 2)
    assert _resultados(sesion_lucg, rel.id) == MOTIVOS_CODIGO_REPETIDO
    for f in _filas(sesion_lucg, rel.id).values():
        assert "CAJA" not in (f["motivo"] or "") and "REF-A" not in (f["motivo"] or "")


def test_codigo_repetido_en_el_archivo_al_reanudar_da_los_mismos_motivos(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D-02: con la fila 2 ya hecha, reanudar sigue viendo sus códigos y referencia (se recorren todas)."""
    creada = _crear(
        sesion_lucg, usuario_coordinador, cuenta_directo, _csv(*FILAS_CODIGO_REPETIDO), formato="CSV"
    )
    original = relaciones._procesar_fila

    def cae_en_la_fila_3(s: Session, ctx: Any, numero: int, valida: Any) -> None:
        if numero == 3:
            raise RuntimeError("caída a mitad de la importación")
        original(s, ctx, numero, valida)

    monkeypatch.setattr(relaciones, "_procesar_fila", cae_en_la_fila_3)
    with pytest.raises(RuntimeError):
        relaciones.procesar_relacion(sesion_lucg, creada.relacion.id)
    assert set(_filas(sesion_lucg, creada.relacion.id)) == {2}

    monkeypatch.setattr(relaciones, "_procesar_fila", original)
    reanudada = relaciones.procesar_relacion(sesion_lucg, creada.relacion.id)
    assert (reanudada.estado, reanudada.envios_creados, reanudada.filas_error) == ("ABIERTA", 2, 2)
    assert _resultados(sesion_lucg, creada.relacion.id) == MOTIVOS_CODIGO_REPETIDO


def test_municipio_desconocido(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    datos = _csv(
        "MUN-0001;1;;Destinatario Prueba 1;3000000001;Calle 1;Ciudad Que No Existe;;",
        "MUN-0002;1;;Destinatario Prueba 2;3000000002;Calle 2;turbo;;",
    )
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, datos, formato="CSV")
    filas = _filas(sesion_lucg, rel.id)
    assert (filas[2]["resultado"], filas[2]["motivo"], filas[2]["referencia"]) == (
        "error",
        "MUNICIPIO_DESCONOCIDO",
        "MUN-0001",
    )
    assert filas[3]["resultado"] == "creada"  # por alias, sin tildes ni mayúsculas


def test_recaudo_no_permitido_por_el_contrato(
    sesion_lucg: Session, storage_falso: StorageFalso, usuario_coordinador: uuid.UUID
) -> None:
    cuenta = crear_cuenta(sesion_lucg, tipo="DIRECTO")
    crear_contrato(sesion_lucg, cuenta, {"plazo_dias": 2, "plazo_corte": "fin_de_dia"})
    datos = _csv(
        "REC-0001;1;;Destinatario Prueba 1;3000000001;Calle 1;Apartadó;;25000",
        "REC-0002;1;;Destinatario Prueba 2;3000000002;Calle 2;Apartadó;;0",
    )
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta, datos, formato="CSV")
    filas = _filas(sesion_lucg, rel.id)
    assert filas[2]["motivo"] == "RECAUDO_NO_PERMITIDO"
    assert filas[3]["resultado"] == "creada"


def test_usuario_sin_permiso_de_crear_deja_filas_en_error(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    creada = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    sesion_lucg.execute(
        # repartidor no tiene `envios.crear` (bodega sí, desde 2.4 por ADR-027).
        text("update app.usuarios set roles = array['repartidor'] where id = :u"),
        {"u": usuario_coordinador},
    )
    rel = relaciones.procesar_relacion(sesion_lucg, creada.relacion.id)
    assert rel.filas_error == 3
    assert {f["motivo"] for f in _filas(sesion_lucg, rel.id).values()} == {"EVENTO_SIN_PERMISO"}
    assert _eventos(sesion_lucg, cuenta_directo) == 0


def test_csv_excel_es_co(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    datos = fixture_bytes("excel_es_co.csv")
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, datos, formato="CSV")
    assert (rel.estado, rel.envios_creados, rel.filas_error) == ("ABIERTA", 2, 0)
    sha = hashlib.sha256(datos).hexdigest()
    assert ("importaciones", f"relaciones/2026-12-09/{sha}.csv") in storage_falso


def test_original_ausente_o_alterado_deja_fallida(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    datos = fixture_bytes("valida.xlsx")
    sha = hashlib.sha256(datos).hexdigest()
    clave = ("importaciones", f"relaciones/2026-12-09/{sha}.xlsx")

    creada = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos)
    del storage_falso[clave]
    rel = relaciones.procesar_relacion(sesion_lucg, creada.relacion.id)
    assert (rel.estado, rel.codigo_error) == ("FALLIDA", "ORIGINAL_NO_ENCONTRADO")

    otra = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos)
    storage_falso[clave] = fixture_bytes("con_codigos.xlsx")
    rel = relaciones.procesar_relacion(sesion_lucg, otra.relacion.id)
    assert (rel.estado, rel.codigo_error) == ("FALLIDA", relaciones.SHA256_NO_COINCIDE)
    assert _eventos(sesion_lucg, cuenta_directo) == 0


def test_fallida_con_la_misma_clave_crea_otra(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    datos = fixture_bytes("valida.xlsx")
    primera = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos, clave="clave-rel-f")
    relaciones.marcar_fallida(sesion_lucg, primera.relacion.id, "PRUEBA")
    segunda = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, datos, clave="clave-rel-f")
    assert segunda.relacion.id != primera.relacion.id
    assert segunda.encolar


def test_fallo_despues_de_crear_envios_deja_la_relacion_abierta_y_recibible(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ME-02: si ya hay envíos creados, el fallo no deja huérfanos: ABIERTA con el código del error."""
    creada = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))

    def caido(s: Session, relacion_id: uuid.UUID) -> RelacionOut:
        raise RuntimeError("fallo al cerrar")

    monkeypatch.setattr(relaciones, "_cerrar", caido)
    with pytest.raises(RuntimeError):
        relaciones.procesar_relacion(sesion_lucg, creada.relacion.id)
    relaciones.marcar_fallida(sesion_lucg, creada.relacion.id, "ERROR_INESPERADO")

    rel = relaciones.leer_relacion(sesion_lucg, creada.relacion.id)
    assert (rel.estado, rel.codigo_error) == ("ABIERTA", "ERROR_INESPERADO")
    assert (rel.envios_creados, rel.filas_error) == (3, 0)
    codigo = sesion_lucg.execute(
        text(
            "select b.codigo from app.relacion_bultos rb join app.bultos b on b.id = rb.bulto_id"
            " where rb.relacion_id = :r order by b.codigo limit 1"
        ),
        {"r": rel.id},
    ).scalar_one()
    lectura = lecturas.recibir(
        sesion_lucg,
        principal=principal(usuario_bodega),
        relacion_id=rel.id,
        codigo=codigo,
        danado=None,
        hora_dispositivo=datetime(2026, 12, 9, 15, 0, tzinfo=UTC),
    )
    assert lectura.resultado == "RECIBIDO"


def test_fallo_sin_envios_creados_sigue_fallida(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    creada = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    relaciones.marcar_fallida(sesion_lucg, creada.relacion.id, "PRUEBA")
    rel = relaciones.leer_relacion(sesion_lucg, creada.relacion.id)
    assert (rel.estado, rel.codigo_error, rel.envios_creados) == ("FALLIDA", "PRUEBA", 0)


# --- avance, consultas y D-02 --------------------------------------------------------------------------


def test_avance_de_una_relacion_recien_importada(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    avance = relaciones.avance(sesion_lucg, rel.id)
    assert avance.model_dump() == {
        "esperados": 6,
        "recibidos": 0,
        "faltantes": 6,
        "sobrantes": 0,
        "danados": 0,
    }


def test_detalle_pagina_el_reporte_y_listar_filtra(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = _importar(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("con_errores.xlsx"))

    pagina = relaciones.detalle(sesion_lucg, rel.id, limite=3)
    assert [f.fila for f in pagina.filas] == [2, 3, 4]
    assert pagina.siguiente_fila == 5
    assert pagina.avance.esperados == 1
    errores = relaciones.detalle(sesion_lucg, rel.id, resultado="error", desde_fila=8)
    assert [f.fila for f in errores.filas] == [8, 9]
    assert errores.siguiente_fila is None

    lista = relaciones.listar(sesion_lucg, cuenta_id=cuenta_directo, estado="ABIERTA", posicion=0, limite=10)
    assert lista.total == 1
    assert lista.items[0].id == rel.id
    assert lista.items[0].cuenta_nombre.startswith("Cuenta directo")
    vacia = relaciones.listar(sesion_lucg, cuenta_id=cuenta_directo, estado="CERRADA", posicion=0, limite=10)
    assert vacia.total == 0

    with pytest.raises(RelacionNoEncontrada):
        relaciones.detalle(sesion_lucg, uuid.uuid4())


def test_cuentas_para_relacion_excluye_imile_e_inactivas(
    sesion_lucg: Session, cuenta_directo: uuid.UUID, cuenta_imile: uuid.UUID
) -> None:
    inactiva = crear_cuenta(sesion_lucg, tipo="OCASIONAL")
    sesion_lucg.execute(text("update app.cuentas set estado = 'INACTIVA' where id = :c"), {"c": inactiva})
    ids = {c.id for c in relaciones.cuentas_para_relacion(sesion_lucg)}
    assert cuenta_directo in ids
    assert cuenta_imile not in ids
    assert inactiva not in ids


def test_relacion_importando_no_bloquea_el_cierre_imile(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    """D-02: la relación no vive en app.importaciones; el cierre de mes IMILE no la ve."""
    creada = _crear(sesion_lucg, usuario_coordinador, cuenta_directo, fixture_bytes("valida.xlsx"))
    assert creada.relacion.estado == "IMPORTANDO"
    en_curso = sesion_lucg.execute(IMPORTACIONES_EN_CURSO).mappings().all()
    assert creada.relacion.id not in {f["id"] for f in en_curso}
    assert cuenta_directo not in {f["cuenta_id"] for f in en_curso}


# --- piezas compartidas con la captura (fase 2.4, D-02, D-04; ADR-027 §4) ----------------------------


def test_relacion_out_admite_relacion_de_captura() -> None:
    """Pitfall 4: una relación CAPTURA no tiene sha256 ni formato y expone su origen."""
    ahora = datetime.now(UTC)
    rel = RelacionOut.model_validate(
        {
            "id": uuid.uuid4(),
            "cuenta_id": uuid.uuid4(),
            "cuenta_nombre": "Cuenta",
            "nombre_archivo": "Captura en consola",
            "sha256": None,
            "formato": None,
            "origen": "CAPTURA",
            "fecha_anunciada": FECHA,
            "estado": "ABIERTA",
            "filas_total": None,
            "envios_creados": 0,
            "filas_repetidas": 0,
            "filas_error": 0,
            "codigo_error": None,
            "creado_por": uuid.uuid4(),
            "creado_en": ahora,
            "actualizado_en": ahora,
            "cerrada_en": None,
        }
    )
    assert (rel.origen, rel.sha256, rel.formato) == ("CAPTURA", None, None)


def _no_anunciado(s: Session, relacion_id: uuid.UUID, codigo: str) -> None:
    s.execute(
        text(
            "update app.relacion_bultos rb set anunciado = false from app.bultos b"
            " where b.id = rb.bulto_id and rb.relacion_id = :r and b.codigo = :c"
        ),
        {"r": relacion_id, "c": codigo},
    )


def test_avance_no_cuenta_bultos_no_anunciados_salvo_danados(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    """D-02: un bulto con `anunciado = false` no suma a esperados ni a recibidos; sí a dañados."""
    rel = importar_relacion(
        sesion_lucg,
        usuario_coordinador,
        cuenta_directo,
        fila_csv("A1", 1, "CA-1"),
        fila_csv("A2", 1, "CA-2"),
        fila_csv("A3", 1, "CA-3"),
    )
    hora = datetime(2026, 12, 9, 14, 0, tzinfo=UTC)
    foto = poner_foto(storage_falso, cuenta_directo)
    p = principal(usuario_bodega)
    dano = DanoIn(causa="DANO", origen="EXTERNO", foto_id=foto)
    for codigo, danado in (("CA-1", None), ("CA-2", dano)):
        lecturas.recibir(
            sesion_lucg, principal=p, relacion_id=rel.id, codigo=codigo, danado=danado, hora_dispositivo=hora
        )
    fijar_contexto(sesion_lucg, None)
    _no_anunciado(sesion_lucg, rel.id, "CA-1")
    _no_anunciado(sesion_lucg, rel.id, "CA-2")
    avance = relaciones.avance(sesion_lucg, rel.id)
    assert avance.model_dump() == {
        "esperados": 1,
        "recibidos": 0,
        "faltantes": 1,
        "sobrantes": 0,
        "danados": 1,
    }


def test_armar_datos_envio_igual_que_la_fila(cuenta_directo: uuid.UUID) -> None:
    fila = plantilla.validar_datos(
        {
            "bultos": 2,
            "destinatario": "Destinatario Prueba",
            "telefono": "3000000000",
            "direccion": "Calle 1",
            "municipio": "Apartadó",
            "recaudo": "10.000",
            "observaciones": "Portón verde",
            "peso_kg": "7,2",
        },
        referencia="REF-1",
    )
    envio, codigos = relaciones.armar_datos_envio(
        cuenta_id=cuenta_directo,
        fila=fila,
        tipo_referencia=relaciones.TIPO_REFERENCIA,
        municipios={clave_catalogo("Apartadó"): "05045"},
        recaudo_permitido=True,
        remitente={"nombre": "Quien Envía", "telefono": "3001112233"},
    )
    assert codigos == [("REF-1#1", False), ("REF-1#2", False)]
    assert envio.referencias == [("referencia_cuenta", "REF-1")]
    assert envio.bultos == ["REF-1#1", "REF-1#2"]
    assert envio.municipio_codigo == "05045"
    assert envio.destinatario == {
        "nombre": "Destinatario Prueba",
        "telefono": "3000000000",
        "indicaciones": "Portón verde",
    }
    assert envio.remitente == {"nombre": "Quien Envía", "telefono": "3001112233"}
    assert envio.monto_recaudo == 10000
    assert envio.peso_kg == Decimal("7.2")

    for municipios, recaudo, motivo in (
        ({clave_catalogo("Apartadó"): "05045"}, False, "RECAUDO_NO_PERMITIDO"),
        ({}, True, "MUNICIPIO_DESCONOCIDO"),
    ):
        with pytest.raises(ErrorFila) as e:
            relaciones.armar_datos_envio(
                cuenta_id=cuenta_directo,
                fila=fila,
                tipo_referencia=relaciones.TIPO_REFERENCIA,
                municipios=municipios,
                recaudo_permitido=recaudo,
            )
        assert e.value.motivo == motivo


def test_contexto_cuenta_lee_catalogo_y_recaudo(sesion_lucg: Session, cuenta_directo: uuid.UUID) -> None:
    fijar_contexto(sesion_lucg, None)
    municipios, recaudo_permitido = relaciones.contexto_cuenta(sesion_lucg, cuenta_directo)
    assert recaudo_permitido is True
    assert clave_catalogo("Apartadó") in municipios


def test_insertar_bultos_no_anunciados(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("B1", 2))
    # Un envío sin relación (como el de un sobrante capturado) entra a la relación sin ser anunciado.
    fijar_contexto(sesion_lucg, principal(usuario_coordinador, "coordinador"))
    envio_id = registrar_evento(
        sesion_lucg,
        EventoNuevo(
            id=uuid.uuid4(),
            tipo=TipoEvento.ENVIO_CREADO,
            actor_tipo=ActorTipo.USUARIO,
            actor_id=usuario_coordinador,
        ),
        envio_nuevo=DatosEnvioNuevo(cuenta_id=cuenta_directo, referencias=[("captura", "B2")], bultos=["B2"]),
    ).envio_id
    relaciones.insertar_bultos(
        sesion_lucg,
        relacion_id=rel.id,
        cuenta_id=cuenta_directo,
        envio_id=envio_id,
        codigos=[("B2", False)],
        anunciado=False,
    )
    filas = sesion_lucg.execute(
        text("select posicion, anunciado from app.relacion_bultos where relacion_id = :r and envio_id = :e"),
        {"r": rel.id, "e": envio_id},
    ).all()
    assert [tuple(f) for f in filas] == [(1, False)]
    assert relaciones.avance(sesion_lucg, rel.id).esperados == 2


@pytest.mark.parametrize(
    ("estado", "origen", "esperado"),
    [
        ("ABIERTA", "ARCHIVO", True),
        ("ABIERTA", "CAPTURA", True),
        ("EN_RECEPCION", "ARCHIVO", True),
        ("EN_RECEPCION", "CAPTURA", True),
        ("CERRADA", "ARCHIVO", True),
        ("CERRADA", "CAPTURA", False),
        ("IMPORTANDO", "ARCHIVO", False),
        ("FALLIDA", "ARCHIVO", False),
    ],
)
def test_recibe_por_estado_y_origen(estado: str, origen: str, esperado: bool) -> None:
    """ADR-027 §4: una relación de captura CERRADA no recibe; una por archivo CERRADA sí (ADR-024)."""
    assert lecturas.recibe(estado, origen) is esperado


def test_estado_recepcion_lista_sobrantes_con_envio(
    sesion_lucg: Session,
    storage_falso: StorageFalso,
    cuenta_directo: uuid.UUID,
    usuario_coordinador: uuid.UUID,
    usuario_bodega: uuid.UUID,
) -> None:
    rel = importar_relacion(sesion_lucg, usuario_coordinador, cuenta_directo, fila_csv("S1", 1))
    lecturas.registrar_sobrante(
        sesion_lucg,
        principal=principal(usuario_bodega),
        relacion_id=rel.id,
        codigo="AJENO-9",
        observacion=None,
        foto_id=None,
        ahora=AHORA,
    )
    fijar_contexto(sesion_lucg, None)
    envio_id, guia = sesion_lucg.execute(
        text(
            "select e.id, e.guia_lucg from app.envios e join app.referencias_externas x on x.envio_id = e.id"
            " where x.cuenta_id = :c and x.valor = 'S1'"
        ),
        {"c": cuenta_directo},
    ).one()
    estado = lecturas.estado_recepcion(sesion_lucg, rel.id)
    assert [(x.envio_id, x.guia_lucg) for x in estado.sobrantes] == [(None, None)]
    sesion_lucg.execute(
        text("update app.recepcion_novedades set envio_id = :e where relacion_id = :r"),
        {"e": envio_id, "r": rel.id},
    )
    estado = lecturas.estado_recepcion(sesion_lucg, rel.id)
    assert [(x.envio_id, x.guia_lucg) for x in estado.sobrantes] == [(envio_id, guia)]
