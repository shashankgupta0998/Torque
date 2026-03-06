"""
Application configuration via pydantic-settings.
All values read from environment variables / .env file.
"""
from pathlib import Path

from pydantic_settings import BaseSettings

# Resolve .env path relative to the project root (parent of app/)
_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


class Settings(BaseSettings):
    # ── Database ──────────────────────────────────────────────────────────
    DATABASE_URL: str = "postgresql+asyncpg://torqe:torqe@localhost:5432/torqe"
    DATABASE_ECHO: bool = False

    # ── Encryption (AES-256 Fernet) ───────────────────────────────────────
    ENCRYPTION_KEY: str  # 32-byte URL-safe base64 key — generate via Fernet.generate_key()

    # ── JWT ────────────────────────────────────────────────────────────────
    JWT_SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    # ── Redis ──────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── Razorpay (MOD-004) ────────────────────────────────────────────────
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # ── Surepass (MOD-006 — KYC + RC + DL) ─────────────────────────────
    SUREPASS_API_KEY: str = ""
    SUREPASS_BASE_URL: str = "https://kyc-api.surepass.io/api/v1"
    SUREPASS_WEBHOOK_SECRET: str = ""

    model_config = {"env_file": str(_ENV_FILE), "env_file_encoding": "utf-8"}


settings = Settings()
