"""DeepEval LLM-judge adapter reusing existing Twiggy Genie provider settings.

Supports Gemini, Groq, OpenRouter, and OpenAI without requiring OPENAI_API_KEY,
and tracks exact judge token usage so agent cost and eval judge cost stay separate.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Optional, Type

from pydantic import BaseModel

# Disable Confident AI telemetry & update banners for local/hackathon eval runs
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
os.environ.setdefault("DEEPEVAL_UPDATE_WARNING_OPT_OUT", "YES")

from deepeval.models import DeepEvalBaseLLM  # noqa: E402

from app.agent.llm_factory import build_chat_llm  # noqa: E402
from app.config import settings  # noqa: E402

_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.DOTALL)


@dataclass
class JudgeUsageTracker:
    input_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, usage_meta: dict[str, Any] | None) -> None:
        self.calls += 1
        if not usage_meta:
            return
        self.input_tokens += int(usage_meta.get("input_tokens") or 0)
        self.output_tokens += int(usage_meta.get("output_tokens") or 0)

    def cost_usd(self) -> float:
        in_rate = settings.deepeval_input_cost_per_1m or settings.input_token_cost_per_1m
        out_rate = settings.deepeval_output_cost_per_1m or settings.output_token_cost_per_1m
        in_cost = (self.input_tokens / 1_000_000) * in_rate
        out_cost = (self.output_tokens / 1_000_000) * out_rate
        return round(in_cost + out_cost, 6)

    def snapshot(self) -> tuple[int, int, int]:
        return (self.input_tokens, self.output_tokens, self.calls)

    def delta_cost_usd(self, before: tuple[int, int, int]) -> float:
        in_rate = settings.deepeval_input_cost_per_1m or settings.input_token_cost_per_1m
        out_rate = settings.deepeval_output_cost_per_1m or settings.output_token_cost_per_1m
        di = max(0, self.input_tokens - before[0])
        do = max(0, self.output_tokens - before[1])
        return round((di / 1_000_000) * in_rate + (do / 1_000_000) * out_rate, 6)


def _extract_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("text"):
                parts.append(str(block["text"]))
        return "\n".join(parts)
    return str(content)


def _parse_json_for_schema(raw_text: str, schema: Type[BaseModel]) -> BaseModel:
    cleaned = _FENCE_RE.sub("", (raw_text or "").strip()).strip()
    try:
        return schema.model_validate_json(cleaned)
    except Exception:
        # Attempt to salvage the outermost JSON object if the model added prose
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            return schema.model_validate(json.loads(cleaned[start : end + 1]))
        raise


def _build_langchain_chat_model(provider: str, model_name: str, api_key: str, base_url: str):
    return build_chat_llm(
        provider=provider,
        model=model_name,
        api_key=api_key,
        base_url=base_url,
        temperature=0.0,
        streaming=False,
    )


class TwiggyJudgeLLM(DeepEvalBaseLLM):
    """DeepEvalBaseLLM wrapper around LangChain chat models with token tracking."""

    def __init__(
        self,
        *,
        provider: str,
        model_name: str,
        api_key: str,
        base_url: str = "",
        usage_tracker: Optional[JudgeUsageTracker] = None,
    ) -> None:
        self.provider = provider
        self.model_name = model_name
        self.api_key = api_key
        self.base_url = base_url
        self.usage_tracker = usage_tracker or JudgeUsageTracker()
        self._model = _build_langchain_chat_model(provider, model_name, api_key, base_url)
        super().__init__(model=model_name)

    def load_model(self):
        return self._model

    def _invoke_with_schema(self, prompt: str, schema: Type[BaseModel]) -> BaseModel:
        try:
            structured = self._model.with_structured_output(schema, include_raw=True)
            result = structured.invoke(prompt)
            raw_msg = result.get("raw") if isinstance(result, dict) else None
            if raw_msg is not None:
                self.usage_tracker.add(getattr(raw_msg, "usage_metadata", None))
            parsed = result.get("parsed") if isinstance(result, dict) else result
            if parsed is not None:
                return parsed
            if raw_msg is not None:
                return _parse_json_for_schema(_extract_text(raw_msg.content), schema)
        except Exception:
            pass

        # Fallback: plain invocation with explicit JSON schema instructions
        msg = self._model.invoke(
            f"{prompt}\n\nRespond ONLY with valid JSON matching this schema:\n"
            f"{json.dumps(schema.model_json_schema())}"
        )
        self.usage_tracker.add(getattr(msg, "usage_metadata", None))
        return _parse_json_for_schema(_extract_text(msg.content), schema)

    async def _ainvoke_with_schema(self, prompt: str, schema: Type[BaseModel]) -> BaseModel:
        try:
            structured = self._model.with_structured_output(schema, include_raw=True)
            result = await structured.ainvoke(prompt)
            raw_msg = result.get("raw") if isinstance(result, dict) else None
            if raw_msg is not None:
                self.usage_tracker.add(getattr(raw_msg, "usage_metadata", None))
            parsed = result.get("parsed") if isinstance(result, dict) else result
            if parsed is not None:
                return parsed
            if raw_msg is not None:
                return _parse_json_for_schema(_extract_text(raw_msg.content), schema)
        except Exception:
            pass

        msg = await self._model.ainvoke(
            f"{prompt}\n\nRespond ONLY with valid JSON matching this schema:\n"
            f"{json.dumps(schema.model_json_schema())}"
        )
        self.usage_tracker.add(getattr(msg, "usage_metadata", None))
        return _parse_json_for_schema(_extract_text(msg.content), schema)

    def generate(self, prompt: str, schema: Optional[Type[BaseModel]] = None) -> Any:
        if schema is not None:
            return self._invoke_with_schema(prompt, schema)
        msg = self._model.invoke(prompt)
        self.usage_tracker.add(getattr(msg, "usage_metadata", None))
        return _extract_text(msg.content)

    async def a_generate(self, prompt: str, schema: Optional[Type[BaseModel]] = None) -> Any:
        if schema is not None:
            return await self._ainvoke_with_schema(prompt, schema)
        msg = await self._model.ainvoke(prompt)
        self.usage_tracker.add(getattr(msg, "usage_metadata", None))
        return _extract_text(msg.content)

    def get_model_name(self) -> str:
        return f"{self.provider}:{self.model_name}"


def build_judge_llm(
    usage_tracker: Optional[JudgeUsageTracker] = None,
) -> tuple[DeepEvalBaseLLM, str]:
    """Instantiate the DeepEval judge model from env settings.

    Returns (judge_model, display_model_name).
    """
    provider = (settings.deepeval_judge_provider or settings.llm_provider).strip().lower()
    model_name = (settings.deepeval_judge_model or settings.llm_model).strip()
    api_key = (settings.deepeval_judge_api_key or settings.llm_api_key).strip()
    base_url = (settings.deepeval_judge_base_url or settings.llm_base_url).strip()

    if not api_key:
        raise RuntimeError(
            "No LLM API key configured for DeepEval judge. "
            "Set LLM_API_KEY or DEEPEVAL_JUDGE_API_KEY, or run with --skip-llm-judge."
        )

    if provider == "gemini" and settings.deepeval_use_native_gemini:
        from deepeval.models import GeminiModel

        native_model = GeminiModel(model=model_name, api_key=api_key, temperature=0.0)
        return native_model, f"gemini-native:{model_name}"

    wrapper = TwiggyJudgeLLM(
        provider=provider,
        model_name=model_name,
        api_key=api_key,
        base_url=base_url,
        usage_tracker=usage_tracker,
    )
    return wrapper, wrapper.get_model_name()
