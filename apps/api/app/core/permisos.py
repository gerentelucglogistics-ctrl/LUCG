"""Matriz de permisos por rol (D-04). Una sola fuente en código; `docs/dominio/permisos.md` la documenta.

Cambiarla es un PR con prueba (`tests/test_permisos.py` compara doc, código y `app.roles`); no se edita
en base.
Los permisos de un usuario son la unión de los de sus roles (D-03). La consola solo oculta menús con ellos
(comodidad, no seguridad): la API responde 403 por sí sola.
"""

from collections.abc import Iterable

INTERNOS: frozenset[str] = frozenset({"superadministrador", "coordinador", "bodega", "repartidor"})
EXTERNOS: frozenset[str] = frozenset({"administrador", "operador", "consulta"})

_S, _C, _B, _R = "superadministrador", "coordinador", "bodega", "repartidor"
_A, _O, _Q = "administrador", "operador", "consulta"

PERMISOS: dict[str, frozenset[str]] = {
    "sistema.diagnostico": frozenset({_S}),
    "envios.ver": frozenset({_S, _C, _B, _R, _A, _O, _Q}),
    "envios.corregir": frozenset({_S, _C}),
    "importacion.ver": frozenset({_S, _C}),
    "importacion.ejecutar": frozenset({_S, _C}),
    "seguimiento.ver": frozenset({_S, _C}),
    "calidad.ver": frozenset({_S, _C}),
    "catalogos.ver": frozenset({_S, _C}),
    "liquidacion.ver": frozenset({_S, _C}),
    "liquidacion.editar": frozenset({_S, _C}),
    "liquidacion.cerrar": frozenset({_S, _C}),
    "prueba_campo.registrar": frozenset({_S, _R}),
    "cuentas.ver": frozenset({_S, _C}),
    "cuentas.editar": frozenset({_S, _C}),
    "contratos.editar": frozenset({_S, _C}),
    "usuarios.ver": frozenset({_S, _C}),
    "usuarios.invitar": frozenset({_S, _C}),
    "usuarios.invitar_superior": frozenset({_S}),
    "usuarios.desactivar": frozenset({_S, _C}),
    "cuenta_usuarios.gestionar": frozenset({_A}),
    "aceptaciones.registrar": frozenset({_S, _C, _B, _R, _A, _O, _Q}),
}


def permisos_de(roles: Iterable[str]) -> frozenset[str]:
    """Unión de los permisos de los roles (D-03)."""
    roles = frozenset(roles)
    return frozenset(p for p, quienes in PERMISOS.items() if quienes & roles)


def ambito_requerido(permiso: str) -> str | None:
    """`lucg` si solo roles internos tienen el permiso, `cuenta` si solo externos, None si ambos (D-02)."""
    quienes = PERMISOS[permiso]
    if quienes <= INTERNOS:
        return "lucg"
    if quienes <= EXTERNOS:
        return "cuenta"
    return None
