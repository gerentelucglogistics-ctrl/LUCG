from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1
from app.core import version
from app.core.config import get_settings
from app.core.errors import registrar_manejadores
from app.core.observabilidad import iniciar_sentry
from app.jobs.worker import app as worker_app

settings = get_settings()
iniciar_sentry()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # Abre el pool de procrastinate para poder encolar trabajos desde la API.
    async with worker_app.open_async():
        yield


app = FastAPI(
    title="LUCG Plataforma API",
    version=version.sha_corto(),
    docs_url="/docs",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list,
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
registrar_manejadores(app)
app.include_router(api_v1)
