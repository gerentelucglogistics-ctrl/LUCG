"""Ganchos de Schemathesis para el paso de contrato (lo carga schemathesis.toml)."""

import uuid

import schemathesis


@schemathesis.hook
def before_call(ctx, case, kwargs):
    # Una clave nueva por petición: sin ella la escritura se queda en el 400, y una fija devolvería la respuesta guardada.
    if "Idempotency-Key" in {p.name for p in case.operation.headers}:
        case.headers["Idempotency-Key"] = f"contrato-{uuid.uuid4()}"
