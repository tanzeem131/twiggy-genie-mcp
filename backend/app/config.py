"""Centralized application settings loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", str(_ROOT_ENV)),
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5433/twiggy_genie"
    dataset_dir: str = str(
        Path(__file__).resolve().parents[2] / "1797832421911-twiggy_genie_v1" / "twiggy_genie_v1"
    )

    # Auth / JWT
    jwt_secret_key: str = "dev-secret-change-in-production"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440
    refresh_token_expire_days: int = 7

    # LLM
    llm_provider: str = "gemini"  # gemini | groq | openrouter | openai
    llm_model: str = "gemini-3.5-flash-lite"
    router_llm_model: str = ""  # optional lighter model for scope gate; defaults to llm_model
    llm_api_key: str = ""
    llm_base_url: str = ""
    input_token_cost_per_1m: float = 0.15
    output_token_cost_per_1m: float = 0.60

    # DeepEval judge (optional overrides; falls back to LLM_* settings above)
    deepeval_judge_provider: str = ""
    deepeval_judge_model: str = ""
    deepeval_judge_api_key: str = ""
    deepeval_judge_base_url: str = ""
    deepeval_use_native_gemini: bool = False
    deepeval_input_cost_per_1m: float = 0.0
    deepeval_output_cost_per_1m: float = 0.0

    # MCP & order guardrails
    mcp_base_url: str = "http://127.0.0.1:8000/mcp"
    confirmation_ttl_seconds: int = 300
    high_value_threshold_inr: int = 2000

    # Simulator
    order_sim_step_seconds: int = 10
    enforce_open_hours: bool = False

    # CORS
    cors_origins: List[str] = ["http://localhost:5173", "http://localhost:3000"]

    @field_validator("database_url")
    @classmethod
    def _normalize_postgres_url(cls, v: str) -> str:
        url = (v or "").strip()
        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://"):
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql+psycopg2://"):
            url = url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)

        if url.startswith("postgresql+asyncpg://"):
            parts = urlsplit(url)
            if parts.query:
                params: list[tuple[str, str]] = []
                for k, val in parse_qsl(parts.query, keep_blank_values=True):
                    kl = k.lower()
                    if kl == "channel_binding":
                        # asyncpg does not accept libpq's channel_binding parameter
                        continue
                    if kl == "sslmode":
                        params.append(("ssl", val))
                    else:
                        params.append((k, val))
                url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))
        return url


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
