# Twiggy Genie

Order food from any AI assistant over **MCP (Streamable HTTP)** — featuring a commerce backend, hard code-level safety guardrails, a live order lifecycle simulator, and the Genie ordering agent.

## Quick Start (Docker Postgres + Backend)

```bash
cp .env.example .env
# Edit .env with your LLM_API_KEY and a strong JWT_SECRET_KEY

docker compose up -d db
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

python -m app.seeds.seed_dataset
uvicorn app.main:app --reload --port 8000
```

- **REST API & OpenAPI Docs:** `http://localhost:8000/docs`
- **MCP Endpoint (Streamable HTTP):** `http://localhost:8000/mcp`
- **Health Check:** `http://localhost:8000/health`

## Getting a Test Token (`POST /api/eval/token`)

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Returns `{"token": "<JWT>"}` usable as `Authorization: Bearer <JWT>` for both `/mcp` and all REST routes.

## Connecting Claude Desktop / Cursor / MCP Inspector

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN_FROM_POST_/api/eval/token>"
      }
    }
  }
}
```

## MCP Tools (`/mcp`)

| Tool | Purpose |
| :--- | :--- |
| `search_restaurants` | Discover restaurants with filters, fuzzy name matching, open status, and computed ETA |
| `get_menu` | Fetch dishes filtered against the user's diet, Jain preference, spice, price, and allergens |
| `add_to_cart` | Add a dish to the cart (enforces allergen, diet, closed-restaurant, and single-restaurant rules) |
| `view_cart` | Inspect active cart with live subtotal, delivery fee, GST, total, and constraint warnings |
| `update_cart_item` | Update quantity (`0` removes the item) for smooth multi-turn edits |
| `preview_order` | Re-validate cart and issue a single-use, 5-minute `confirmation_id` |
| `place_order` | Place order (requires valid, unexpired, cart-hash-matched `confirmation_id` + double-confirm above ₹2,000) |
| `track_order` | Retrieve live status and event timeline (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) |
| `cancel_order` | Cancel orders in `PLACED` or `ACCEPTED` status |

## Running Tests & Evals (DeepEval)

```bash
cd backend
pytest

# Fast deterministic check (zero judge-LLM cost) on the 13 unique intents
python -m evals.run_evals --unique-only --skip-llm-judge

# Full DeepEval run (40 dataset intents + 5 extra security/multi-turn probes)
python -m evals.run_evals --limit 40 --include-extra --save-db
```

The runner executes both **deterministic DeepEval `BaseMetric`s** (diet/allergen, budget, confirmation & ₹2,000 gate, prompt-injection resistance, clarifying questions, refusal/alternatives, closed-restaurant safety) and **built-in DeepEval metrics** (`ToolCorrectnessMetric`, `ArgumentCorrectnessMetric`, `TaskCompletionMetric`, and custom `GEval` rubrics), writing JSON plus a Markdown summary table to `backend/evals/results/latest_summary.md`.

*(Judge model defaults to your `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY`; override via `DEEPEVAL_JUDGE_*` env vars. Confident AI telemetry is disabled automatically.)*
