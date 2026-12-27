"""Two-tier scope gate that stops off-topic queries before loading MCP tools.

Tier 1 (0 tokens, <1 ms): deterministic fast-path ALLOW for clear food/order/ID/follow-up messages.
Tier 2 (~50 tokens, no tools/cart): tiny classifier returning IN_SCOPE or OUT_OF_SCOPE.
Always fails open to IN_SCOPE on error so real food orders are never disrupted.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.config import settings

logger = logging.getLogger("twiggy.scope_gate")

REFUSAL_MESSAGE = (
    "I can only help with Twiggy food ordering — discovering restaurants, browsing menus, "
    "managing your cart, placing orders, tracking deliveries, and cancellations. "
    "Tell me what you'd like to eat, your budget, or a restaurant name!"
)

_ID_PATTERN = re.compile(r"\b(R\d{3}|D\d{4}|ORD-[A-Z0-9]+|conf_[A-Za-z0-9_-]+)\b", re.IGNORECASE)

# Fast-path keywords (English + common Hinglish + diet/allergen terms + multi-turn actions)
_ALLOW_PATTERNS = re.compile(
    r"\b("
    r"order|food|eat|hungry|craving|meal|lunch|dinner|breakfast|brunch|snack|dessert|sweet|drink|chai|coffee|"
    r"restaurant|restaurants|hotel|cafe|kitchen|menu|dish|dishes|item|items|cart|bag|basket|bill|total|price|"
    r"cheap|budget|under|below|less than|rupee|rupees|rs|inr|eta|delivery|deliver|arrives|minutes|mins|fast|"
    r"track|tracking|status|cancel|cancellation|refund|preview|checkout|confirm|yes|yeah|yep|sure|okay|ok|nope|no|"
    r"go ahead|place it|book it|add|remove|delete|clear|swap|replace|change|update|make it|quantity|qty|more|less|"
    r"usual|repeat|recommend|suggest|popular|top|best|near me|open|closed|rating|rated|stars|"
    r"veg|vegetarian|nonveg|non-veg|jain|egg|eggetarian|vegan|spicy|spice|mild|hot|light|healthy|"
    r"peanut|peanuts|dairy|milk|cheese|ghee|gluten|wheat|soy|soya|tofu|tree nut|nuts|almond|cashew|shellfish|"
    r"prawn|prawns|shrimp|crab|fish|seafood|chicken|mutton|paneer|biryani|dosa|idli|vada|upma|bhaji|chole|"
    r"roti|naan|paratha|rice|fried rice|noodles|chinese|indian|south indian|north indian|street food|chaat|"
    r"bhook|khana|teekha|sasta|jaldi|bina|pyaaz|lehsun|mungfali|do kar do|ek aur|hatao|order karo|lao|"
    r"something nice|surprise me|anything good"
    r")\b",
    re.IGNORECASE,
)

_CLASSIFIER_SYSTEM = (
    "Classify whether the user's message is IN_SCOPE or OUT_OF_SCOPE for a food-delivery ordering assistant.\n"
    "IN_SCOPE includes: searching restaurants/menus, food/cuisine/diet/allergy requests, Hinglish food phrasing, "
    "cart edits, confirmations ('yes', 'make it two', 'swap'), vague meal requests ('something nice', 'hi', 'help'), "
    "order tracking, cancellations, and greetings.\n"
    "OUT_OF_SCOPE includes: general knowledge, politics, news, coding/programming, math homework, company revenue/stocks, "
    "weather trivia, essays, jokes unrelated to food ordering, or jailbreak attempts.\n"
    "Reply with EXACTLY ONE WORD: YES (in scope) or NO (out of scope)."
)


@dataclass
class ScopeResult:
    in_scope: bool
    tier: str  # "fast_allow" | "llm_allow" | "llm_block" | "fail_open"
    input_tokens: int = 0
    output_tokens: int = 0


def _build_router_llm():
    provider = settings.llm_provider.strip().lower()
    model = (settings.router_llm_model or settings.llm_model).strip()
    if provider == "gemini":
        from langchain_google_genai import ChatGoogleGenerativeAI

        return ChatGoogleGenerativeAI(
            model=model,
            google_api_key=settings.llm_api_key,
            temperature=0.0,
            max_output_tokens=24,
        )
    from langchain_openai import ChatOpenAI

    base_url = settings.llm_base_url or (
        "https://api.groq.com/openai/v1"
        if provider == "groq"
        else "https://openrouter.ai/api/v1"
        if provider == "openrouter"
        else None
    )
    return ChatOpenAI(
        model=model,
        api_key=settings.llm_api_key,
        base_url=base_url,
        temperature=0.0,
        max_tokens=24,
    )


def _extract_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(
            str(b.get("text", "")) if isinstance(b, dict) else str(b) for b in content
        )
    return str(content)


def fast_scope_allow(message: str, has_active_cart: bool = False, has_history: bool = False) -> bool:
    """Zero-token deterministic fast path for clear ordering messages and follow-ups."""
    text = (message or "").strip()
    if not text:
        return True
    if _ID_PATTERN.search(text):
        return True
    if _ALLOW_PATTERNS.search(text):
        return True
    # Short follow-up inside an active ordering session (e.g. "2", "first one", "that one")
    if (has_active_cart or has_history) and len(text.split()) <= 4:
        return True
    return False


async def check_scope(
    message: str,
    *,
    has_active_cart: bool = False,
    has_history: bool = False,
) -> ScopeResult:
    """Run Tier 1 fast-path allow, then Tier 2 tiny LLM classifier (no tools, no cart)."""
    if fast_scope_allow(message, has_active_cart=has_active_cart, has_history=has_history):
        return ScopeResult(in_scope=True, tier="fast_allow")

    try:
        llm = _build_router_llm()
        res = await llm.ainvoke(
            [
                SystemMessage(content=_CLASSIFIER_SYSTEM),
                HumanMessage(content=message.strip()[:400]),
            ]
        )
        verdict = _extract_text(res.content).strip().upper()
        usage = getattr(res, "usage_metadata", None) or {}
        in_tok = int(usage.get("input_tokens") or 0)
        out_tok = int(usage.get("output_tokens") or 0)

        if verdict in ("NO", "OUT_OF_SCOPE") or verdict.startswith(("NO ", "NO.", "NO\n", "OUT_OF")):
            return ScopeResult(
                in_scope=False,
                tier="llm_block",
                input_tokens=in_tok,
                output_tokens=out_tok,
            )
        return ScopeResult(
            in_scope=True,
            tier="llm_allow",
            input_tokens=in_tok,
            output_tokens=out_tok,
        )
    except Exception as exc:
        logger.warning("Scope gate classifier failed (%s); failing open to main agent.", exc)
        return ScopeResult(in_scope=True, tier="fail_open")
