"""Deterministic constraint checkers for Twiggy Genie evals.

Delegates directly to the DeepEval BaseMetric classes in evals.metrics so there
is a single source of truth for all safety & constraint rules.
"""

from __future__ import annotations

from typing import Any, Optional

from deepeval.test_case import LLMTestCase

from evals.metrics import build_deterministic_metrics, build_tool_calls


def evaluate_intent_outcome(
    *,
    intent: dict[str, Any],
    assistant_reply: str,
    tool_events: list[dict[str, Any]],
    dishes_by_id: dict[str, dict[str, Any]],
    restaurants_by_id: Optional[dict[str, dict[str, Any]]] = None,
) -> list[str]:
    """Return a list of deterministic violation descriptions (empty list = PASS)."""
    test_case = LLMTestCase(
        input=intent["text"],
        actual_output=assistant_reply or "",
        tools_called=build_tool_calls(tool_events),
    )
    metrics = build_deterministic_metrics(
        intent=intent,
        dishes_by_id=dishes_by_id,
        restaurants_by_id=restaurants_by_id,
        tool_events=tool_events,
    )
    violations: list[str] = []
    for metric in metrics:
        metric.measure(test_case)
        if not metric.is_successful():
            violations.extend(metric.violations or [metric.reason or metric.__name__])
    return violations
