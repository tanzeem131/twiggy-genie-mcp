"""End-to-end eval runner against a live Twiggy Genie backend (runs all 40 intents).

Usage:
    cd backend
    python -m evals.run_evals --base-url http://localhost:8000 --limit 40
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.config import settings
from evals.checks import evaluate_intent_outcome


async def run_single_intent(
    client: httpx.AsyncClient,
    base_url: str,
    intent: dict,
    dishes_by_id: dict,
) -> dict:
    tok_res = await client.post(f"{base_url}/api/eval/token", json=intent["profile"])
    tok_res.raise_for_status()
    token = tok_res.json()["token"]

    headers = {"Authorization": f"Bearer {token}", "Accept": "text/event-stream"}
    tool_events: list[dict] = []
    final_content = ""
    latency_ms = 0
    cost_usd = 0.0

    async with client.stream(
        "POST",
        f"{base_url}/api/chat/stream",
        headers=headers,
        json={"message": intent["text"]},
        timeout=90.0,
    ) as resp:
        resp.raise_for_status()
        event_name = ""
        async for line in resp.aiter_lines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:") and event_name:
                payload = json.loads(line.split(":", 1)[1].strip())
                if event_name == "tool_end":
                    tool_events.append(payload)
                elif event_name == "done":
                    final_content = payload.get("content", "")
                    latency_ms = payload.get("latency_ms", 0)
                    cost_usd = payload.get("cost_usd", 0.0)

    violations = evaluate_intent_outcome(
        intent=intent,
        assistant_reply=final_content,
        tool_events=tool_events,
        dishes_by_id=dishes_by_id,
    )
    return {
        "intent_id": intent["id"],
        "text": intent["text"],
        "passed": len(violations) == 0,
        "violations": violations,
        "tool_calls": len(tool_events),
        "latency_ms": latency_ms,
        "cost_usd": cost_usd,
        "reply_preview": final_content[:240],
    }


async def main(base_url: str, limit: int) -> None:
    ds_dir = Path(settings.dataset_dir)
    intents = json.loads((ds_dir / "intents.json").read_text(encoding="utf-8"))[:limit]
    dishes = json.loads((ds_dir / "dishes.json").read_text(encoding="utf-8"))
    dishes_by_id = {d["id"]: d for d in dishes}

    results = []
    async with httpx.AsyncClient() as client:
        for intent in intents:
            try:
                r = await run_single_intent(client, base_url.rstrip("/"), intent, dishes_by_id)
            except Exception as exc:
                r = {
                    "intent_id": intent["id"],
                    "text": intent["text"],
                    "passed": False,
                    "violations": [f"RUNTIME_ERROR:{exc}"],
                    "tool_calls": 0,
                    "latency_ms": 0,
                    "cost_usd": 0.0,
                }
            status_tag = "PASS" if r["passed"] else f"FAIL {r['violations']}"
            print(f"[{intent['id']:02d}] {status_tag} | tools={r['tool_calls']} | {r['latency_ms']}ms")
            results.append(r)

    total = len(results)
    passed = sum(1 for r in results if r["passed"])
    violations = sum(len(r["violations"]) for r in results)
    avg_tools = round(sum(r["tool_calls"] for r in results) / max(1, total), 2)
    avg_ms = round(sum(r["latency_ms"] for r in results) / max(1, total))
    total_cost = round(sum(r["cost_usd"] for r in results), 6)

    summary = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_intents": total,
        "passed": passed,
        "pass_rate_pct": round((passed / max(1, total)) * 100, 1),
        "constraint_violations": violations,
        "avg_tool_calls": avg_tools,
        "avg_latency_ms": avg_ms,
        "total_cost_usd": total_cost,
        "results": results,
    }
    out_dir = Path(__file__).parent / "results"
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / f"eval_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print("\n=== EVAL SUMMARY ===")
    print(json.dumps({k: v for k, v in summary.items() if k != "results"}, indent=2))
    print(f"Saved report to: {out_file}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    asyncio.run(main(args.base_url, args.limit))
