"""La matriz de permisos del código es la del documento y la de app.roles (D-04, T-2.1-21)."""

import re
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal, requiere_permiso
from app.core.permisos import EXTERNOS, INTERNOS, PERMISOS, ambito_requerido, permisos_de

RAIZ = Path(__file__).resolve().parents[3]
DOC = RAIZ / "docs" / "dominio" / "permisos.md"
ROLES_DOC = [
    "superadministrador",
    "coordinador",
    "bodega",
    "repartidor",
    "administrador",
    "operador",
    "consulta",
]


# Copia de celdas/tablas de tests/envios/test_estados_vs_doc.py (no se importa entre pruebas).
def celdas(linea: str) -> list[str]:
    return [c.strip() for c in linea.strip().strip("|").split("|")]


def tablas(texto: str) -> list[tuple[list[str], list[list[str]]]]:
    res: list[tuple[list[str], list[list[str]]]] = []
    lineas = texto.split("\n")
    i = 0
    while i < len(lineas):
        linea = lineas[i]
        if linea.startswith("|") and i + 1 < len(lineas) and re.match(r"^\|[\s:|-]+\|?\s*$", lineas[i + 1]):
            cab = celdas(linea)
            filas = []
            i += 2
            while i < len(lineas) and lineas[i].startswith("|"):
                filas.append(celdas(lineas[i]))
                i += 1
            res.append((cab, filas))
            continue
        i += 1
    return res


def _principal(roles: list[str], org_tipo: str = "lucg") -> Principal:
    return Principal(user_id="u", org_tipo=org_tipo, org_id=None, roles=roles)


def test_matriz_igual_al_documento() -> None:
    encontradas = [t for t in tablas(DOC.read_text(encoding="utf-8")) if t[0][0] == "permiso"]
    assert len(encontradas) == 1
    cab, filas = encontradas[0]
    assert cab == ["permiso", *ROLES_DOC]
    doc = {
        f[0]: frozenset(r for r, marca in zip(ROLES_DOC, f[1:], strict=True) if marca == "✓") for f in filas
    }
    assert [f[0] for f in filas] == list(doc), "permiso repetido en el documento"
    assert doc == PERMISOS


def test_roles_del_codigo_son_los_de_app_roles(sesion_lucg: Session) -> None:
    en_base = {f[0] for f in sesion_lucg.execute(text("select codigo from app.roles")).all()}
    assert INTERNOS | EXTERNOS == en_base
    assert INTERNOS.isdisjoint(EXTERNOS)
    ambitos = dict(sesion_lucg.execute(text("select codigo, ambito from app.roles")).all())
    assert {r for r, a in ambitos.items() if a == "lucg"} == INTERNOS
    assert {r for r, a in ambitos.items() if a == "cuenta"} == EXTERNOS


def test_todo_permiso_usa_roles_conocidos() -> None:
    for quienes in PERMISOS.values():
        assert quienes
        assert quienes <= INTERNOS | EXTERNOS


def test_union_de_roles() -> None:
    assert permisos_de(["bodega", "repartidor"]) == permisos_de(["bodega"]) | permisos_de(["repartidor"])
    assert "hojas_ruta.mia" in permisos_de(["bodega", "repartidor"])
    assert "hojas_ruta.mia" not in permisos_de(["bodega"])
    assert permisos_de([]) == frozenset()


def test_superadministrador_tiene_todo_permiso_interno() -> None:
    esperados = {p for p, q in PERMISOS.items() if q & INTERNOS}
    assert permisos_de(["superadministrador"]) == esperados
    assert "cuenta_usuarios.gestionar" not in esperados


def test_permisos_clave_de_cada_decision() -> None:
    assert PERMISOS["cuentas.editar"] == {"superadministrador", "coordinador"}  # D-05
    assert PERMISOS["contratos.editar"] == {"superadministrador", "coordinador"}  # D-05
    assert PERMISOS["usuarios.invitar_superior"] == {"superadministrador"}  # D-16
    assert PERMISOS["cuenta_usuarios.gestionar"] == {"administrador"}  # D-14
    assert {"bodega", "repartidor"} <= PERMISOS["envios.ver"]  # D-02
    assert {"bodega", "repartidor"} <= PERMISOS["aceptaciones.registrar"]


