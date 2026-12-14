from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(BACKEND_DIR.parent / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Federation University – Academic Integrity AI Assistant"
    environment: str = Field(default="development", description="development | test | production")
    # Shows demo accounts on the sign-in page and allows seeding synthetic data. Disable in production.
    demo_mode: bool = True

    database_url: str = "postgresql+psycopg://postgres@localhost:5432/feduni_integrity"
    test_database_url: str | None = None

    storage_dir: Path = BACKEND_DIR / "storage"
    max_upload_mb: int = 20

    session_cookie_name: str = "fu_session"
    csrf_cookie_name: str = "fu_csrf"
    session_ttl_minutes: int = 480
    cookie_secure: bool = False
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15
    bcrypt_rounds: int = 12

    cors_origins: list[str] = ["http://localhost:3000"]

    # AI providers
    llm_provider: str = Field(default="demo", description="demo | anthropic")
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_base_url: str = "https://api.anthropic.com"
    llm_timeout_seconds: float = 90.0
    # Student identifiers are always pseudonymised before leaving the system. This flag must also be
    # explicitly enabled (after privacy approval) before any evidence excerpts are sent externally.
    allow_external_ai_processing: bool = False

    embedding_provider: str = Field(default="hashing", description="hashing | openai")
    embedding_dim: int = 384
    openai_api_key: str | None = None
    openai_embedding_model: str = "text-embedding-3-small"

    reference_verification: bool = True
    crossref_mailto: str | None = None
    http_timeout_seconds: float = 8.0

    seed_fetch_official_policies: bool = True

    @property
    def is_test(self) -> bool:
        return self.environment == "test"


@lru_cache
def get_settings() -> Settings:
    return Settings()
