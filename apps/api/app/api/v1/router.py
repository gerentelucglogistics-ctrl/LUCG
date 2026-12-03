from fastapi import APIRouter

from app.api.v1 import diagnostico, health, yo
from app.core.config import get_settings
from app.modules.prueba_campo import router as prueba_campo

api_v1 = APIRouter(prefix="/api/v1")
api_v1.include_router(diagnostico.router)
api_v1.include_router(health.router)
api_v1.include_router(yo.router)
# Lista permitida, nunca denegada: un ambiente nuevo o mal escrito (p. ej. "staging") no expone el módulo
# desechable de la prueba de campo (fase 0.3, T-00.3-15).
if get_settings().app_env in {"local", "test", "dev"}:
    api_v1.include_router(prueba_campo.router)
# Fase 1.1+: api_v1.include_router(envios.router), importaciones, recepciones, hojas_ruta,
# sync, evidencias, ...