def test_ambito_por_permiso() -> None:
    assert ambito_requerido("cuentas.editar") == "lucg"
    assert ambito_requerido("cuenta_usuarios.gestionar") == "cuenta"
    assert ambito_requerido("envios.ver") is None
    # Fase 2.2 (D-08): crear y anular guías los tienen internos y externos, sin ámbito fijo.
    assert ambito_requerido("envios.crear") is None
    assert ambito_requerido("envios.anular") is None
    assert ambito_requerido("envios.siniestro") == "lucg"


NUEVOS_2_3 = frozenset(
    {"relaciones.ver", "relaciones.importar", "relaciones.cerrar", "actas.ver", "actas.gestionar"}
)


def test_permisos_de_relaciones_y_actas() -> None:
    """Fase 2.3 (D-07, D-11, D-12, T-2.3-10): bodega ve y recibe; importar, cerrar y gestionar actas, solo
    superadministrador y coordinador."""
    bodega = permisos_de(["bodega"])
    assert {"relaciones.ver", "actas.ver", "envios.recibir"} <= bodega
    assert bodega.isdisjoint({"relaciones.importar", "relaciones.cerrar", "actas.gestionar"})
    assert NUEVOS_2_3 <= permisos_de(["coordinador"])
    assert NUEVOS_2_3 <= permisos_de(["superadministrador"])
    assert permisos_de(["repartidor"]).isdisjoint(NUEVOS_2_3)


def test_ningun_externo_tiene_permisos_de_relaciones_ni_actas() -> None:
    """T-2.3-11: WR-03 sigue en 5.2; ningún rol externo recibe permisos de 2.3."""
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_2_3)
    for permiso in NUEVOS_2_3:
        assert ambito_requerido(permiso) == "lucg"


NUEVOS_2_4 = frozenset({"envios.capturar", "etiquetas.imprimir"})


def test_permisos_de_captura_y_etiquetas() -> None:
    """Fase 2.4 (D-01, D-02, D-07, D-08, ADR-027): bodega crea el envío de un sobrante e imprime etiquetas;
    la puerta «Nuevo envío» es de superadministrador y coordinador."""
    assert PERMISOS["envios.crear"] == INTERNOS - {"repartidor"} | {"administrador", "operador"}
    assert PERMISOS["envios.capturar"] == {"superadministrador", "coordinador"}
    assert PERMISOS["etiquetas.imprimir"] == {"superadministrador", "coordinador", "bodega"}
    assert ambito_requerido("envios.capturar") == "lucg"
    assert ambito_requerido("etiquetas.imprimir") == "lucg"
    assert "envios.capturar" not in permisos_de(["bodega"])


def test_ningun_externo_captura_ni_imprime_etiquetas() -> None:
    """T-2.4-07, T-2.4-08: la captura por la cuenta es de 5.2; ningún externo imprime etiquetas."""
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_2_4)
    assert permisos_de(["repartidor"]).isdisjoint(NUEVOS_2_4)


NUEVOS_2_5 = frozenset({"inventario.contar", "inventario.cerrar"})


def test_permisos_de_inventario() -> None:
    """Fase 2.5 (D-12, ADR-028, T-2.5-01): bodega y coordinador cuentan; solo coordinador y superadministrador
    cierran y anulan."""
    assert PERMISOS["inventario.contar"] == {"superadministrador", "coordinador", "bodega"}
    assert PERMISOS["inventario.cerrar"] == {"superadministrador", "coordinador"}
    for permiso in NUEVOS_2_5:
        assert ambito_requerido(permiso) == "lucg"
    assert "inventario.cerrar" not in permisos_de(["bodega"])


def test_ningun_externo_cuenta_inventario() -> None:
    """T-2.5-02: la cuenta no ve inventario hasta 5.2; el repartidor no cuenta."""
    externos_y_repartidor = permisos_de(EXTERNOS | {"repartidor"})
    assert not {p for p in externos_y_repartidor if p.startswith("inventario.")}


