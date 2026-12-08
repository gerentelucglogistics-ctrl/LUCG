# Matriz de permisos por rol

Fuente única en código: `apps/api/app/core/permisos.py` (D-04, fase 2.1). Este documento la refleja y la prueba
`apps/api/tests/test_permisos.py` falla si difieren. Cambiarla es un PR con prueba; nunca se edita en base.

- Los permisos de un usuario son la unión de los permisos de sus roles (D-03).
- Un permiso que solo tienen roles internos exige además que el usuario sea de LUCG; uno que solo tienen roles
  externos exige que sea de una cuenta (D-02).
- La consola usa estos permisos (`GET /api/v1/yo`) solo para ocultar menús: es comodidad, no seguridad. La API
  responde 403 por sí sola.
- `bodega` y `repartidor` tienen permisos definidos desde ahora aunque sus pantallas lleguen en 2.3 y 3.x.

| permiso | superadministrador | coordinador | bodega | repartidor | administrador | operador | consulta |
| --- | --- | --- | --- | --- | --- | --- | --- |
| sistema.diagnostico | ✓ |  |  |  |  |  |  |
| envios.ver | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| envios.corregir | ✓ | ✓ |  |  |  |  |  |
| importacion.ver | ✓ | ✓ |  |  |  |  |  |
| importacion.ejecutar | ✓ | ✓ |  |  |  |  |  |
| seguimiento.ver | ✓ | ✓ |  |  |  |  |  |
| calidad.ver | ✓ | ✓ |  |  |  |  |  |
| catalogos.ver | ✓ | ✓ |  |  |  |  |  |
| liquidacion.ver | ✓ | ✓ |  |  |  |  |  |
| liquidacion.editar | ✓ | ✓ |  |  |  |  |  |
| liquidacion.cerrar | ✓ | ✓ |  |  |  |  |  |
| prueba_campo.registrar | ✓ |  |  | ✓ |  |  |  |
| cuentas.ver | ✓ | ✓ |  |  |  |  |  |
| cuentas.editar | ✓ | ✓ |  |  |  |  |  |
| contratos.editar | ✓ | ✓ |  |  |  |  |  |
| usuarios.ver | ✓ | ✓ |  |  |  |  |  |
| usuarios.invitar | ✓ | ✓ |  |  |  |  |  |
| usuarios.invitar_superior | ✓ |  |  |  |  |  |  |
| usuarios.desactivar | ✓ | ✓ |  |  |  |  |  |
| cuenta_usuarios.gestionar |  |  |  |  | ✓ |  |  |
| aceptaciones.registrar | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
