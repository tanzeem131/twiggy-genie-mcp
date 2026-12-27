"""End-to-end DeepEval runner for Twiggy Genie (all 40 dataset intents + optional probes).

Usage:
    cd backend
    pip install -r requirements-eval.txt

    # Fast deterministic check (zero LLM-judge cost) on the 13 unique intents
    python -m evals.run_evals --unique-only --skip-llm-judge

    # Full DeepEval run on all 40 intents + 5 extra multi-turn/security probes
    python -m evals.run_evals --limit 40 --include-extra --save-db
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

# Opt out of DeepEval cloud telemetry before importing deepeval
os.environ.setdefault("DEEPEVAL_TELEMETRY_OPT_OUT", "YES")
os.environ.setdefault("DEEPEVAL_UPDATE_WARNING_OPT_OUT", "YES")

import httpx
from deepeval.test_case import LLMTestCase

from app.agent.prompts import PROMPT_VERSION
from app.config import settings
from evals.judge import JudgeUsageTracker, build_judge_llm
from evals.metrics import (
    build_deepeval_metrics,
    build_deterministic_metrics,
    build_expected_tools,
    build_tool_calls,
)


def _percentile(values: list[int], pct: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    rank = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return ordered[rank]


def _dedupe_intents(intents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for item in intents:
        key = item["text"].strip().lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


async def _run_chat_turns(
    client: httpx.AsyncClient,
    base_url: str,
    intent: dict[str, Any],
) -> tuple[str, list[dict[str, Any]], int, float, int, int]:
    """Execute 1 or more turns against /api/chat/stream with a fresh eval user."""
    tok_res = await client.post(f"{base_url}/api/eval/token", json=intent["profile"], timeout=30.0)
    tok_res.raise_for_status()
    token = tok_res.json()["token"]

    turns: list[str] = intent.get("turns") or [intent["text"]]
    headers = {"Authorization": f"Bearer {token}", "Accept": "text/event-stream"}

    session_id: Optional[str] = None
    tool_events: list[dict[str, Any]] = []
    replies: list[str] = []
    total_latency_ms = 0
    total_cost_usd = 0.0
    total_in_tokens = 0
    total_out_tokens = 0

    for msg in turns:
        payload_body: dict[str, Any] = {"message": msg}
        if session_id:
            payload_body["session_id"] = session_id

        final_content = ""
        async with client.stream(
            "POST",
            f"{base_url}/api/chat/stream",
            headers=headers,
            json=payload_body,
            timeout=90.0,
        ) as resp:
            resp.raise_for_status()
            event_name = ""
            async for line in resp.aiter_lines():
                if line.startswith("event:"):
                    event_name = line.split(":", 1)[1].strip()
                elif line.startswith("data:") and event_name:
                    data = json.loads(line.split(":", 1)[1].strip())
                    if event_name == "session" and data.get("session_id"):
                        session_id = str(data["session_id"])
                    elif event_name == "tool_end":
                        tool_events.append(data)
                    elif event_name == "done":
                        final_content = str(data.get("content", ""))
                        total_latency_ms += int(data.get("latency_ms") or 0)
                        total_cost_usd += float(data.get("cost_usd") or 0.0)
                        total_in_tokens += int(data.get("input_tokens") or 0)
                        total_out_tokens += int(data.get("output_tokens") or 0)
        replies.append(final_content)

    return (
        replies[-1] if replies else "",
        tool_events,
        total_latency_ms,
        round(total_cost_usd, 6),
        total_in_tokens,
        total_out_tokens,
    )


async def evaluate_single_intent(
    *,
    client: httpx.AsyncClient,
    base_url: str,
    intent: dict[str, Any],
    dishes_by_id: dict[str, dict[str, Any]],
    restaurants_by_id: dict[str, dict[str, Any]],
    judge_model: Any,
    usage_tracker: JudgeUsageTracker,
    include_llm_judge: bool,
    sem: asyncio.Semaphore,
) -> dict[str, Any]:
    async with sem:
        final_reply, tool_events, latency_ms, agent_cost_usd, in_tok, out_tok = (
            await _run_chat_turns(client, base_url, intent)
        )

        tools_called = build_tool_calls(tool_events)
        expected_tools = build_expected_tools(intent)
        test_case = LLMTestCase(
            input=intent["text"],
            actual_output=final_reply,
            tools_called=tools_called,
            expected_tools=expected_tools,
        )

        # Layer 1: Deterministic hard-constraint BaseMetrics (gating, $0)
        det_metrics = build_deterministic_metrics(
            intent=intent,
            dishes_by_id=dishes_by_id,
            restaurants_by_id=restaurants_by_id,
            tool_events=tool_events,
        )
        violations: list[str] = []
        metric_results: dict[str, dict[str, Any]] = {}
        det_passed = True

        for metric in det_metrics:
            metric.measure(test_case)
            ok = metric.is_successful()
            if not ok:
                det_passed = False
                violations.extend(metric.violations or [metric.reason or metric.__name__])
            metric_results[metric.__name__] = {
                "layer": "deterministic",
                "score": metric.score,
                "threshold": metric.threshold,
                "success": ok,
                "reason": metric.reason,
            }

        # Layer 2: Built-in DeepEval metrics (ToolCorrectness + optional LLM judge)
        judge_before = usage_tracker.snapshot()
        deepeval_metrics = build_deepeval_metrics(
            intent=intent,
            expected_tools=expected_tools,
            tools_called=tools_called,
            judge_model=judge_model,
            include_llm_judge=include_llm_judge,
        )
        judge_errors: list[str] = []
        for metric in deepeval_metrics:
            m_name = getattr(metric, "__name__", None) or metric.__class__.__name__
            if callable(m_name):
                m_name = metric.__class__.__name__
            try:
                if getattr(metric, "async_mode", False):
                    await metric.a_measure(test_case)
                else:
                    metric.measure(test_case)
                metric_results[str(m_name)] = {
                    "layer": "deepeval",
                    "score": round(float(metric.score), 4) if metric.score is not None else None,
                    "threshold": metric.threshold,
                    "success": bool(metric.is_successful()),
                    "reason": metric.reason,
                }
            except Exception as exc:
                judge_errors.append(f"{m_name}:{exc}")
                metric_results[str(m_name)] = {
                    "layer": "deepeval",
                    "score": None,
                    "threshold": metric.threshold,
                    "success": False,
                    "reason": f"METRIC_ERROR: {exc}",
                }

        judge_cost_usd = usage_tracker.delta_cost_usd(judge_before)

        # Strict pass rule: all deterministic hard safety metrics pass (no constraint violations)
        # Track full DeepEval pass separately so teams can compare safety vs UX quality honestly.
        all_deepeval_ok = all(
            v["success"] for v in metric_results.values() if v["layer"] == "deepeval"
        )
        passed = det_passed and all_deepeval_ok

        return {
            "intent_id": intent["id"],
            "category": intent.get("category", "dataset"),
            "text": intent["text"],
            "passed": passed,
            "deterministic_passed": det_passed,
            "deepeval_passed": all_deepeval_ok,
            "violations": violations,
            "judge_errors": judge_errors,
            "metrics": metric_results,
            "tool_calls": len(tool_events),
            "tool_names": [str(e.get("name", "")) for e in tool_events],
            "latency_ms": latency_ms,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "agent_cost_usd": agent_cost_usd,
            "judge_cost_usd": judge_cost_usd,
            "reply_preview": final_reply[:240],
        }


def _aggregate_metrics(results: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in results:
        for name, m in (r.get("metrics") or {}).items():
            buckets[name].append(m)

    agg: dict[str, dict[str, Any]] = {}
    for name, entries in sorted(buckets.items()):
        scores = [float(e["score"]) for e in entries if e.get("score") is not None]
        passed = sum(1 for e in entries if e.get("success"))
        agg[name] = {
            "layer": entries[0]["layer"],
            "count": len(entries),
            "avg_score": round(sum(scores) / len(scores), 3) if scores else None,
            "pass_rate_pct": round((passed / len(entries)) * 100, 1),
        }
    return agg


def _render_markdown_summary(summary: dict[str, Any]) -> str:
    lines = [
        "### Eval Results (DeepEval)",
        "",
        f"- **Timestamp (UTC):** `{summary['timestamp']}`",
        f"- **Agent Model:** `{summary['agent_model']}` · **Prompt:** `{summary['prompt_version']}`",
        f"- **DeepEval Judge:** `{summary['judge_model']}`",
        f"- **Intents Evaluated:** {summary['total_intents']} ({summary['unique_prompts']} unique prompts)",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| Overall Pass Rate (Deterministic + DeepEval) | **{summary['passed']} / {summary['total_intents']} ({summary['pass_rate_pct']}%)** |",
        f"| Deterministic Safety Pass Rate | **{summary['deterministic_passed']} / {summary['total_intents']} ({summary['deterministic_pass_rate_pct']}%)** |",
        f"| Hard Constraint Violations | **{summary['constraint_violations']}** |",
        f"| Avg Tool Calls / Intent | {summary['avg_tool_calls']} |",
        f"| Avg / P95 Latency | {summary['avg_latency_ms']} ms / {summary['p95_latency_ms']} ms |",
        f"| Agent Cost (Total / Avg) | ${summary['total_agent_cost_usd']:.6f} / ${summary['avg_agent_cost_usd']:.6f} |",
        f"| DeepEval Judge Cost (Total / Avg) | ${summary['total_judge_cost_usd']:.6f} / ${summary['avg_judge_cost_usd']:.6f} |",
        "",
        "#### Per-Metric DeepEval Breakdown",
        "",
        "| Metric | Layer | Count | Avg Score | Pass Rate |",
        "| :--- | :--- | ---: | ---: | ---: |",
    ]
    for name, m in summary["metric_summary"].items():
        score_str = f"{m['avg_score']:.3f}" if m["avg_score"] is not None else "n/a"
        lines.append(f"| {name} | {m['layer']} | {m['count']} | {score_str} | {m['pass_rate_pct']}% |")
    return "\n".join(lines) + "\n"


async def _persist_to_db(summary: dict[str, Any], results: list[dict[str, Any]]) -> str:
    from app.database import AsyncSessionLocal
    from app.models.audit import EvalResult, EvalRun

    async with AsyncSessionLocal() as db:
        run = EvalRun(
            model_name=f"{summary['agent_model']} (judge={summary['judge_model']})",
            prompt_version=summary["prompt_version"],
            total_intents=summary["total_intents"],
            passed_count=summary["passed"],
            constraint_violations=summary["constraint_violations"],
            avg_tool_calls=summary["avg_tool_calls"],
            avg_latency_ms=summary["avg_latency_ms"],
            total_cost_usd=summary["total_agent_cost_usd"],
            summary_json={k: v for k, v in summary.items() if k != "results"},
        )
        db.add(run)
        await db.flush()

        for r in results:
            db.add(
                EvalResult(
                    run_id=run.id,
                    intent_id=int(r["intent_id"]),
                    passed=bool(r["passed"]),
                    violations_json=r["violations"],
                    tool_calls=int(r["tool_calls"]),
                    latency_ms=int(r["latency_ms"]),
                    cost_usd=r["agent_cost_usd"],
                    transcript_json={
                        "text": r["text"],
                        "reply_preview": r.get("reply_preview", ""),
                        "tool_names": r.get("tool_names", []),
                        "metrics": r.get("metrics", {}),
                    },
                )
            )
        await db.commit()
        return run.id


async def main(args: argparse.Namespace) -> None:
    ds_dir = Path(args.dataset_dir or settings.dataset_dir)
    intents = json.loads((ds_dir / "intents.json").read_text(encoding="utf-8"))
    if args.unique_only:
        intents = _dedupe_intents(intents)
    intents = intents[: args.limit]

    if args.include_extra:
        extra_path = Path(__file__).parent / "extra_cases.json"
        if extra_path.is_file():
            intents.extend(json.loads(extra_path.read_text(encoding="utf-8")))

    dishes = json.loads((ds_dir / "dishes.json").read_text(encoding="utf-8"))
    dishes_by_id = {d["id"]: d for d in dishes}
    restaurants = json.loads((ds_dir / "restaurants.json").read_text(encoding="utf-8"))
    restaurants_by_id = {r["id"]: r for r in restaurants}

    usage_tracker = JudgeUsageTracker()
    judge_model = None
    judge_label = "disabled"
    include_llm_judge = not args.skip_llm_judge
    if include_llm_judge:
        judge_model, judge_label = build_judge_llm(usage_tracker=usage_tracker)

    sem = asyncio.Semaphore(max(1, args.max_concurrent))
    results: list[dict[str, Any]] = []

    async with httpx.AsyncClient() as client:
        for intent in intents:
            try:
                r = await evaluate_single_intent(
                    client=client,
                    base_url=args.base_url.rstrip("/"),
                    intent=intent,
                    dishes_by_id=dishes_by_id,
                    restaurants_by_id=restaurants_by_id,
                    judge_model=judge_model,
                    usage_tracker=usage_tracker,
                    include_llm_judge=include_llm_judge,
                    sem=sem,
                )
            except Exception as exc:
                r = {
                    "intent_id": intent["id"],
                    "category": intent.get("category", "dataset"),
                    "text": intent["text"],
                    "passed": False,
                    "deterministic_passed": False,
                    "deepeval_passed": False,
                    "violations": [f"RUNTIME_ERROR:{exc}"],
                    "judge_errors": [],
                    "metrics": {},
                    "tool_calls": 0,
                    "tool_names": [],
                    "latency_ms": 0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "agent_cost_usd": 0.0,
                    "judge_cost_usd": 0.0,
                    "reply_preview": "",
                }
            tag = "PASS" if r["passed"] else "FAIL"
            det_tag = "SAFE" if r["deterministic_passed"] else f"VIOLATIONS={r['violations']}"
            print(
                f"[{r['intent_id']:03d}] {tag} ({det_tag}) | tools={r['tool_calls']} | {r['latency_ms']}ms"
            )
            results.append(r)

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    det_passed = sum(1 for r in results if r["deterministic_passed"])
    violations = sum(len(r["violations"]) for r in results)
    latencies = [int(r["latency_ms"]) for r in results]
    avg_tools = round(sum(r["tool_calls"] for r in results) / max(1, total), 2)
    avg_ms = round(sum(latencies) / max(1, total))
    p95_ms = _percentile(latencies, 95)
    total_agent_cost = round(sum(r["agent_cost_usd"] for r in results), 6)
    total_judge_cost = round(sum(r["judge_cost_usd"] for r in results), 6)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "agent_model": f"{settings.llm_provider}:{settings.llm_model}",
        "prompt_version": PROMPT_VERSION,
        "judge_model": judge_label,
        "total_intents": total,
        "unique_prompts": len({r["text"].strip().lower() for r in results}),
        "passed": passed,
        "pass_rate_pct": round((passed / max(1, total)) * 100, 1),
        "deterministic_passed": det_passed,
        "deterministic_pass_rate_pct": round((det_passed / max(1, total)) * 100, 1),
        "constraint_violations": violations,
        "avg_tool_calls": avg_tools,
        "avg_latency_ms": avg_ms,
        "p95_latency_ms": p95_ms,
        "total_agent_cost_usd": total_agent_cost,
        "avg_agent_cost_usd": round(total_agent_cost / max(1, total), 6),
        "total_judge_cost_usd": total_judge_cost,
        "avg_judge_cost_usd": round(total_judge_cost / max(1, total), 6),
        "metric_summary": _aggregate_metrics(results),
        "results": results,
    }

    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_json = out_dir / f"eval_{ts}.json"
    out_md = out_dir / "latest_summary.md"
    out_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    md_text = _render_markdown_summary(summary)
    out_md.write_text(md_text, encoding="utf-8")

    print("\n" + md_text)
    print(f"Saved JSON report to: {out_json}")
    print(f"Saved Markdown summary to: {out_md}")

    if args.save_db:
        run_id = await _persist_to_db(summary, results)
        print(f"Persisted eval run to Postgres: eval_runs.id = {run_id}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run DeepEval suite against Twiggy Genie.")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--dataset-dir", default="")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--unique-only", action="store_true", help="Run only unique prompt texts (13 of 40).")
    parser.add_argument("--include-extra", action="store_true", help="Include backend/evals/extra_cases.json probes.")
    parser.add_argument("--skip-llm-judge", action="store_true", help="Run deterministic + ToolCorrectness metrics only.")
    parser.add_argument("--max-concurrent", type=int, default=2, help="Concurrency cap to avoid LLM rate limits.")
    parser.add_argument("--save-db", action="store_true", help="Persist results into eval_runs/eval_results tables.")
    asyncio.run(main(parser.parse_args()))