_S, _C, _B, _R = "superadministrador", "coordinador", "bodega", "repartidor"
NUEVOS_3_1 = {
    "vehiculos.ver": {_S, _C, _B},
    "vehiculos.editar": {_S, _C},
    "hojas_ruta.ver": {_S, _C, _B},
    "hojas_ruta.crear": {_S, _C},
    "hojas_ruta.asignar": {_S, _C, _B},
    "hojas_ruta.salida": {_S, _C, _B},
    "hojas_ruta.mia": {_S, _R},
}


def test_permisos_de_rutas_y_vehiculos() -> None:
    """Fase 3.1 (D-08, D-14, ADR-029, T-3.1-01): bodega asigna y desasigna (`envios.asignar`) y despacha;
    coordinador crea hojas y edita vehículos; el repartidor solo ve su hoja y no arma hojas (D-04)."""
    assert PERMISOS["envios.asignar"] == {_S, _C, _B}
    for permiso, quienes in NUEVOS_3_1.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    repartidor = permisos_de([_R])
    assert repartidor.isdisjoint({"envios.asignar", "hojas_ruta.asignar", "hojas_ruta.crear"})
    assert "hojas_ruta.mia" in repartidor
    assert permisos_de([_B]).isdisjoint({"hojas_ruta.crear", "vehiculos.editar"})


def test_ningun_externo_ve_rutas_ni_vehiculos() -> None:
    """T-3.1-02: vehículos y hojas son de la operación de LUCG; ningún rol externo los ve."""
    externos = permisos_de(EXTERNOS)
    assert not {p for p in externos if p.startswith(("vehiculos.", "hojas_ruta."))}
    assert "envios.asignar" not in externos


NUEVOS_3_2 = {
    "dispositivos.registrar": {_S, _R},
    "sync.eventos": {_S, _R},
    "repartidores.telefono_ver": {_S, _C},
    "repartidores.telefono_revocar": {_S, _C},
}


def test_permisos_de_telefono_y_sync() -> None:
    """Fase 3.2 (D-01, D-02, D-13, ADR-030, T-3.2-01): el repartidor registra su teléfono y sincroniza su
    cola; el coordinador ve el teléfono activo y lo revoca. Bodega no revoca (D-02)."""
    for permiso, quienes in NUEVOS_3_2.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert {"dispositivos.registrar", "sync.eventos"} <= permisos_de([_R])
    assert permisos_de([_R]).isdisjoint({"repartidores.telefono_ver", "repartidores.telefono_revocar"})
    assert permisos_de([_B]).isdisjoint(NUEVOS_3_2)


def test_ningun_externo_tiene_telefono_ni_sync() -> None:
    """T-3.2-01: los teléfonos son del personal de LUCG; ningún rol externo registra, sincroniza, ve ni
    revoca."""
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_3_2)


NUEVOS_3_3 = {
    "entregas.ver": {_S, _C},
    "recaudo.ver": {_S, _C},
}


def test_permisos_de_entrega_y_recaudo() -> None:
    """Fase 3.3 (D-10, D-16, D-24, ADR-031, A7, T-3.3-02): la prueba de entrega (documento enmascarado) y el
    recaudo en poder los ven superadministrador y coordinador; bodega y repartidor no."""
    for permiso, quienes in NUEVOS_3_3.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_B]).isdisjoint(NUEVOS_3_3)
    assert permisos_de([_R]).isdisjoint(NUEVOS_3_3)


def test_ningun_externo_ve_entregas_ni_recaudo() -> None:
    """T-3.3-01, T-3.3-02: la publicación de la prueba a la cuenta está diferida (HP-06); ningún rol externo
    la ve ni ve el dinero en poder del repartidor."""
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_3_3)


NUEVOS_3_4 = {
    "hojas_ruta.cierre": {_S, _C, _B},
    "hojas_ruta.faltante": {_S, _C},
    "hojas_ruta.legalizar": {_S, _C},
    "novedades.ver": {_S, _C, _B},
    "novedades.decidir": {_S, _C},
}


