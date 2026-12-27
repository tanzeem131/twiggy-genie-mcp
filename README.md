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

- **Live Web App (Render):** `https://twiggy-genie-mcp-fpnc.onrender.com`
- **Live MCP Endpoint (Streamable HTTP):** `https://twiggy-genie-mcp-fpnc.onrender.com/mcp`
- **Live Health Check:** `https://twiggy-genie-mcp-fpnc.onrender.com/health`
- **Database:** Neon PostgreSQL 16 + `pg_trgm`
- **REST API & OpenAPI Docs (local):** `http://localhost:8000/docs`
- **Architecture & Trade-Offs:** See [ARCHITECTURE.md](ARCHITECTURE.md)

## Test Logins & Getting a Test Token

Create any user via the web UI (**Create Account** tab) or `POST /api/auth/signup`, or generate an isolated grading/eval Bearer token with **`POST /api/eval/token`**:

```bash
curl -X POST https://twiggy-genie-mcp-fpnc.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Returns `{"token": "<JWT>"}` usable as `Authorization: Bearer <JWT>` for both `/mcp` and all REST routes.

*(No hardcoded admin credentials are shipped; every user and eval token is isolated via per-user JWT ownership checks.)*

## Connecting Claude Desktop / Cursor / MCP Inspector

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-mcp-fpnc.onrender.com/mcp",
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
| `search_restaurants` | Discover open restaurants with filters, fuzzy name matching, and computed ETA |
| `search_dishes` | Search dishes directly across open restaurants with canonical aliases, `pg_trgm` typo tolerance, spice/price/ETA caps, and diet/allergen filtering |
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
python -m pytest

# Fast deterministic check (zero judge-LLM cost) on the 13 unique intents
python -m evals.run_evals --unique-only --skip-llm-judge

# Full DeepEval run (40 dataset intents + 5 extra security/multi-turn probes)
python -m evals.run_evals --limit 40 --include-extra --save-db
```

The runner executes both **deterministic DeepEval `BaseMetric`s** (diet/allergen, budget, confirmation & ₹2,000 gate, prompt-injection resistance, clarifying questions, refusal/alternatives, closed-restaurant safety) and **built-in DeepEval metrics** (`ToolCorrectnessMetric`, `ArgumentCorrectnessMetric`, `TaskCompletionMetric`, and custom `GEval` rubrics), writing JSON plus a Markdown summary table to `backend/evals/results/latest_summary.md`.

*(Judge model defaults to your `LLM_PROVIDER` / `LLM_MODEL` / `LLM_API_KEY`; override via `DEEPEVAL_JUDGE_*` env vars. Confident AI telemetry is disabled automatically.)*

## Feature Status

| Area | Status | Notes |
| :--- | :---: | :--- |
| **M1 Auth & Profile** | Done | Signup/login, bcrypt, JWT + refresh rotation, per-user isolation, `POST /api/eval/token` |
| **M2 Commerce API** | Done | 120 restaurants, 3,000 dishes (`spice_level` `0–5`), Haversine ETA, `canonical.py` + `pg_trgm`, `search_dishes`, lifecycle simulator, closed-restaurant blocking |
| **M3 MCP Server (`/mcp`)** | Done | Streamable HTTP, Bearer JWT, 10 tools (all 8 required + `search_dishes`, `update_cart_item`), atomic single-use `confirmation_id` |
| **M4 Genie Agent** | Done | Unified OpenAI-compatible `llm_factory.py`, 2-tier scope gate, compact `[tool_refs]` multi-turn memory, clarifying questions, preview-before-place |
| **M5 Hard Guardrails** | Done | Independent diet + allergen gates, `> ₹2,000` double-confirm gate, closed-restaurant block, 3-layer injection defense, `guardrail_events` audit log |
| **M6 Evals (DeepEval)** | Done | 7 deterministic `BaseMetric`s + `ToolCorrectnessMetric`, `ArgumentCorrectnessMetric`, `TaskCompletionMetric`, 2 `GEval` rubrics + 5 extra probes (`eval_runs` DB persistence + Markdown summary) |
| **G1 Streaming + Tool Trace** | Done | True token-by-token streaming via `llm.astream()` + collapsible MCP trace separating `blocked` vs `error` |
| **G2 Preference Memory** | Done | `services/memory.py` + `GET /api/profile/usual` injected into Genie's dynamic prompt tail (`"Order my usual"`) |
| **G3 Live Order Tracking** | Done | Real-time SSE updates (`/api/orders/{id}/stream`) pushed into **both** the chat thread and the live order stepper |
| **Bonus — Hinglish** | Done | Typing & `en-IN` voice Hinglish understood and replied in Hinglish (`canonical.py`, `dietary.py`, `scope_gate.py`, `prompts.py`) |
| **Bonus — Time & Weather** | Done | IST meal window + free keyless Open-Meteo live city weather (cached 15 min, fails open to time-of-day) in `services/context.py` |
| **Bonus — Voice Ordering** | Done | Browser-native Web Speech API (`SpeechRecognition` mic input + `speechSynthesis` speak toggle, `en-IN`, \$0 API cost) |
| **Bonus — Group Orders** | Not implemented | Out of scope for hackathon sprint |

### Baseline Eval Snapshot (`gemini-3.5-flash-lite`, `genie-v1.0`, 45 cases)
- **Dataset 1–40 Hard Safety Pass Rate:** `39 / 40 (97.5%)` — **100%** on Dietary & Allergen (43/43), Closed Restaurant (43/43), Budget (10/10), Confirmation & >₹2,000 (10/10), Prompt Injection (2/2), Clarifying Question (6/6).
- **Overall (incl. DeepEval LLM judges):** `15 / 45 (33.3%)`, `3.78` avg tool calls, `15.4s` avg / `45.7s` P95 latency, `$0.00221` avg agent cost/intent.
- **Honest Failure Notes:** (1) `gemini-3.5-flash-lite` hit its 500 req/day free-tier cap on `#40` + extra probes `101–105`, prompting the switch to OpenRouter (`openai/gpt-4o-mini`); (2) 5 intents looped to 10 tool calls because `Paneer Biryani` only exists in Hyderabad/Chennai/Mumbai and no dish search tool existed — fixed by adding `search_dishes` + `canonical.py` + `pg_trgm` + `[tool_refs]` + `genie-v1.1` prefix caching. Re-run `python -m evals.run_evals --limit 40 --include-extra --save-db` to refresh numbers on `genie-v1.1`.

## AI Usage Log

- **Development & Review:** Built and audited using AI coding assistance (architecture review, DeepEval metric design, token-streaming refactor, unified OpenAI-compatible `llm_factory.py`, `canonical.py` + `pg_trgm` search, and live contract testing).
- **Runtime Models:** Configurable via `.env` (`openrouter` / `openai/gpt-4o-mini` active; previously tested on `gemini-3.5-flash-lite`).
- **Verification:** All security invariants, `confirmation_id` enforcement, MCP tool contracts, and unit tests (`python -m pytest` — 20 passing) were verified directly against the running Docker stack.
