"""El correo del reporte diario (D-01, D-03, D-08 de 4.2, UI-SPEC superficie 1, T-4.2-31..33).

El redactor se prueba sobre contenidos armados a mano; la cola, sobre reportes emitidos en la transacción de
`sesion_lucg`, con `storage_falso` y el proveedor `memoria`. Ningún correo real.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.correo import Mensaje, ProveedorCorreoNoDisponible, TransporteMemoria
from app.modules.envios.exportacion import MIME_XLSX
from app.modules.recepcion import notificaciones
from app.modules.recepcion.errores import SinDestinatarios
from app.modules.reportes import archivo
from app.modules.reportes.contenido import AvisoDatos, ContenidoDiario, CuentaReporte, TotalesDiario
from app.modules.reportes.correo_diario import mensaje_diario
from app.modules.reportes.errores import ReporteNoEncontrado, ReporteSinContenido
from tests.conftest import StorageFalso
from tests.envios.conftest import Actores
from tests.fabricas import crear_cuenta
from tests.recepcion.test_notificaciones import TransporteQueFallaPrimero
from tests.reportes.conftest import (
    CORREO_REPORTE,
    DIA,
    TRAMOS_ENCENDIDO,
    ahora_de,
    contratos_en_tramos,
)
from tests.reportes.test_calculo_diario import crear, hora
from tests.reportes.test_diario import emitir_dia, fila

#: Hora de envío: las 07:05 de Bogotá del día siguiente a `DIA`.
AHORA = ahora_de(DIA) + timedelta(minutes=5)
#: Datos del destinatario que no pueden salir en el correo (ADR-024).
CENTINELAS = ("Zoraida Quintanamarca", "3009998877", "Calle Centinela 123")

_NOTIFICACIONES = text("select * from app.notificaciones where reporte_diario_id = :r order by creado_en, id")


def contenido(
    *,
    cuenta: str = "Tienda Uno",
    telefono: str | None = "3000000000",
    aviso: AvisoDatos | None = None,
    despues: int = 0,
    correcciones: int = 0,
    **totales: int,
) -> dict[str, Any]:
    cifras = dict.fromkeys(TotalesDiario.model_fields, 0) | totales
    return ContenidoDiario(
        cuenta=CuentaReporte(id=uuid.uuid4(), nombre=cuenta),
        dia=DIA,
        emitido_en=ahora_de(DIA),
        datos_hasta=ahora_de(DIA),
        aviso_datos=aviso,
        telefono=telefono,
        totales=TotalesDiario(**cifras),
        registrados_despues=despues,
        correcciones=correcciones,
        movimientos=[],
        pendientes=[],
        no_derivables=[],
    ).model_dump(mode="json")


def redactar(**datos: Any) -> Mensaje:
    return mensaje_diario(contenido(**datos), ["a@x.test"], b"PK-excel")


def parrafos(m: Mensaje) -> list[str]:
    return m.texto.removesuffix("\n").split("\n\n")


# --- redactor ------------------------------------------------------------------------------------------


def test_asunto_y_parrafos_en_el_orden_de_la_interfaz() -> None:
    m = redactar(
        aviso=AvisoDatos(ultimo_archivo_en=datetime(2040, 3, 11, 23, 30, tzinfo=UTC)),
        despues=3,
        correcciones=2,
        recibidos=42,
        entregados=30,
        con_novedad=5,
        devueltos=1,
        pendientes=120,
        vencidos=8,
    )

    assert m.para == ("a@x.test",)
    assert m.asunto == "LUCG · Reporte diario del 12/03/2040 · Tienda Uno"
    assert parrafos(m) == [
        "Le enviamos el reporte de Tienda Uno del 12/03/2040. El detalle por guía va en el Excel adjunto.",
        "Atención: el último archivo de entregas de IMILE se cargó el 11/03/2040 18:30. Las entregas que"
        " falten saldrán en el siguiente reporte, con su fecha real.",
        "Recibidos en el día: 42\nEntregados en el día: 30\nCon novedad en el día: 5\n"
        "Devueltos en el día: 1\nPendientes al cierre del día: 120 (8 vencidos)",
        "Los totales cuentan envíos, no bultos. Un envío puede estar en más de una fila.",
        "Los totales incluyen 3 movimientos de días anteriores que se registraron tarde. En el Excel"
        " llevan la marca «Registrada después».",
        "2 movimientos ya informados se corrigieron. Están en el Excel como «Corrección» y no cambian los"
        " totales de este día.",
        "Para consultar una novedad, llame a LUCG al 3000000000 o responda este correo.",
        "Datos registrados hasta el 13/03/2040 07:00 (hora de Colombia).",
        "LUCG LOGISTICS",
    ]
    (adjunto,) = m.adjuntos
    assert (adjunto.nombre, adjunto.mime, adjunto.datos) == (
        "reporte-diario-2040-03-12.xlsx",
        MIME_XLSX,
        b"PK-excel",
    )


def test_las_cinco_filas_salen_en_cero_y_sin_frases_de_mas() -> None:
    m = redactar()

    assert parrafos(m)[1] == (
        "Recibidos en el día: 0\nEntregados en el día: 0\nCon novedad en el día: 0\n"
        "Devueltos en el día: 0\nPendientes al cierre del día: 0 (0 vencidos)"
    )
    assert len(parrafos(m)) == 6
    assert "Atención" not in m.texto and "tarde" not in m.texto and "Corrección" not in m.texto


def test_singular_de_vencidos_registrados_despues_y_correcciones() -> None:
    m = redactar(despues=1, correcciones=1, pendientes=120, vencidos=1)

    assert "Pendientes al cierre del día: 120 (1 vencido)" in m.texto
    assert (
        "Los totales incluyen 1 movimiento de un día anterior que se registró tarde. En el Excel lleva la"
        " marca «Registrada después»." in parrafos(m)
    )
    assert (
        "1 movimiento ya informado se corrigió. Está en el Excel como «Corrección» y no cambia los totales de"
        " este día." in parrafos(m)
    )


def test_sin_telefono_pide_responder_el_correo() -> None:
    m = redactar(telefono=None)

    assert "Para consultar una novedad, responda este correo." in parrafos(m)
    for cuerpo in (m.texto, m.html):
        assert "llame" not in cuerpo and "por confirmar" not in cuerpo and "3000000000" not in cuerpo


def test_la_tabla_de_totales_en_html() -> None:
    m = redactar(recibidos=42)

    assert '<table border="1" cellpadding="8" style="border-collapse:collapse">' in m.html
    assert '<tr><th scope="row" align="left">Recibidos en el día</th><td align="right">42</td></tr>' in m.html
    assert m.html.count("<tr>") == 5
    assert "Recibidos en el día: 42" in m.texto
    assert m.html.endswith("<p>LUCG LOGISTICS</p>")


def test_nombre_y_telefono_se_limpian_y_se_escapan() -> None:
    m = redactar(cuenta="Tienda <script>x</script> & Cía\r\nBcc: y@z.test", telefono='300<b>\n"1"')

    assert "\r" not in m.asunto and "\n" not in m.asunto
    assert m.asunto.endswith("· Tienda <script>x</script> & Cía Bcc: y@z.test")
    assert "<script>" not in m.html and "<b>" not in m.html
    assert "&lt;script&gt;x&lt;/script&gt; &amp; Cía Bcc: y@z.test" in m.html
    assert "300&lt;b&gt; &quot;1&quot;" in m.html


# --- la cola -------------------------------------------------------------------------------------------


def emitido(
    s: Session, actores: Actores, cuenta: uuid.UUID, storage_falso: StorageFalso, *, con_excel: bool = True
) -> tuple[uuid.UUID, uuid.UUID]:
    """(reporte de `DIA` con un envío pendiente, su notificación)."""
    crear(s, actores, cuenta, hora(0, 8)).recibir(hora(0, 9))
    reporte = emitir_dia(s, cuenta).reporte_id
    if con_excel:
        archivo.procesar_reporte(s, reporte)
    (n,) = notificaciones_de(s, reporte)
    return reporte, n["id"]


def notificaciones_de(s: Session, reporte_id: uuid.UUID) -> list[Any]:
    return list(s.execute(_NOTIFICACIONES, {"r": reporte_id}).mappings())


def enviar(s: Session, nid: uuid.UUID, transporte: Any, ahora: datetime = AHORA) -> str | None:
    return notificaciones.enviar(s, nid, transporte=transporte, ahora=ahora)


def test_dos_intentos_llevan_el_mismo_correo_aunque_cambien_cuenta_y_telefono(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    monkeypatch.setattr(get_settings(), "telefono_coordinacion", "3000000000")
    reporte, nid = emitido(s, actores, cuenta_con_reporte, storage_falso)
    nombre = fila(s, reporte)["contenido"]["cuenta"]["nombre"]
    transporte = TransporteQueFallaPrimero(ProveedorCorreoNoDisponible)

    assert enviar(s, nid, transporte) == "PENDIENTE"
    s.execute(
        text("update app.cuentas set nombre = :n where id = :c"),
        {"n": f"{nombre} SAS", "c": cuenta_con_reporte},
    )
    monkeypatch.setattr(get_settings(), "telefono_coordinacion", "3111111111")
    assert enviar(s, nid, transporte, AHORA + timedelta(minutes=1)) == "ENVIADA"

    (clave1, m1), (clave2, m2) = transporte.intentados
    assert clave1 == clave2 == str(nid)
    assert (m2.asunto, m2.texto, m2.html, m2.adjuntos) == (m1.asunto, m1.texto, m1.html, m1.adjuntos)
    assert m1.asunto.endswith(f"· {nombre}") and "3000000000" in m1.texto
    assert m1.adjuntos[0].datos == storage_falso["reportes", fila(s, reporte)["xlsx_ruta"]]
    (n,) = notificaciones_de(s, reporte)
    assert (n["estado"], n["intentos"]) == ("ENVIADA", 2)


def test_un_excel_cambiado_en_storage_no_se_envia(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    reporte, nid = emitido(s, actores, cuenta_con_reporte, storage_falso)
    ruta = fila(s, reporte)["xlsx_ruta"]
    storage_falso["reportes", ruta] = b"otro archivo"
    avisos: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(notificaciones.sentry_sdk, "capture_message", lambda m, **kw: avisos.append((m, kw)))

    assert enviar(s, nid, correo_memoria) == "FALLIDA"

    assert correo_memoria.enviados == []
    (n,) = notificaciones_de(s, reporte)
    assert (n["estado"], n["codigo_error"], n["enviada_en"]) == ("FALLIDA", "INTEGRIDAD_REPORTE", None)
    ((mensaje, argumentos),) = avisos
    assert mensaje == "reportes: el Excel guardado no coincide con su huella"
    assert argumentos == {"level": "error", "tags": {"notificacion_id": str(nid)}}


def test_sin_excel_todavia_sigue_pendiente_sin_contar(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
) -> None:
    s = sesion_lucg
    reporte, nid = emitido(s, actores, cuenta_con_reporte, storage_falso, con_excel=False)

    assert enviar(s, nid, correo_memoria) == "PENDIENTE"

    (n,) = notificaciones_de(s, reporte)
    assert (n["intentos"], n["codigo_error"], n["primer_intento_en"]) == (0, None, None)
    assert correo_memoria.enviados == []


def test_cada_cuenta_recibe_lo_suyo_y_nada_personal(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
) -> None:
    """T-4.2-31 y ADR-024: contenido, destinatarios y archivo de la misma cuenta; sin guías ni datos."""
    s = sesion_lucg
    otra = crear_cuenta(s, "Otra cuenta del reporte", tipo="DIRECTO")
    s.execute(
        text("update app.cuentas set correos_notificacion = array['otra@x.test'] where id = :c"), {"c": otra}
    )
    contratos_en_tramos(s, otra, TRAMOS_ENCENDIDO)
    persona = dict(zip(("nombre", "telefono", "direccion"), CENTINELAS, strict=True))
    guia = crear(s, actores, cuenta_con_reporte, hora(0, 8), persona).recibir(hora(0, 9)).guia
    propio = emitir_dia(s, cuenta_con_reporte).reporte_id
    archivo.procesar_reporte(s, propio)
    ajeno, nid_ajeno = emitido(s, actores, otra, storage_falso)

    for nid in (notificaciones_de(s, propio)[0]["id"], nid_ajeno):
        assert enviar(s, nid, correo_memoria) == "ENVIADA"

    uno, dos = (m for _, m in correo_memoria.enviados)
    assert (uno.para, dos.para) == ((CORREO_REPORTE,), ("otra@x.test",))
    assert dos.asunto.endswith("· Otra cuenta del reporte")
    assert "Otra cuenta del reporte" not in uno.asunto + uno.texto + uno.html
    assert dos.adjuntos[0].datos == storage_falso["reportes", fila(s, ajeno)["xlsx_ruta"]]
    assert uno.adjuntos[0].datos == storage_falso["reportes", fila(s, propio)["xlsx_ruta"]]
    for parte in (uno.asunto, uno.texto, uno.html):
        for prohibido in (*CENTINELAS, guia, "$", "monto", "multa"):
            assert prohibido not in parte


# --- reenvío (D-05) ------------------------------------------------------------------------------------


def reenviar(s: Session, reporte_id: uuid.UUID, actor: uuid.UUID) -> uuid.UUID:
    return notificaciones.reenviar_reporte(s, reporte_id, actor_id=actor, ahora=AHORA)


def poner_correos(s: Session, cuenta: uuid.UUID, *correos: str) -> None:
    s.execute(
        text("update app.cuentas set correos_notificacion = :e where id = :c"),
        {"e": list(correos), "c": cuenta},
    )


def test_reenviar_un_enviado_repite_el_correo_a_los_destinatarios_de_hoy(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
    correo_memoria: TransporteMemoria,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    s = sesion_lucg
    monkeypatch.setattr(get_settings(), "telefono_coordinacion", "3000000000")
    reporte, primera = emitido(s, actores, cuenta_con_reporte, storage_falso)
    assert enviar(s, primera, correo_memoria) == "ENVIADA"
    poner_correos(s, cuenta_con_reporte, "nuevo@x.test", "otro@x.test")
    s.execute(
        text("update app.cuentas set nombre = nombre || ' SAS' where id = :c"), {"c": cuenta_con_reporte}
    )
    monkeypatch.setattr(get_settings(), "telefono_coordinacion", "3111111111")

    nueva = reenviar(s, reporte, actores["coordinador"])

    assert nueva != primera
    # Con la nueva en curso, pedirlo otra vez no crea otra (T-4.2-34).
    assert reenviar(s, reporte, actores["coordinador"]) == nueva
    filas = {n["id"]: (n["estado"], n["destinatarios"]) for n in notificaciones_de(s, reporte)}
    assert filas == {
        primera: ("ENVIADA", [CORREO_REPORTE]),
        nueva: ("PENDIENTE", ["nuevo@x.test", "otro@x.test"]),
    }

    assert enviar(s, nueva, correo_memoria, AHORA + timedelta(days=2)) == "ENVIADA"

    (_, m1), (clave, m2) = correo_memoria.enviados
    assert clave == str(nueva)
    assert m2.para == ("nuevo@x.test", "otro@x.test")
    assert (m2.asunto, m2.texto, m2.html, m2.adjuntos) == (m1.asunto, m1.texto, m1.html, m1.adjuntos)

    auditoria = (
        s.execute(
            text("select * from app.auditoria where accion = 'REPORTE_DIARIO_REENVIADO' and objeto_id = :r"),
            {"r": reporte},
        )
        .mappings()
        .one()
    )
    assert (auditoria["actor_id"], auditoria["objeto"]) == (actores["coordinador"], "reporte_diario")
    assert auditoria["valor_anterior"] == {"notificaciones_fallidas": 0, "notificaciones_enviadas": 1}
    assert auditoria["valor_nuevo"]["notificacion_id"] == str(nueva)
    assert auditoria["valor_nuevo"]["destinatarios"] == 2
    assert "@" not in str(dict(auditoria))


def test_reenviar_sin_destinatarios_sin_contenido_o_inexistente(
    sesion_lucg: Session,
    actores: Actores,
    cuenta_con_reporte: uuid.UUID,
    storage_falso: StorageFalso,
) -> None:
    s = sesion_lucg
    vacio = emitir_dia(s, cuenta_con_reporte, -1).reporte_id
    reporte, _ = emitido(s, actores, cuenta_con_reporte, storage_falso)
    s.execute(
        text("update app.notificaciones set estado = 'FALLIDA' where reporte_diario_id = :r"), {"r": reporte}
    )
    poner_correos(s, cuenta_con_reporte)

    with pytest.raises(SinDestinatarios):
        reenviar(s, reporte, actores["coordinador"])
    with pytest.raises(ReporteSinContenido) as sin_contenido:
        reenviar(s, vacio, actores["coordinador"])
    with pytest.raises(ReporteNoEncontrado) as inexistente:
        reenviar(s, uuid.uuid4(), actores["coordinador"])

    assert (sin_contenido.value.codigo, sin_contenido.value.status) == ("REPORTE_SIN_CONTENIDO", 409)
    assert (inexistente.value.codigo, inexistente.value.status) == ("REPORTE_NO_ENCONTRADO", 404)
    assert len(notificaciones_de(s, reporte)) == 1 and notificaciones_de(s, vacio) == []