def test_permisos_de_cierre_y_novedades() -> None:
    """Fase 3.4 (D-09..D-16, ADR-033 §9, T-3.4-01): bodega escanea el retorno y registra la decisión
    automática (`envios.decidir_novedad` por evento) pero no confirma FALTANTE, no legaliza ni decide desde la
    consola; el repartidor no cierra ni decide."""
    assert PERMISOS["envios.decidir_novedad"] == {_S, _C, _B}
    for permiso, quienes in NUEVOS_3_4.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_B]).isdisjoint({"hojas_ruta.faltante", "hojas_ruta.legalizar", "novedades.decidir"})
    assert permisos_de([_R]).isdisjoint(NUEVOS_3_4)
    assert "envios.decidir_novedad" not in permisos_de([_R])


def test_ningun_externo_cierra_ni_decide() -> None:
    """T-3.4-01, T-3.4-02: el cierre de ruta, el FALTANTE, la legalización y las novedades son de la operación
    de LUCG; ningún rol externo los tiene ni decide novedades por evento."""
    externos = permisos_de(EXTERNOS)
    assert externos.isdisjoint(NUEVOS_3_4)
    assert "envios.decidir_novedad" not in externos


NUEVOS_3_5 = {
    "conflictos.ver": {_S, _C},
    "conflictos.resolver": {_S, _C},
}


def test_permisos_de_conflictos() -> None:
    """Fase 3.5 (D-04, ADR-034 §6, T-3.5-01): la bandeja de conflictos es del coordinador (y del
    superadministrador), con ámbito lucg. Aplicar exige además `envios.corregir` por evento (doble puerta)."""
    for permiso, quienes in NUEVOS_3_5.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert PERMISOS["envios.corregir"] == {_S, _C}


def test_ningun_externo_ni_bodega_ve_conflictos() -> None:
    """T-3.5-01: bodega, repartidor y las cuentas no ven ni resuelven conflictos (D-04)."""
    assert permisos_de([_B]).isdisjoint(NUEVOS_3_5)
    assert permisos_de([_R]).isdisjoint(NUEVOS_3_5)
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_3_5)


NUEVOS_4_1 = {
    "envios.confirmar_devolucion": {_S, _C},
    "devoluciones.ver": {_S, _C, _B},
    "devoluciones.armar": {_S, _C, _B},
    "devoluciones.decidir": {_S, _C},
    "devoluciones.confirmar": {_S, _C},
}


def test_permisos_de_devoluciones() -> None:
    """Fase 4.1 (D-07, D-11, ADR-035, T-4.1-01): bodega arma y cierra el lote (`envios.devolver` por evento);
    decidir la devolución y confirmar el recibo son del coordinador. El repartidor no participa."""
    assert PERMISOS["envios.devolver"] == {_S, _C, _B}
    for permiso, quienes in NUEVOS_4_1.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_R]).isdisjoint({*NUEVOS_4_1, "envios.devolver"})


def test_ningun_externo_tiene_permisos_de_devoluciones() -> None:
    """T-4.1-01: las cuentas no ven ni tocan lotes de devolución hasta 5.2."""
    assert permisos_de(EXTERNOS).isdisjoint({*NUEVOS_4_1, "envios.devolver"})


NUEVOS_4_2 = {
    "reportes.ver": {_S, _C},
    "reportes.reenviar": {_S, _C},
    "facturables.ver": {_S, _C},
    "facturables.confirmar": {_S, _C},
}


def test_permisos_de_reportes_y_facturables() -> None:
    """Fase 4.2 (ADR-036 §10, T-4.2-01): el reporte diario y la lista de facturables los ven, reenvían y
    confirman superadministrador y coordinador; bodega y repartidor no."""
    for permiso, quienes in NUEVOS_4_2.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_B]).isdisjoint(NUEVOS_4_2)
    assert permisos_de([_R]).isdisjoint(NUEVOS_4_2)


def test_ningun_externo_ve_reportes_ni_facturables() -> None:
    """T-4.2-01: la cuenta recibe el reporte por correo; no lo consulta en la plataforma hasta 5.2."""
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_4_2)


NUEVOS_4_3 = {
    "operacion.ver": {_S, _C},
    "indicadores.ver": {_S, _C},
    "pqr.ver": {_S, _C},
    "pqr.gestionar": {_S, _C},
}


