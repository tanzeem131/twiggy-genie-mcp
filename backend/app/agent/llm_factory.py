"""Unified provider-agnostic LLM factory using the OpenAI-compatible API (`ChatOpenAI` / `openai` SDK).

Works with OpenAI, OpenRouter, Groq, Gemini, DeepSeek, Mistral, Together, Fireworks, Ollama,
or any custom OpenAI-compatible endpoint by changing only `.env` variables:
  LLM_PROVIDER, LLM_MODEL, LLM_API_KEY, and optional LLM_BASE_URL.
"""

from __future__ import annotations

from typing import Optional

from langchain_openai import ChatOpenAI

from app.config import settings

DEFAULT_BASE_URLS: dict[str, Optional[str]] = {
    "openai": None,
    "openrouter": "https://openrouter.ai/api/v1",
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "deepseek": "https://api.deepseek.com/v1",
    "mistral": "https://api.mistral.ai/v1",
    "together": "https://api.together.xyz/v1",
    "fireworks": "https://api.fireworks.ai/inference/v1",
    "ollama": "http://localhost:11434/v1",
}


def resolve_base_url(provider: str, explicit_base_url: str = "") -> Optional[str]:
    """Return explicit LLM_BASE_URL if set, otherwise look up the provider default."""
    cleaned = (explicit_base_url or "").strip()
    if cleaned:
        return cleaned
    return DEFAULT_BASE_URLS.get((provider or "").strip().lower())


def build_chat_llm(
    *,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    api_key: Optional[str] = None,
    base_url: Optional[str] = None,
    temperature: float = 0.1,
    max_tokens: Optional[int] = None,
    streaming: bool = False,
) -> ChatOpenAI:
    """Create a ChatOpenAI client configured for any OpenAI-compatible LLM provider."""
    resolved_provider = (provider if provider is not None else settings.llm_provider).strip().lower()
    resolved_model = (model if model is not None else settings.llm_model).strip()
    resolved_key = (api_key if api_key is not None else settings.llm_api_key).strip()
    resolved_base_url = resolve_base_url(
        resolved_provider,
        base_url if base_url is not None else settings.llm_base_url,
    )

    kwargs: dict = {
        "model": resolved_model,
        "api_key": resolved_key,
        "base_url": resolved_base_url,
        "temperature": temperature,
        "streaming": streaming,
    }
    if streaming:
        kwargs["stream_usage"] = True
    if max_tokens is not None:
        kwargs["max_tokens"] = max_tokens
    return ChatOpenAI(**kwargs)
