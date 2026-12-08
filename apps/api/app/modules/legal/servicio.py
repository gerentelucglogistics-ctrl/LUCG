"""Registro y lectura de aceptaciones legales (fase 2.1, D-21, ADR-022)."""

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.idempotency import ejecutar_idempotente
from app.core.restricciones import savepoint
from app.modules.legal.errores import AceptacionDuplicada, TextoLegalNoPublicado
from app.modules.legal.esquemas import AceptacionIn, AceptacionOut

_COLUMNAS = (
    "id, cuenta_id, usuario_id, texto_codigo, version, hash_texto, aceptado_en, aceptado_en_dispositivo"
)


def _registrar(s: Session, p: Principal, datos: AceptacionIn) -> dict[str, Any]:
    hash_texto = s.execute(
        text("select hash_texto from app.textos_legales where codigo = :c and version = :v"),
        {"c": datos.texto_codigo, "v": datos.version},
    ).scalar_one_or_none()
    if hash_texto is None:
        raise TextoLegalNoPublicado
    with savepoint(s, "aceptaciones_legales_unica", AceptacionDuplicada):
        fila = (
            s.execute(
                text(
                    "insert into app.aceptaciones_legales"
                    " (cuenta_id, usuario_id, texto_codigo, version, hash_texto, aceptado_en_dispositivo)"
                    " values (:cuenta, :usuario, :c, :v, :h, :d)"
                    " returning id, cuenta_id, usuario_id, texto_codigo, version, hash_texto, aceptado_en,"
                    " aceptado_en_dispositivo"
                ),
                {
                    "cuenta": p.org_id,  # nulo para el personal de LUCG (ADR-022)
                    "usuario": p.user_id,
                    "c": datos.texto_codigo,
                    "v": datos.version,
                    "h": hash_texto,
                    "d": datos.aceptado_en_dispositivo,
                },
            )
            .mappings()
            .one()
        )
    return AceptacionOut.model_validate(dict(fila)).model_dump(mode="json")


def registrar_aceptacion(s: Session, p: Principal, clave: str, datos: AceptacionIn) -> AceptacionOut:
    """Registra la aceptación del usuario que llama, una sola vez por (ámbito, clave)."""
    respuesta = ejecutar_idempotente(
        s,
        # Por usuario (WR-04): la aceptación es un acto propio; dos personas con la misma clave y el mismo cuerpo
        # nunca comparten la respuesta guardada.
        ambito=f"aceptaciones:{p.org_id or 'lucg'}:{p.user_id}",
        clave=clave,
        cuerpo=datos.model_dump(mode="json"),
        ejecutar=lambda: _registrar(s, p, datos),
    )
    return AceptacionOut.model_validate(respuesta)


def listar_propias(s: Session, p: Principal) -> list[AceptacionOut]:
    """Solo las aceptaciones del usuario que llama (la RLS de cuenta mostraría las de toda la cuenta)."""
    filas = (
        s.execute(
            text(
                f"select {_COLUMNAS} from app.aceptaciones_legales where usuario_id = :u"  # noqa: S608
                " order by aceptado_en, id"
            ),
            {"u": uuid.UUID(p.user_id)},
        )
        .mappings()
        .all()
    )
    return [AceptacionOut.model_validate(dict(f)) for f in filas]