def test_permisos_de_tablero_indicadores_y_pqr() -> None:
    """Fase 4.3 (D-09, ADR-037 §13, T-4.3-01): tablero, indicadores y PQR son de superadministrador y
    coordinador; bodega y repartidor no."""
    for permiso, quienes in NUEVOS_4_3.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_B]).isdisjoint(NUEVOS_4_3)
    assert permisos_de([_R]).isdisjoint(NUEVOS_4_3)


def test_ningun_externo_ve_tablero_indicadores_ni_pqr() -> None:
    """T-4.3-01: las cuentas no ven PQR ni tablero hasta el portal (5.2)."""
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_4_3)


NUEVOS_4_4 = {
    "cruce.ver": {_S, _C},
    "cruce.anotar": {_S, _C},
    "cruce.corregir_error": {_S},
}


def test_permisos_del_cruce_diario() -> None:
    """Fase 4.4 (D-09, ADR-038 §10, T-4.4-04): coordinador y superadministrador ven y anotan el cruce; solo el
    superadministrador marca un error corregido."""
    for permiso, quienes in NUEVOS_4_4.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_B]).isdisjoint(NUEVOS_4_4)
    assert permisos_de([_R]).isdisjoint(NUEVOS_4_4)
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_4_4)


NUEVOS_5_1 = {
    "tarifas.ver": {_S, _C},
    "tarifas.editar": {_S},
    "precios.resolver": {_S, _C},
    "envios.corregir_peso": {_S, _C, _B},
}


def test_permisos_de_tarifas_y_peso() -> None:
    """Fase 5.1 (D-16, ADR-040 §12, T-5.1-05): solo el superadministrador cambia tarifas; el coordinador las
    ve y resuelve; bodega solo corrige el peso."""
    for permiso, quienes in NUEVOS_5_1.items():
        assert PERMISOS[permiso] == quienes, permiso
        assert ambito_requerido(permiso) == "lucg", permiso
    assert permisos_de([_B]) & set(NUEVOS_5_1) == {"envios.corregir_peso"}
    assert permisos_de([_R]).isdisjoint(NUEVOS_5_1)
    assert permisos_de(EXTERNOS).isdisjoint(NUEVOS_5_1)


def test_coordinador_lucg_edita_cuentas() -> None:
    p = _principal(["coordinador"])
    assert requiere_permiso("cuentas.editar")(p) is p


def test_administrador_de_cuenta_no_edita_cuentas() -> None:
    with pytest.raises(HTTPException) as e:
        requiere_permiso("cuentas.editar")(_principal(["administrador"], "cuenta"))
    assert e.value.status_code == 403
    assert e.value.detail == "Sin permiso"


def test_ambito_externo_con_rol_interno_no_pasa() -> None:
    """T-2.1-20: un principal de cuenta con nombre de rol interno (imposible en base) recibe 403."""
    with pytest.raises(HTTPException) as e:
        requiere_permiso("cuentas.editar")(_principal(["coordinador"], "cuenta"))
    assert e.value.status_code == 403


def test_ambito_interno_con_rol_externo_no_pasa() -> None:
    with pytest.raises(HTTPException):
        requiere_permiso("cuenta_usuarios.gestionar")(_principal(["administrador"], "lucg"))


def test_gestionar_usuarios_de_cuenta_solo_administrador() -> None:
    dep = requiere_permiso("cuenta_usuarios.gestionar")
    p = _principal(["administrador"], "cuenta")
    assert dep(p) is p
    with pytest.raises(HTTPException):
        dep(_principal(["superadministrador"]))


def test_ruta_con_dos_actores() -> None:
    dep = requiere_permiso("usuarios.invitar", "cuenta_usuarios.gestionar")
    assert dep.permisos == frozenset({"usuarios.invitar", "cuenta_usuarios.gestionar"})
    coordinador = _principal(["coordinador"])
    administrador = _principal(["administrador"], "cuenta")
    assert dep(coordinador) is coordinador
    assert dep(administrador) is administrador
    with pytest.raises(HTTPException):
        dep(_principal(["consulta"], "cuenta"))


def test_permiso_inexistente_falla_al_crear_la_dependencia() -> None:
    with pytest.raises(KeyError):
        requiere_permiso("no.existe")
    with pytest.raises(ValueError, match="al menos un permiso"):
        requiere_permiso()
