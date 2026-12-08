"""Reexportación de `app.core.auditoria` (la auditoría pasó a core en 2.1 para cuentas, contratos y usuarios)."""

from app.core.auditoria import auditar

__all__ = ["auditar"]
