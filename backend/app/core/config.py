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
    "dev-only-ambient-maestro-secret-key-change-in-prod",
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
            if (
                (os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
                and os.getenv("ENVIRONMENT", "development").strip().lower() == "development"
            )
            else "postgresql+psycopg://ambient:ambient_local_dev_password@localhost:5433/ambient_maestro"
        )
    )

    # Redis
    REDIS_URL: str = "redis://localhost:6380/0"

    # Security
    JWT_SECRET_KEY: str = "dev-only-ambient-maestro-secret-key-change-in-prod"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440

    # Google OAuth 2.0 / OpenID Connect (backend-only credentials)
    GOOGLE_CLIENT_ID: str = ""
    GOOGLE_CLIENT_SECRET: str = ""
    GOOGLE_REDIRECT_URI: str = ""
    FRONTEND_URL: str = ""

    # CORS
    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"

    # AI Layer (Gemini + Stage 5 Multi-Provider Conversational Brain)
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    GEMINI_ENABLED: bool = True
    GEMINI_PRO_MODEL: str = "gemini-3.5-flash"
    GEMINI_FLASH_MODEL: str = "gemini-3.5-flash-lite"

    OPENROUTER_API_KEY: str = ""
    OPENROUTER_MODEL: str = "meta-llama/llama-3.3-70b-instruct:free"
    OPENROUTER_ENABLED: bool = False

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "qwen3:4b-instruct"
    OLLAMA_ENABLED: bool = False
    OLLAMA_TIMEOUT_SECONDS: float = Field(default=90.0, ge=5.0, le=300.0)
    OLLAMA_NUM_CTX: int = Field(default=8192, ge=1024, le=32768)
    OLLAMA_THINK_LEVEL: Literal["off", "low", "medium", "high"] = "low"

    AI_PRIMARY_PROVIDER: Literal["gemini", "openrouter", "ollama", "deterministic"] = "gemini"
    AI_FALLBACK_PROVIDER: Literal["gemini", "openrouter", "ollama", "deterministic"] = "openrouter"
    AI_LOCAL_PROVIDER: Literal["ollama", "deterministic"] = "ollama"
    AI_LOCAL_ONLY: bool = False
    AI_CLOUD_FALLBACK_ENABLED: bool = False
    AI_ALLOW_CLOUD_FALLBACK: bool = False
    AI_ALLOW_PAID_MODELS: bool = False
    AI_DAILY_REQUEST_LIMIT: int = Field(default=40, ge=1, le=10000)
    AI_REQUEST_TIMEOUT_SECONDS: float = Field(default=25.0, ge=2.0, le=120.0)
    AI_MAX_RETRIES: int = Field(default=1, ge=0, le=3)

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
        "fallback", "faster_whisper_local", "indic_conformer_http", "whisper_http", "huggingface_router"
    ] = "fallback"
    VOICE_ASR_MODEL: str = "openai/whisper-large-v3-turbo"
    VOICE_WHISPER_MODEL: str = "small"
    VOICE_ASR_ENDPOINT: str = ""
    VOICE_ASR_TIMEOUT_SECONDS: float = 12.0
    VOICE_LLM_PROVIDER: Literal["auto", "gemini", "huggingface_http", "endpoint", "fallback"] = "auto"
    VOICE_LLM_ENDPOINT: str = ""
    VOICE_LLM_MODEL: str = "Qwen/Qwen2.5-7B-Instruct"
    VOICE_TTS_PROVIDER: Literal["auto", "neural_local", "http", "espeak", "none"] = "auto"
    VOICE_TTS_ENDPOINT: str = ""
    VOICE_TTS_MODEL_CACHE_DIR: str = ""
    HF_TOKEN: str = ""
    VOICE_VAD_PROVIDER: Literal["energy", "silero"] = "energy"
    VOICE_VAD_ENERGY_THRESHOLD: float = 0.015
    VOICE_STORE_AUDIO_DEFAULT: bool = False
    VOICE_MAX_AUDIO_BYTES: int = 10_485_760
    VOICE_MAX_AUDIO_SECONDS: float = 60.0

    @field_validator(
        "HF_TOKEN",
        "GEMINI_API_KEY",
        "OPENROUTER_API_KEY",
        "GOOGLE_CLIENT_ID",
        "GOOGLE_CLIENT_SECRET",
    )
    @classmethod
    def clean_secret_token(cls, value: str) -> str:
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
        for env_name in ("VERCEL_URL", "VERCEL_BRANCH_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
            vercel_host = os.getenv(env_name, "").strip()
            if vercel_host:
                origin = vercel_host if vercel_host.startswith("http") else f"https://{vercel_host}"
                if origin not in origins:
                    origins.append(origin)
        return origins

    def model_post_init(self, __context: object) -> None:
        if self.is_vercel:
            if (
                self.ENVIRONMENT == "development"
                and "DATABASE_URL" not in os.environ
                and "localhost" in self.DATABASE_URL
            ):
                self.DATABASE_URL = "sqlite:////tmp/ambient.db"
            if "MQTT_ENABLED" not in os.environ:
                self.MQTT_ENABLED = False
            if "SIMULATOR_ENABLED_ON_STARTUP" not in os.environ:
                self.SIMULATOR_ENABLED_ON_STARTUP = False

    @property
    def gemini_configured(self) -> bool:
        return bool(self.GEMINI_ENABLED and self.GEMINI_API_KEY and self.GEMINI_API_KEY.strip())

    @property
    def effective_gemini_model(self) -> str:
        return self.GEMINI_MODEL.strip() or self.GEMINI_FLASH_MODEL

    @property
    def openrouter_configured(self) -> bool:
        return bool(self.OPENROUTER_ENABLED and self.OPENROUTER_API_KEY and self.OPENROUTER_API_KEY.strip())

    @property
    def ollama_configured(self) -> bool:
        return bool(self.OLLAMA_ENABLED and self.OLLAMA_BASE_URL and self.OLLAMA_BASE_URL.strip() and not self.is_vercel)

    @property
    def google_oauth_configured(self) -> bool:
        return bool(self.GOOGLE_CLIENT_ID and self.GOOGLE_CLIENT_SECRET)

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
            if self.DATABASE_URL.startswith("sqlite"):
                raise RuntimeError(
                    f"DATABASE_URL must point to PostgreSQL (not SQLite) in {self.ENVIRONMENT}."
                )
            if self.is_vercel and (
                "localhost" in self.DATABASE_URL or "127.0.0.1" in self.DATABASE_URL
            ):
                raise RuntimeError(
                    f"DATABASE_URL must point to a persistent cloud PostgreSQL host in Vercel {self.ENVIRONMENT}."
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
