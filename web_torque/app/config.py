"""
Application configuration via pydantic-settings.
All values read from environment variables / .env file.
"""
from pathlib import Path

from pydantic import field_validator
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
    JWT_SECRET_KEY: str  # required — no default; validated below
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7

    @field_validator("JWT_SECRET_KEY")
    @classmethod
    def _reject_insecure_jwt_secret(cls, v: str) -> str:
        if v in ("", "change-me-in-production"):
            raise ValueError("JWT_SECRET_KEY must be set to a real secret, not the placeholder")
        if len(v) < 32:
            raise ValueError("JWT_SECRET_KEY must be at least 32 characters")
        return v

    # ── Redis ──────────────────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"

    # ── Observability ─────────────────────────────────────────────────────
    SENTRY_DSN: str = ""  # empty = Sentry disabled (local dev / tests / CI)

    # ── CORS ───────────────────────────────────────────────────────────────
    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173"  # comma-separated origin list

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ALLOWED_ORIGINS.split(",") if o.strip()]

    # ── Razorpay (MOD-004) ────────────────────────────────────────────────
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    # ── Surepass (MOD-006 — KYC + RC + DL) ─────────────────────────────
    SUREPASS_API_KEY: str = ""
    SUREPASS_BASE_URL: str = "https://kyc-api.surepass.io/api/v1"
    SUREPASS_WEBHOOK_SECRET: str = ""

    # ── AI Search / RAG (MOD-022) ─────────────────────────────────────
    ANTHROPIC_API_KEY: str = ""  # For Claude LLM calls (intent + ranking + summaries)
    OPENAI_API_KEY: str = ""  # For embeddings (text-embedding-3-small)
    WEB_SEARCH_API_KEY: str = ""  # Serper.dev for web search
    WEB_SEARCH_API_URL: str = "https://google.serper.dev/search"
    RAG_LLM_MODEL: str = "claude-sonnet-4-20250514"
    RAG_EMBEDDING_MODEL: str = "text-embedding-3-small"
    RAG_EMBEDDING_DIMENSIONS: int = 1536
    RAG_SIMILARITY_THRESHOLD: float = 0.78  # Min cosine similarity for AI summary
    RAG_TOP_K_CHUNKS: int = 10  # Chunks retrieved per search
    RAG_SEARCH_CACHE_TTL: int = 86400  # 24 hours

    # ── Scraping Pipeline (MOD-023A) ─────────────────────────────────
    SCRAPING_USER_AGENT: str = ""  # Empty = dev mode (mock data)
    SCRAPING_REQUEST_TIMEOUT: int = 30  # seconds
    SCRAPING_MAX_CONCURRENT: int = 5  # max parallel scrape requests
    SCRAPING_RETRY_ATTEMPTS: int = 3  # retries per failed scrape

    # ── Vehicle Maintenance Agent (MOD-023B) ─────────────────────────
    CHATBOT_LLM_MODEL: str = "claude-sonnet-4-20250514"
    CHATBOT_MAX_HISTORY_MESSAGES: int = 20  # last N messages in active context
    CHATBOT_SESSION_TTL: int = 3600  # 1 hour session inactivity timeout (seconds)

    # ── AI Platform — model routing (MOD-030, ARCH-025, SPECS §19.8) ──
    # tier→model map. Empty = unconfigured. During development all three
    # may point at one free model; swapped to paid models before launch.
    AI_MODEL_TIER_CHEAP: str = ""     # buddy agent, intent routing, data extraction
    AI_MODEL_TIER_MID: str = ""       # standard chatbot answers
    AI_MODEL_TIER_FRONTIER: str = ""  # complex maintenance explanation, review synthesis

    # ── AI Platform — cost guardrails (MOD-030, SPECS §19.8) ──────────
    AI_MONTHLY_SPEND_CAP_USD: float = 100.0  # monthly hard cap; 0 = degrade everything
    AI_PROMPT_CACHE_ENABLED: bool = True     # cache system-prompt blocks on LLM calls
    AI_SEMANTIC_CACHE_TTL: int = 86400       # answer-cache entry lifetime (seconds)

    # ── WhatsApp Cloud API (MOD-027, SPECS §19.5) ─────────────────────
    # HITL: real values come from Meta business verification. Empty
    # ACCESS_TOKEN → dev mode (the integration returns mock sends).
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_APP_SECRET: str = ""          # inbound webhook signature key
    WHATSAPP_VERIFY_TOKEN: str = ""        # GET verification handshake token
    WHATSAPP_GRAPH_URL: str = "https://graph.facebook.com/v21.0"
    WHATSAPP_TEMPLATE_NAME: str = "maintenance_update"  # approved fallback template
    WHATSAPP_BUDDY_TEMPLATE: str = "buddy_checkin"      # monthly buddy opener

    model_config = {"env_file": str(_ENV_FILE), "env_file_encoding": "utf-8"}


settings = Settings()
