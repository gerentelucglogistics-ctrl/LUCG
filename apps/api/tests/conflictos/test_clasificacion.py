"""Clasificación de los rechazos de la cola (D-01, ADR-034 §1): negocio va a la bandeja, técnico a Sentry.

La guardia recorre con `ast` los `errores.py` de los módulos que producen motivos de rechazo y exige que
todo código esté en exactamente una de `NEGOCIO`, `TECNICO` o `NO_ALCANZABLE`, y que ninguna lista tenga
códigos que ya no existen (molde de las listas explícitas de `tests/test_rls_completa.py`). Pruebas puras:
sin base.
"""

import ast
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.modules.conflictos import clasificacion
from app.modules.conflictos.clasificacion import (
    AVISAR_A_SENTRY,
    NEGOCIO,
    NO_ALCANZABLE,
    TECNICO,
    es_de_negocio,
)
from app.modules.conflictos.errores import (
    CONFLICTO_RESUELTO,
    NADA_QUE_APLICAR,
    NO_APLICABLE,
    ConflictoNoEncontrado,
    ConflictoResolucion,
)

MODULOS = Path(__file__).resolve().parents[2] / "app" / "modules"
#: Módulos cuyos códigos pueden llegar como `motivo` de un ítem de la cola, más el propio `conflictos`.
MODULOS_GUARDADOS = ("sync", "entregas", "novedades", "envios", "hojas_ruta", "conflictos")


def _es_codigo(valor: object) -> bool:
    return isinstance(valor, str) and len(valor) > 1 and valor.isupper() and valor.replace("_", "").isalpha()


def _codigos_de(archivo: Path) -> set[str]:
    """Constantes de módulo `NOMBRE = "TEXTO"` y literales pasados primero a `super().__init__(...)` o a
    `ErrorDominio(...)`."""
    arbol = ast.parse(archivo.read_text(encoding="utf-8"))
    codigos: set[str] = set()
    for nodo in arbol.body:
        if (
            isinstance(nodo, ast.Assign)
            and len(nodo.targets) == 1
            and isinstance(nodo.targets[0], ast.Name)
            and _es_codigo(nodo.targets[0].id)
            and isinstance(nodo.value, ast.Constant)
            and _es_codigo(nodo.value.value)
        ):
            codigos.add(nodo.value.value)
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Call) or not nodo.args:
            continue
        f = nodo.func
        es_super_init = (
            isinstance(f, ast.Attribute)
            and f.attr == "__init__"
            and isinstance(f.value, ast.Call)
            and isinstance(f.value.func, ast.Name)
            and f.value.func.id == "super"
        )
        es_error_dominio = isinstance(f, ast.Name) and f.id == "ErrorDominio"
        primero = nodo.args[0]
        if (
            (es_super_init or es_error_dominio)
            and isinstance(primero, ast.Constant)
            and _es_codigo(primero.value)
        ):
            codigos.add(primero.value)
    return codigos


def _codigos_existentes() -> set[str]:
    codigos: set[str] = set()
    for modulo in MODULOS_GUARDADOS:
        codigos |= _codigos_de(MODULOS / modulo / "errores.py")
    return codigos


def test_guardia_todo_codigo_clasificado_y_sin_entradas_obsoletas() -> None:
    existentes = _codigos_existentes()
    clasificados = NEGOCIO | TECNICO | NO_ALCANZABLE
    faltan = sorted(existentes - clasificados)
    sobran = sorted(clasificados - existentes)
    assert not faltan, f"Códigos sin clasificar en conflictos/clasificacion.py: {faltan}"
    assert not sobran, f"Códigos clasificados que ya no existen en ningún errores.py: {sobran}"


def test_guardia_detecta_constantes_y_literales(tmp_path: Path) -> None:
    archivo = tmp_path / "errores.py"
    archivo.write_text(
        "from app.core.errors import ErrorDominio\n"
        'NUEVO_CODIGO_X = "NUEVO_CODIGO_X"\n'
        '_MENSAJES = {NUEVO_CODIGO_X: "texto"}\n'
        "class A(ErrorDominio):\n"
        "    def __init__(self) -> None:\n"
        '        super().__init__("OTRO_CODIGO", "Mensaje", status=409)\n'
        "def f() -> ErrorDominio:\n"
        '    return ErrorDominio("TERCER_CODIGO", "Mensaje")\n',
        encoding="utf-8",
    )
    assert _codigos_de(archivo) == {"NUEVO_CODIGO_X", "OTRO_CODIGO", "TERCER_CODIGO"}


