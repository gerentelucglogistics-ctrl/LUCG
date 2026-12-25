from functools import lru_cache
from typing import Literal

from pydantic import AnyUrl, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración leída de variables de entorno o .env. Falla al arrancar si falta algo obligatorio."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = Field(default="local", alias="APP_ENV")
    app_version: str = Field(default="dev", alias="APP_VERSION")
    database_url: str = Field(alias="DATABASE_URL")
    supabase_url: AnyUrl = Field(alias="SUPABASE_URL")
    supabase_jwks_url: AnyUrl = Field(alias="SUPABASE_JWKS_URL")
    supabase_jwt_audience: str = Field(default="authenticated", alias="SUPABASE_JWT_AUDIENCE")
    supabase_service_key: str = Field(default="", alias="SUPABASE_SERVICE_KEY")
    url_clave: str = Field(default="", alias="URL_CLAVE")
    storage_bucket_evidencias: str = Field(default="evidencias", alias="STORAGE_BUCKET_EVIDENCIAS")
    storage_bucket_importaciones: str = Field(default="importaciones", alias="STORAGE_BUCKET_IMPORTACIONES")
    storage_bucket_actas: str = Field(default="actas", alias="STORAGE_BUCKET_ACTAS")
    storage_bucket_reportes: str = Field(default="reportes", alias="STORAGE_BUCKET_REPORTES")
    # Teléfono de LUCG para consultar novedades (D-03 de 4.2). Sin valor no se muestra ninguno.
    telefono_coordinacion: str = Field(default="", alias="TELEFONO_COORDINACION")
    # Correo transaccional (D-13, ADR-025): por omisión desactivado; CI nunca tiene RESEND_API_KEY.
    correo_proveedor: Literal["resend", "memoria", "desactivado"] = Field(
        default="desactivado", alias="CORREO_PROVEEDOR"
    )
    resend_api_key: SecretStr = Field(default=SecretStr(""), alias="RESEND_API_KEY")
    correo_remitente: str = Field(default="", alias="CORREO_REMITENTE")
    correo_responder_a: str = Field(default="", alias="CORREO_RESPONDER_A")
    sentry_dsn: str = Field(default="", alias="SENTRY_DSN")
    cors_origins: str = Field(default="", alias="CORS_ORIGINS")
    cors_origin_regex: str | None = Field(default=None, alias="CORS_ORIGIN_REGEX")

    @property
    def telefono_de_coordinacion(self) -> str | None:
        return self.telefono_coordinacion.strip() or None

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
