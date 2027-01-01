"""Application settings and configuration management via pydantic-settings."""

from functools import lru_cache
from typing import Any, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for Email Agent backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Environment & Server
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    APP_SECRET_KEY: SecretStr = Field(
        default=SecretStr("insecure-dev-app-secret-key-at-least-32-chars-long"),
        description="Key used for cryptographic signing of session cookies and CSRF tokens",
    )

    # Token Vault Encryption (AES-256-GCM requires 32-byte key)
    TOKEN_ENCRYPTION_KEY: SecretStr = Field(
        default=SecretStr("01234567890123456789012345678901"),  # 32 chars for local dev
        description="Primary 32-byte key for AES-256-GCM token vault",
    )
    TOKEN_KEY_VERSION: int = 1
    # Secondary keys for rotation support: JSON mapping version -> secret
    TOKEN_SECONDARY_KEYS: dict[int, SecretStr] = Field(default_factory=dict)
    TOKEN_INDEX_KEY: SecretStr | None = Field(
        default=None,
        description="Optional dedicated 32-byte key for HMAC blind indexes across rotations",
    )

    # Supabase (Server-side Secret Key ONLY - never exposed to clients)
    SUPABASE_URL: str = Field(
        default="http://localhost:54321",
        description="Supabase project URL",
    )
    SUPABASE_SECRET_KEY: SecretStr = Field(
        default=SecretStr("dummy_supabase_secret_key_for_testing"),
        description="Supabase Service Role / Secret Key (bypasses RLS)",
    )

    # Redis & ARQ Queue
    REDIS_URL: str = Field(
        default="redis://localhost:6379/0",
        description="Redis connection URL for ARQ and caching",
    )

    # Groq LLM
    GROQ_API_KEY: SecretStr = Field(
        default=SecretStr("mock_groq_api_key"),
        description="Groq Cloud API Key",
    )
    GROQ_FAST_MODEL: str = Field(
        default="openai/gpt-oss-120b",
        description="Primary model for classification, summaries, action extraction, and Q&A",
    )
    GROQ_DRAFT_MODEL: str = Field(
        default="openai/gpt-oss-20b",
        description="Model for draft generation and revision loops",
    )
    GROQ_FALLBACK_MODEL: str = Field(
        default="qwen/qwen3.8-27b",
        description="Fallback model when primary models reach rate limits or quota",
    )
    GROQ_WHISPER_MODEL: str = Field(
        default="whisper-large-v3-turbo",
        description="Model for transcribing Telegram voice notes",
    )
    GROQ_MAX_RETRIES: int = 2
    GROQ_TIMEOUT_SECONDS: float = 30.0
    EMAIL_UNDO_SEND_DELAY_SECONDS: int = Field(
        default=10,
        description="Configurable delay in seconds before actually sending an approved email",
    )

    @field_validator("EMAIL_UNDO_SEND_DELAY_SECONDS", mode="before")
    @classmethod
    def _validate_undo_delay(cls, v: Any) -> int:
        try:
            val = int(v)
        except (TypeError, ValueError):
            return 10
        if val < 0:
            return 0
        if val > 300:
            return 300
        return val

    # Google OAuth 2.0 & Gmail
    GOOGLE_CLIENT_ID: str = Field(
        default="mock-google-client-id.apps.googleusercontent.com",
        description="Google OAuth 2.0 Client ID",
    )
    GOOGLE_CLIENT_SECRET: SecretStr = Field(
        default=SecretStr("mock-google-client-secret"),
        description="Google OAuth 2.0 Client Secret",
    )
    GOOGLE_REDIRECT_URI: str = Field(
        default="http://localhost:8000/api/v1/auth/google/callback",
        description="Google OAuth 2.0 redirect callback URL",
    )

    # Public Service Base URL (Render / Production)
    PUBLIC_BASE_URL: str = Field(
        default="http://localhost:8000",
        description="Public base URL for webhooks and OAuth redirects (e.g. Render service URL)",
    )

    # Telegram Bot
    TELEGRAM_MODE: Literal["polling", "webhook"] = Field(
        default="polling",
        description="Telegram bot operational mode: 'polling' for local dev, 'webhook' for Render",
    )
    TELEGRAM_BOT_TOKEN: SecretStr = Field(
        default=SecretStr("123456:mock_telegram_bot_token"),
        description="Telegram Bot API token from BotFather",
    )
    TELEGRAM_WEBHOOK_SECRET: SecretStr = Field(
        default=SecretStr("mock_telegram_webhook_secret_header_token"),
        description="Secret token passed in X-Telegram-Bot-Api-Secret-Token",
    )
    TELEGRAM_BOT_USERNAME: str = Field(
        default="EmailAgentBot",
        description="Username of Telegram bot for deep links",
    )

    # Client Web App & CORS
    FRONTEND_BASE_URL: str = "http://localhost:3000"
    CORS_ORIGINS: list[str] | str = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # Email Sync & Processing Configuration
    SYNC_LOOKBACK_DAYS: int = 3
    SYNC_LOCK_TTL_SECONDS: int = 300
    SYNC_MAX_RESULTS: int = 50
    SYNC_DAILY_CAP: int = 400
    DRAFT_EXPIRY_HOURS: int = 48
    EMBEDDING_DIMENSION: int = 384
    EMAIL_BODY_MAX_CHARS: int = 15000

    # Rate Limiting & LLM Cost Caps
    LLM_DAILY_CALL_CAP: int = 150
    RATE_LIMIT_AUTH_PER_MIN: int = 20
    RATE_LIMIT_SYNC_PER_HOUR: int = 15
    RATE_LIMIT_QA_PER_HOUR: int = 40
    RATE_LIMIT_DRAFT_PER_HOUR: int = 60

    # Telegram Webhook IP Allowlist (secondary control; secret token is primary)
    TELEGRAM_IP_ALLOWLIST_ENABLED: bool = False
    TELEGRAM_IP_ALLOWLIST_LOG_ONLY: bool = True
    TRUSTED_PROXY_IPS: list[str] | str = [
        "127.0.0.1/32",
        "::1/128",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
    ]

    # Prometheus Metrics (/metrics)
    METRICS_ENABLED: bool = False
    METRICS_TOKEN: SecretStr | None = None

    # Dedicated Cron Trigger Secret (never reuse TELEGRAM_WEBHOOK_SECRET)
    CRON_SECRET: SecretStr | None = None

    # Feature Flags
    FEATURE_VOICE_BRIEFING: bool = True
    FEATURE_SMART_ACTIONS: bool = True
    FEATURE_INBOX_QA: bool = True

    # Free-tier In-Process Scheduler (enable only when no ARQ worker is deployed)
    ENABLE_IN_PROCESS_SCHEDULER: bool = Field(
        default=False,
        description="Run periodic inbox sync inside the web service process",
    )
    IN_PROCESS_SYNC_INTERVAL_SECONDS: int = Field(
        default=300,
        description="Interval in seconds between periodic background sync cycles",
    )

    # Sentry Error Tracking (Optional)
    SENTRY_DSN: SecretStr | None = None

    @field_validator("CORS_ORIGINS", "TRUSTED_PROXY_IPS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: str | list[str]) -> list[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        if isinstance(v, list):
            return v
        return []

    def is_feature_enabled(self, flag_name: str) -> bool:
        """Check an env-backed feature flag by name (e.g. 'voice_briefing')."""
        attr = f"FEATURE_{flag_name.upper()}"
        return bool(getattr(self, attr, False))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"


_ALLOWED_ENVIRONMENTS = frozenset({"development", "test", "staging", "production"})
_PLACEHOLDER_MARKERS = ("insecure", "dummy", "mock", "changeme", "placeholder", "your_")
_LOCAL_HOSTS = ("http://localhost", "https://localhost", "http://127.0.0.1", "http://testserver")


def _is_weak_secret(val: str, min_len: int = 32) -> bool:
    if not val or len(val) < min_len:
        return True
    lowered = val.lower()
    return any(marker in lowered for marker in _PLACEHOLDER_MARKERS)


def validate_startup_config(settings: Settings) -> None:
    """Fail fast on unknown ENVIRONMENT, dev-bypass URLs, or weak secrets in staging/prod."""
    if settings.ENVIRONMENT not in _ALLOWED_ENVIRONMENTS:
        raise RuntimeError(
            f"Invalid ENVIRONMENT={settings.ENVIRONMENT!r}. "
            f"Allowed values: {sorted(_ALLOWED_ENVIRONMENTS)}"
        )

    if settings.ENVIRONMENT in ("development", "test"):
        base_url = settings.PUBLIC_BASE_URL.strip().lower()
        if base_url and not any(base_url.startswith(prefix) for prefix in _LOCAL_HOSTS):
            raise RuntimeError(
                f"Refusing to boot with ENVIRONMENT={settings.ENVIRONMENT!r} "
                f"and non-local PUBLIC_BASE_URL={settings.PUBLIC_BASE_URL!r}"
            )
        return

    errors: list[str] = []

    # 1. APP_SECRET_KEY
    app_sec = settings.APP_SECRET_KEY.get_secret_value() if settings.APP_SECRET_KEY else ""
    if _is_weak_secret(app_sec):
        errors.append("APP_SECRET_KEY: Must be a secure random string of at least 32 characters.")

    # 2. TOKEN_ENCRYPTION_KEY
    tok_sec = (
        settings.TOKEN_ENCRYPTION_KEY.get_secret_value() if settings.TOKEN_ENCRYPTION_KEY else ""
    )
    if (
        not tok_sec
        or len(tok_sec.encode("utf-8")) != 32
        or tok_sec == "01234567890123456789012345678901"
        or _is_weak_secret(tok_sec, min_len=32)
    ):
        errors.append(
            "TOKEN_ENCRYPTION_KEY: Must be a unique 32-byte key (not a placeholder/default)."
        )

    # 2b. TOKEN_INDEX_KEY (optional, but if set must be >=32 bytes and non-weak)
    if settings.TOKEN_INDEX_KEY is not None:
        idx_sec = settings.TOKEN_INDEX_KEY.get_secret_value()
        if idx_sec and _is_weak_secret(idx_sec, min_len=32):
            errors.append(
                "TOKEN_INDEX_KEY: Must be at least 32 characters and not a placeholder/default."
            )

    # 3. SUPABASE_URL & SUPABASE_SECRET_KEY
    if (
        not settings.SUPABASE_URL
        or not settings.SUPABASE_URL.startswith("https://")
        or "localhost" in settings.SUPABASE_URL
    ):
        errors.append(
            "SUPABASE_URL: Must be a valid HTTPS URL (e.g. https://<project-ref>.supabase.co)."
        )
    sup_key = (
        settings.SUPABASE_SECRET_KEY.get_secret_value() if settings.SUPABASE_SECRET_KEY else ""
    )
    if _is_weak_secret(sup_key):
        errors.append("SUPABASE_SECRET_KEY: Required (>= 32 chars) and cannot be a placeholder.")

    # 4. REDIS_URL
    if not settings.REDIS_URL or not (
        settings.REDIS_URL.startswith("redis://") or settings.REDIS_URL.startswith("rediss://")
    ):
        errors.append("REDIS_URL: Must be a valid Redis connection string (redis:// or rediss://).")

    # 5. GROQ_API_KEY
    groq_k = settings.GROQ_API_KEY.get_secret_value() if settings.GROQ_API_KEY else ""
    if _is_weak_secret(groq_k):
        errors.append("GROQ_API_KEY: Required (>= 32 chars) and cannot be a placeholder.")

    # 6. GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI
    if not settings.GOOGLE_CLIENT_ID or "mock" in settings.GOOGLE_CLIENT_ID.lower():
        errors.append("GOOGLE_CLIENT_ID: Required and cannot be a mock placeholder.")
    gsec = settings.GOOGLE_CLIENT_SECRET.get_secret_value() if settings.GOOGLE_CLIENT_SECRET else ""
    if not gsec or "mock" in gsec.lower():
        errors.append("GOOGLE_CLIENT_SECRET: Required and cannot be a mock placeholder.")
    if not settings.GOOGLE_REDIRECT_URI or not settings.GOOGLE_REDIRECT_URI.startswith("https://"):
        errors.append(
            "GOOGLE_REDIRECT_URI: Must be a public HTTPS callback URL "
            "(e.g. https://<service>.onrender.com/api/v1/auth/google/callback)."
        )

    # 7. PUBLIC_BASE_URL
    if not settings.PUBLIC_BASE_URL or not settings.PUBLIC_BASE_URL.startswith("https://"):
        errors.append(
            "PUBLIC_BASE_URL: Must be a public HTTPS URL (e.g. https://<service>.onrender.com)."
        )

    # 8. TELEGRAM_BOT_TOKEN & TELEGRAM_WEBHOOK_SECRET
    tg_tok = settings.TELEGRAM_BOT_TOKEN.get_secret_value() if settings.TELEGRAM_BOT_TOKEN else ""
    if not tg_tok or "mock" in tg_tok.lower():
        errors.append("TELEGRAM_BOT_TOKEN: Required and cannot be a mock placeholder.")

    if settings.TELEGRAM_MODE == "webhook":
        wh_sec = (
            settings.TELEGRAM_WEBHOOK_SECRET.get_secret_value()
            if settings.TELEGRAM_WEBHOOK_SECRET
            else ""
        )
        if _is_weak_secret(wh_sec):
            errors.append(
                "TELEGRAM_WEBHOOK_SECRET: Required (>= 32 chars) when TELEGRAM_MODE=webhook."
            )

    # 9. CRON_SECRET (mandatory in staging & production)
    cron_sec = settings.CRON_SECRET.get_secret_value() if settings.CRON_SECRET else ""
    if _is_weak_secret(cron_sec):
        errors.append("CRON_SECRET: Required (>= 32 chars) in staging and production.")

    # 10. METRICS_TOKEN (mandatory when METRICS_ENABLED=True)
    if settings.METRICS_ENABLED:
        met_sec = settings.METRICS_TOKEN.get_secret_value() if settings.METRICS_TOKEN else ""
        if _is_weak_secret(met_sec):
            errors.append("METRICS_TOKEN: Required (>= 32 chars) when METRICS_ENABLED=true.")

    if errors:
        bullet_list = "\n  - " + "\n  - ".join(errors)
        raise RuntimeError(
            f"Startup failed! {len(errors)} required environment variable(s) "
            f"missing or invalid for {settings.ENVIRONMENT} mode:{bullet_list}\n\n"
            "Please configure these variables in Render Dashboard or environment before starting."
        )


@lru_cache
def get_settings() -> Settings:
    """Cached singleton settings instance."""
    return Settings()