def test_grupos_disjuntos() -> None:
    assert not NEGOCIO & TECNICO
    assert not NEGOCIO & NO_ALCANZABLE
    assert not TECNICO & NO_ALCANZABLE


@pytest.mark.parametrize(
    "codigo",
    [
        "TIPO_NO_ADMITIDO",
        "PAYLOAD_INVALIDO",
        "ITEM_REUTILIZADO",
        "EVENTO_SIN_PERMISO",
        "CORRECCION_SIN_PERMISO",
        "BULTO_NO_ENCONTRADO",
    ],
)
def test_tecnicos(codigo: str) -> None:
    assert codigo in TECNICO
    assert es_de_negocio(codigo) is False


@pytest.mark.parametrize(
    "codigo",
    [
        "HOJA_CERRADA",
        "YA_EN_BODEGA",
        "YA_ENTREGADO",
        "LO_TIENE_OTRO",
        "NO_EN_TU_HOJA",
        "HOJA_INVALIDA",
        "HOJA_DE_OTRO_REPARTIDOR",
        "SIN_HOJA",
        "TELEFONO_DESACTIVADO",
        "HOJA_SIN_SALIDA",
        "TRANSICION_INVALIDA",
        "NO_LO_TIENES",
        "CUSTODIO_INVALIDO",
        "RECEPTOR_NO_PERMITIDO",
        "FIRMA_DELEGADA_NO_PERMITIDA",
        "EVIDENCIA_REQUERIDA",
        "RECAUDO_REQUERIDO",
        "RECAUDO_DISTINTO",
        "RECAUDO_YA_COBRADO",
        "RECAUDO_NO_PERMITIDO",
        "CAUSA_INVALIDA",
        "NOTA_REQUERIDA",
        "FECHA_ACORDADA_INVALIDA",
        "FECHA_FUERA_DE_VENTANA",
        "REGLAS_CONTRATO_INVALIDAS",
    ],
)
def test_negocio(codigo: str, monkeypatch: pytest.MonkeyPatch) -> None:
    captura = MagicMock()
    monkeypatch.setattr(clasificacion.sentry_sdk, "capture_message", captura)
    assert codigo in NEGOCIO
    assert es_de_negocio(codigo) is True
    if codigo in AVISAR_A_SENTRY:
        captura.assert_called_once()
        (mensaje,), kwargs = captura.call_args
        assert mensaje == f"conflictos: rechazo de negocio por configuración {codigo}"
        assert kwargs == {"level": "warning"}
    else:
        captura.assert_not_called()


def test_avisar_a_sentry_es_subconjunto_de_negocio() -> None:
    assert AVISAR_A_SENTRY == {"REGLAS_CONTRATO_INVALIDAS"}
    assert AVISAR_A_SENTRY <= NEGOCIO


def test_tecnico_no_va_a_sentry_desde_aqui(monkeypatch: pytest.MonkeyPatch) -> None:
    captura = MagicMock()
    monkeypatch.setattr(clasificacion.sentry_sdk, "capture_message", captura)
    assert es_de_negocio("TIPO_NO_ADMITIDO") is False
    captura.assert_not_called()


@pytest.mark.parametrize("codigo", ["CODIGO_INVENTADO_X", "CONFLICTO_RESUELTO"])
def test_desconocido_o_no_alcanzable_es_negocio_y_se_reporta_solo_el_codigo(
    codigo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    captura = MagicMock()
    monkeypatch.setattr(clasificacion.sentry_sdk, "capture_message", captura)
    assert es_de_negocio(codigo) is True
    captura.assert_called_once()
    (mensaje,), kwargs = captura.call_args
    assert codigo in mensaje
    assert mensaje == f"conflictos: código sin clasificar {codigo}"
    assert kwargs == {"level": "warning"}


def test_errores_de_conflictos() -> None:
    e = ConflictoNoEncontrado()
    assert e.status == 404
    assert e.codigo == "CONFLICTO_NO_ENCONTRADO"
    for codigo in (CONFLICTO_RESUELTO, NO_APLICABLE, NADA_QUE_APLICAR):
        r = ConflictoResolucion(codigo)
        assert r.status == 409
        assert r.codigo == codigo
        assert codigo in NO_ALCANZABLE
    assert "CONFLICTO_NO_ENCONTRADO" in NO_ALCANZABLE
