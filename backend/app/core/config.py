"""Core configuration and environment validation for Ambient Home Automation Maestro."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("ambient.config")

INSECURE_JWT_PLACEHOLDERS = {
    "",
    "change-me",
    "secret",
    "replace-with-secure-random-64-char-hex-secret",
}


class Settings(BaseSettings):
    """Application settings loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    ENVIRONMENT: Literal["development", "staging", "production"] = "development"
    APP_NAME: str = "Ambient Home Automation Maestro"
    API_V1_PREFIX: str = "/api/v1"
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # Database
    DATABASE_URL: str = Field(
        default_factory=lambda: (
            "sqlite:////tmp/ambient.db"
            if (os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
            else "postgresql+psycopg://ambient:ambient_local_dev_password@localhost:5433/ambient_maestro"
        )
    )

    # Redis
    REDIS_URL: str = "redis://localhost:6380/0"

    # Security
    JWT_SECRET_KEY: str = "dev-only-ambient-maestro-secret-key-change-in-prod"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # AI Layer (Gemini 2.5 Pro / Flash)
    GEMINI_API_KEY: str = ""
    GEMINI_PRO_MODEL: str = "gemini-2.5-pro"
    GEMINI_FLASH_MODEL: str = "gemini-2.5-flash"

    # Optional Vector Memory (ChromaDB)
    ENABLE_CHROMADB: bool = False
    CHROMA_PERSIST_DIR: str = "./chroma_data"

    # Weather Agent
    OPENWEATHER_API_KEY: str = ""
    DEFAULT_LATITUDE: float = 19.0760
    DEFAULT_LONGITUDE: float = 72.8777

    # IoT / MQTT (Mosquitto)
    MQTT_ENABLED: bool = True
    MQTT_BROKER_HOST: str = "localhost"
    MQTT_BROKER_PORT: int = 1883
    MQTT_USERNAME: str = ""
    MQTT_PASSWORD: str = ""
    MQTT_TOPIC_PREFIX: str = "ambient"

    # IoT Simulator
    SIMULATOR_ENABLED_ON_STARTUP: bool = True
    SIMULATOR_TICK_SECONDS: float = 4.0

    # Ziva Voice Subsystem (Stage 1 & Stage 3 Multilingual Conversation)
    VOICE_ENABLED: bool = True
    VOICE_WAKE_PHRASE: str = "Hey Ziva"
    VOICE_MODE: Literal["hybrid", "local", "cloud"] = "hybrid"
    VOICE_ASR_PROVIDER: Literal[
        "fallback", "indic_conformer_http", "whisper_http", "huggingface_router"
    ] = "fallback"
    VOICE_ASR_MODEL: str = "openai/whisper-large-v3-turbo"
    VOICE_ASR_ENDPOINT: str = ""
    VOICE_ASR_TIMEOUT_SECONDS: float = 12.0
    VOICE_LLM_PROVIDER: Literal["auto", "gemini", "huggingface_http", "endpoint", "fallback"] = "auto"
    VOICE_LLM_ENDPOINT: str = ""
    VOICE_LLM_MODEL: str = "Qwen/Qwen2.5-7B-Instruct"
    VOICE_TTS_PROVIDER: Literal["auto", "http", "espeak", "none"] = "auto"
    VOICE_TTS_ENDPOINT: str = ""
    HF_TOKEN: str = ""
    VOICE_VAD_PROVIDER: Literal["energy", "silero"] = "energy"
    VOICE_VAD_ENERGY_THRESHOLD: float = 0.015
    VOICE_STORE_AUDIO_DEFAULT: bool = False
    VOICE_MAX_AUDIO_BYTES: int = 10_485_760
    VOICE_MAX_AUDIO_SECONDS: float = 60.0

    @field_validator("HF_TOKEN")
    @classmethod
    def clean_hf_token(cls, value: str) -> str:
        return value.strip().strip("'\"")

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("DATABASE_URL must be configured.")
        url = value.strip()
        # Normalize cloud PostgreSQL URLs for synchronous SQLAlchemy + psycopg
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        elif url.startswith("postgresql+asyncpg://"):
            url = "postgresql+psycopg://" + url[len("postgresql+asyncpg://") :]
        return url

    @property
    def is_vercel(self) -> bool:
        return bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]
        vercel_url = os.getenv("VERCEL_URL", "").strip()
        if vercel_url:
            origin = vercel_url if vercel_url.startswith("http") else f"https://{vercel_url}"
            if origin not in origins:
                origins.append(origin)
        return origins

    def model_post_init(self, __context: object) -> None:
        if self.is_vercel:
            if "DATABASE_URL" not in os.environ and "localhost" in self.DATABASE_URL:
                self.DATABASE_URL = "sqlite:////tmp/ambient.db"
            if "MQTT_ENABLED" not in os.environ:
                self.MQTT_ENABLED = False
            if "SIMULATOR_ENABLED_ON_STARTUP" not in os.environ:
                self.SIMULATOR_ENABLED_ON_STARTUP = False

    @property
    def gemini_configured(self) -> bool:
        return bool(self.GEMINI_API_KEY and self.GEMINI_API_KEY.strip())

    def validate_startup(self) -> None:
        """Validate critical security and integration settings during startup."""
        if self.ENVIRONMENT in {"staging", "production"}:
            if (
                self.JWT_SECRET_KEY in INSECURE_JWT_PLACEHOLDERS
                or len(self.JWT_SECRET_KEY) < 32
                or "dev-only" in self.JWT_SECRET_KEY
            ):
                raise RuntimeError(
                    f"JWT_SECRET_KEY must be a strong secret (>= 32 chars) in {self.ENVIRONMENT}."
                )
        elif self.JWT_SECRET_KEY in INSECURE_JWT_PLACEHOLDERS:
            logger.warning(
                "Using placeholder JWT_SECRET_KEY in %s mode. Set a strong key before production.",
                self.ENVIRONMENT,
            )

        if not self.gemini_configured:
            logger.info(
                "GEMINI_API_KEY is not set; AI Layer will operate with deterministic fallback mode."
            )
        if not self.MQTT_ENABLED:
            logger.info("MQTT_ENABLED=false; physical MQTT bridge is disabled.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()
