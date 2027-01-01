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
    "cuentas.ver": frozenset({_S, _C}),
    "cuentas.editar": frozenset({_S, _C}),
    "contratos.editar": frozenset({_S, _C}),
    "usuarios.ver": frozenset({_S, _C}),
    "usuarios.invitar": frozenset({_S, _C}),
    "usuarios.invitar_superior": frozenset({_S}),
    "usuarios.desactivar": frozenset({_S, _C}),
    "cuenta_usuarios.gestionar": frozenset({_A}),
    "aceptaciones.registrar": frozenset({_S, _C, _B, _R, _A, _O, _Q}),
    # Permisos por tipo de evento (fase 2.2, D-06..D-09); el mapa evento → permiso vive en
    # `modules/envios/permisos_evento.py`. `envios.corregir` (arriba) cubre CORRECCION.
    # bodega crea el envío de un sobrante (fase 2.4, D-02, ADR-027).
    "envios.crear": frozenset({_S, _C, _B, _A, _O}),
    "envios.anular": frozenset({_S, _C, _A, _O}),
    "envios.recibir": frozenset({_S, _C, _B}),
    "envios.clasificar": frozenset({_S, _C, _B}),
    "envios.bloquear": frozenset({_S, _C, _B}),
    "envios.desbloquear": frozenset({_S, _C}),
    # bodega asigna y desasigna por escaneo (fase 3.1, D-08, ADR-029).
    "envios.asignar": frozenset({_S, _C, _B}),
    "envios.custodia_repartidor": frozenset({_S, _R}),
    "envios.ruta": frozenset({_S, _R}),
    "envios.intentos": frozenset({_S, _R}),
    "envios.reprogramar": frozenset({_S, _C, _R}),
    "envios.retornar": frozenset({_S, _C, _B}),
    "envios.faltante": frozenset({_S, _C}),
    # bodega decide solo por la puerta del retorno (D-16, ADR-033 §9); las decisiones de la consola exigen
    # `novedades.decidir`.
    "envios.decidir_novedad": frozenset({_S, _C, _B}),
    # bodega cierra el lote solo por la ruta con `devoluciones.armar` (fase 4.1, D-07, ADR-035 §11); el recibo
    # (DEVUELTO) exige `envios.confirmar_devolucion`.
    "envios.devolver": frozenset({_S, _C, _B}),
    "envios.transportador_tercero": frozenset({_S, _C}),
    "envios.siniestro": frozenset({_S, _C}),
    "recaudo.cobrar": frozenset({_S, _C, _R}),
    "recaudo.legalizar": frozenset({_S, _C}),
    "recaudo.girar": frozenset({_S, _C}),
    # Fase 2.3, recepción por relación y actas (D-07, D-11, D-12). `envios.recibir` (arriba) cubre lecturas,
    # fotos, sobrantes y emisión del acta; ningún rol externo recibe estos (WR-03 sigue en 5.2).
    "relaciones.ver": frozenset({_S, _C, _B}),
    "relaciones.importar": frozenset({_S, _C}),
    "relaciones.cerrar": frozenset({_S, _C}),
    "actas.ver": frozenset({_S, _C, _B}),
    "actas.gestionar": frozenset({_S, _C}),
    # Fase 2.4, captura rápida y etiqueta LUCG (D-01, D-07, D-08, ADR-027). `envios.capturar` es la puerta
    # «Nuevo envío» de la consola; la captura por la cuenta es de 5.2.
    "envios.capturar": frozenset({_S, _C}),
    "etiquetas.imprimir": frozenset({_S, _C, _B}),
    # Fase 2.5, clasificación, bloqueos e inventario (D-12, ADR-028). Clasificar, retener y desbloquear
    # usan los permisos por evento de 2.2 (`envios.clasificar`, `envios.bloquear`, `envios.desbloquear`);
    # la corrección de zona usa `envios.corregir`.
    "inventario.contar": frozenset({_S, _C, _B}),
    "inventario.cerrar": frozenset({_S, _C}),
    # Fase 3.1, hojas de ruta y vehículos (D-08, D-14, ADR-029). ASIGNADO/DESASIGNADO siguen con
    # `envios.asignar` y CUSTODIA_REPARTIDOR/TRANSFERENCIA con `envios.custodia_repartidor` (permisos por
    # evento de 2.2); estos son los de las rutas de la API. Ninguno de rechazo (D-04, PR-11).
    "vehiculos.ver": frozenset({_S, _C, _B}),
    "vehiculos.editar": frozenset({_S, _C}),
    "hojas_ruta.ver": frozenset({_S, _C, _B}),
    "hojas_ruta.crear": frozenset({_S, _C}),
    "hojas_ruta.asignar": frozenset({_S, _C, _B}),
    "hojas_ruta.salida": frozenset({_S, _C, _B}),
    "hojas_ruta.mia": frozenset({_S, _R}),
    # Fase 3.2, teléfono del repartidor y sincronización (D-01, D-02, D-13, ADR-030). El repartidor registra
    # su teléfono y sube su cola; el coordinador ve el teléfono activo y lo revoca (no es sanción, PR-11).
    "dispositivos.registrar": frozenset({_S, _R}),
    "sync.eventos": frozenset({_S, _R}),
    "repartidores.telefono_ver": frozenset({_S, _C}),
    "repartidores.telefono_revocar": frozenset({_S, _C}),
    # Fase 3.3, prueba de entrega y recaudo en poder (D-10, D-16, D-24, ADR-031). La subida de evidencias
    # usa `sync.eventos`; bodega no ve la prueba ni el dinero (A7).
    "entregas.ver": frozenset({_S, _C}),
    "recaudo.ver": frozenset({_S, _C}),
    # Fase 3.4, cierre de ruta y novedades (D-09..D-16, ADR-033). Retorno, FALTANTE, legalización y
    # decisiones usan además los permisos por evento (`envios.retornar`, `envios.faltante`,
    # `recaudo.legalizar`, `envios.decidir_novedad`). Confirmar el FALTANTE, legalizar y autorizar un
    # intento extra son del coordinador.
    "hojas_ruta.cierre": frozenset({_S, _C, _B}),
    "hojas_ruta.faltante": frozenset({_S, _C}),
    "hojas_ruta.legalizar": frozenset({_S, _C}),
    "novedades.ver": frozenset({_S, _C, _B}),
    "novedades.decidir": frozenset({_S, _C}),
    # Fase 3.5, bandeja de conflictos (D-04, ADR-034 §6). Solo el coordinador: bodega no (D-04). Aplicar
    # exige además `envios.corregir` por evento (la CORRECCION a ENTREGADO).
    "conflictos.ver": frozenset({_S, _C}),
    "conflictos.resolver": frozenset({_S, _C}),
    # Fase 4.1, devoluciones (ADR-035): bodega arma y cierra el lote (D-07); decidir la devolución (D-01) y
    # confirmar el recibo (D-11) son del coordinador. `envios.confirmar_devolucion` es el del evento DEVUELTO.
    "envios.confirmar_devolucion": frozenset({_S, _C}),
    "devoluciones.ver": frozenset({_S, _C, _B}),
    "devoluciones.armar": frozenset({_S, _C, _B}),
    "devoluciones.decidir": frozenset({_S, _C}),
    "devoluciones.confirmar": frozenset({_S, _C}),
    # Fase 4.2, reporte diario y facturables (ADR-036). Ningún rol externo, bodega ni repartidor.
    "reportes.ver": frozenset({_S, _C}),
    "reportes.reenviar": frozenset({_S, _C}),
    "facturables.ver": frozenset({_S, _C}),
    "facturables.confirmar": frozenset({_S, _C}),
    # Fase 4.3, tablero, indicadores y PQR (ADR-037). Ningún rol externo, bodega ni repartidor (D-09).
    "operacion.ver": frozenset({_S, _C}),
    "indicadores.ver": frozenset({_S, _C}),
    "pqr.ver": frozenset({_S, _C}),
    "pqr.gestionar": frozenset({_S, _C}),
    # Fase 4.4, cruce diario (ADR-038). Ningún rol externo, bodega ni repartidor (D-09). Marcar un error
    # corregido, y sacar una causa de ERROR_PLATAFORMA, es solo del superadministrador.
    "cruce.ver": frozenset({_S, _C}),
    "cruce.anotar": frozenset({_S, _C}),
    "cruce.corregir_error": frozenset({_S}),
    # Fase 5.1, tarifas, precio y peso (ADR-040 §12, D-16). Solo el superadministrador cambia tarifas; bodega
    # solo corrige el peso y no ve precios.
    "tarifas.ver": frozenset({_S, _C}),
    "tarifas.editar": frozenset({_S}),
    "precios.resolver": frozenset({_S, _C}),
    "envios.corregir_peso": frozenset({_S, _C, _B}),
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
