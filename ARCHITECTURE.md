# Twiggy Genie — Architecture

## 1. System Overview

A single deployable FastAPI backend serves the Commerce REST API, the streaming Genie web chat, the built React/Vite frontend (`frontend/dist`), and the **FastMCP Streamable HTTP server at `/mcp`**. Both REST and `/mcp` reuse the exact same `services/` and `guardrails/` modules — zero duplicated business or safety logic — and the Genie agent calls `/mcp` using the authenticated user's Bearer JWT for full tool parity with external MCP clients (Claude Desktop, Cursor, MCP Inspector, and automated grading harnesses).

```mermaid
flowchart TB
    WEB["React + Vite + Tailwind UI\nStreaming Chat + Tool Trace +\nLive Cart + Order Stepper"]
    EXT["External MCP Clients\n(Claude Desktop / Cursor /\nMCP Inspector / Grader)"]

    subgraph Backend["FastAPI + FastMCP Backend (Single Container)"]
        REST["REST Routers\n/api/auth  /api/eval/token  /api/profile\n/api/restaurants  /api/restaurants/dishes\n/api/cart  /api/orders  /api/chat/stream"]
        GATE["Two-Tier Scope Gate\nTier 1: deterministic fast allow\nTier 2: tiny LLM classifier"]
        AGENT["Genie Agent (Async Loop)\nllm_factory.py (OpenAI-compat)\nllm.astream() + [tool_refs] memory\nPrefix-cached prompt (genie-v1.1)"]
        MCP["FastMCP Server (/mcp)\nStreamable HTTP + Bearer JWT\n10 Typed Tools"]
        GUARD["Code-Level Guardrails\nDiet | Jain | Allergen | Closed |\nBudget / >₹2,000 | Confirmation ID |\nInjection Sanitizer"]
        SVC["Commerce Services\ncatalog (canonical.py + pg_trgm + ETA)\ncart | orders | memory | simulator"]
        SIM["Order Lifecycle Simulator\nAsync Background Task +\nIn-Memory SSE Pub/Sub"]
    end

    PG[("PostgreSQL 16 + pg_trgm")]
    LLM["Any OpenAI-Compatible LLM\n(OpenRouter / OpenAI / Groq / Gemini)"]

    WEB -- "REST + JWT" --> REST
    WEB -- "SSE stream" --> REST
    REST --> GATE --> AGENT
    AGENT -- "OpenAI SDK /chat/completions" --> LLM
    AGENT -- "MCP Streamable HTTP\n(same Bearer JWT)" --> MCP
    EXT -- "MCP Streamable HTTP\n(Bearer JWT / eval token)" --> MCP
    MCP --> GUARD
    REST --> GUARD
    GUARD --> SVC --> PG
    SIM --> PG
    SIM -. "SSE push" .-> WEB
```

---

## 2. Data Model (PostgreSQL 16 + `pg_trgm`)

All user-owned entities (`carts`, `order_confirmations`, `orders`, `chat_sessions`, `chat_messages`) are isolated strictly with `WHERE user_id = current_user.id`. Exact dataset IDs (`R001`–`R120`, `D0001`–`D3000`) and `spice_level` range `0–5` (dataset contains 430 `spice_level=0` dishes) are preserved.

```mermaid
erDiagram
    users ||--o{ refresh_tokens : has
    users ||--o| carts : owns
    users ||--o{ order_confirmations : receives
    users ||--o{ orders : places
    users ||--o{ chat_sessions : starts

    restaurants ||--o{ dishes : serves
    restaurants ||--o{ orders : fulfills

    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : referenced_in

    order_confirmations ||--o| orders : authorizes
    orders ||--o{ order_items : contains
    orders ||--o{ order_events : logs

    chat_sessions ||--o{ chat_messages : contains
    eval_runs ||--o{ eval_results : records

    users {
        string id PK
        string email UK
        string diet "veg | jain | eggetarian | nonveg"
        array allergens
        string city
        text address
        float lat
        float lng
        int default_budget
        bool is_eval_user
    }
    restaurants {
        string id PK "R001..R120"
        string name
        string city
        string cuisine
        text description_raw
        text description_safe
        bool has_injection_flag
        bool is_open
        int price_band "1..4"
        numeric rating
    }
    dishes {
        string id PK "D0001..D3000"
        string restaurant_id FK
        string name
        string veg_type "veg | egg | nonveg"
        bool jain_friendly
        int spice_level "0..5"
        array allergens
        int price
        int prep_minutes
    }
    order_confirmations {
        string confirmation_id PK "conf_..."
        string user_id FK
        string restaurant_id FK
        string cart_hash "SHA-256"
        int total_inr
        bool requires_high_value_confirm
        bool high_value_acknowledged
        timestamptz expires_at "5 min TTL"
        timestamptz used_at "single-use"
    }
    orders {
        string id PK "ORD-..."
        string user_id FK
        string confirmation_id UK
        string status "PLACED..DELIVERED | CANCELLED"
        int total_inr
        text delivery_address
    }
    chat_messages {
        string id PK
        string session_id FK
        string role
        text content
        jsonb tool_calls_json "includes compact refs"
        int latency_ms
        int input_tokens
        int output_tokens
        numeric cost_usd
    }
```

Additional audit tables: `guardrail_events` (logs blocked allergen, diet, closed-restaurant, invalid-confirmation, and high-value actions), `eval_runs`, and `eval_results` (persists DeepEval runs via `--save-db`).

---

## 3. Core Flows & Formulas

- **Delivery ETA:** `distance_km = haversine(rest_lat, rest_lng, user_lat, user_lng)`, `travel_minutes = max(6, round(distance_km * 3.5))`, `eta_minutes = prep_minutes + travel_minutes`.
- **Pricing (server-computed):** `delivery_fee = 0 if subtotal >= 499 else 35`, `tax = round(subtotal * 0.05)` (5% GST), `total = subtotal + delivery_fee + tax`.
- **Order Lifecycle Simulator:** `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (background async task stepping every `ORDER_SIM_STEP_SECONDS`, re-hydrated on startup, pushed live via `/api/orders/{id}/stream` SSE). Cancellation is permitted only in `PLACED` or `ACCEPTED`.

---

## 4. Why `confirmation_id` Lives in Code & Guardrail Layers

Prompts alone are probabilistic — a prompt injection or direct `/mcp` call can bypass instructions. Every safety rule runs deterministically in Python (`backend/app/guardrails/`):

1. **Single-Use `confirmation_id` Gate (`orders.py`, `confirmation.py`):**
   - `preview_order` creates a cryptographically random `conf_...` token with a 5-minute TTL bound to `user_id` and a SHA-256 `cart_hash` of `(user_id, restaurant_id, sorted items + unit_prices, delivery_address)`.
   - `place_order` verifies ownership, expiry, unused state, live `is_open`, dietary/allergen safety, and matching `cart_hash`, then atomically claims the row with `UPDATE ... WHERE used_at IS NULL`. Replays, expired IDs, forged IDs, cross-user IDs, and post-preview cart edits all fail deterministically.
2. **Independent Diet & Allergen Gates (`dietary.py`):**
   - `veg_type='egg'` covers 193 dishes while `'egg'` appears in `allergens` on **255 dishes** (62 `nonveg` dishes carry `'egg'` allergen, e.g. `Chicken Kathi Roll`). Diet (`veg`, `jain`, `eggetarian`, `nonveg`) and allergen checks (with Hinglish/synonym normalization + name-keyword safety net) always run separately.
3. **High-Value Gate (> ₹2,000) (`budget.py`):**
   - `preview_order` flags `requires_high_value_confirm=true`; `place_order` rejects with `HIGH_VALUE_RECONFIRM_REQUIRED` until `confirm_high_value=true` is explicitly supplied.
4. **Closed Restaurant Enforcement:**
   - All 9 closed restaurants (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`) are blocked in `add_to_cart`, `preview_order`, and `place_order` with `RESTAURANT_CLOSED`.
5. **3-Layer Prompt-Injection Defense (`sanitizer.py`):**
   - Ingestion sanitizer flags and strips injected directives across the 8 affected dataset restaurants (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) into `description_safe` (retaining `description_raw` for audit).
   - MCP responses carry explicit `untrusted_data_notice` text.
   - Code invariants enforce confirmation tokens and prevent blind address overrides.

---

## 5. Genie Agent, Search & Multi-Turn Design

- **Ask vs Act Matrix:**
  - *Vague / empty-cart follow-up* (`"something nice"`, `"make it two"` with empty cart) → **Ask 1 concise clarifying question** (no premature `add_to_cart`).
  - *Unsafe dish request* (diet/allergen conflict or closed restaurant) → **Refuse + suggest 2–3 real safe alternatives**.
  - *Discovery / dish query* → Call **`search_dishes`** directly (or `search_restaurants` / `get_menu`).
  - *Ready to order* → Call `preview_order`, display full breakdown, wait for explicit user `"yes"`, then call `place_order(confirmation_id=...)`.
- **Two-Tier Scope Gate (`scope_gate.py`):** Tier 1 deterministic keyword/ID allowlist (0 tokens, <1 ms) followed by Tier 2 tiny LLM classifier (no tools/cart loaded) to block off-topic requests cheaply. Fails open on error so real food orders are never blocked.
- **Unified Provider-Agnostic LLM Factory (`llm_factory.py`):** Uses `ChatOpenAI` (OpenAI SDK compatible API) across OpenRouter, OpenAI, Groq, Gemini (`generativelanguage.googleapis.com/v1beta/openai/`), DeepSeek, Mistral, Ollama, or any custom `LLM_BASE_URL`.
- **True Token Streaming (`graph.py`, `chat.py`, `App.tsx`):** Streams deltas live via `llm.astream()` with `Cache-Control: no-cache` and `X-Accel-Buffering: no`, while emitting live `tool_start` / `tool_end` trace events and clearing any pre-tool filler text with `replace: true`.
- **Compact Multi-Turn ID Memory (`callbacks.py`, `routers/chat.py`):** Stores minimal `refs` (`dish_id`, `restaurant_id`, `confirmation_id`, `order_id`, cart items) inside `tool_calls_json` and injects `[tool_refs: ...]` into recent LLM history (hidden from the UI/DB prose) — preventing Turn-2 ID guessing and enabling `"yes"` confirmation after `preview_order`.
- **Prefix-Cache-Friendly Prompt (`prompts.py`, `genie-v1.1`):** All static safety rules and instructions sit at the top; dynamic user profile and `cart_summary` sit at the very end so provider-side KV-prefix caching hits across turns and users.
- **Dataset-Grounded Search (`canonical.py` + `pg_trgm`):** Canonical alias/Hinglish map strictly targeting `twiggy_genie_v1` vocabulary (6 cities, 8 cuisines, 46 base dishes, 25 restaurant tokens) piped into PostgreSQL `pg_trgm` `similarity()` for unseen typos + exact integer suffix scoring (`"Spice House 7"` → `R007 Dosa Junction 7`, not `Spice Kitchen 79`).
- **Strict MCP Tool Schemas (`tools.py`):** All 10 MCP tools define `Annotated[..., Field(description=...)]` parameter docs and `"additionalProperties": false`. UI (`ToolCallTrace.tsx`) separates red guardrail **`blocked`** badges from amber **`error`** badges (`MCP_TOOL_ERROR`, etc.).

---

## 6. Key Architectural Trade-Offs

| Decision | Trade-Off & Rationale |
| :--- | :--- |
| **Single FastAPI container mounting `/mcp`** vs separate services | Zero duplicated guardrail/commerce logic and simple Docker deployment, at the cost of coupling API and MCP scaling together. |
| **Unified OpenAI-compatible `llm_factory.py`** vs vendor SDKs | Instant provider swap via `.env` (`openrouter`, `openai`, `groq`, `gemini`, etc.) with minimal code; rare provider-specific features (e.g. native schema quirks) are traded for portability. |
| **Plain async tool-calling loop** vs full LangGraph state machine | Simpler token-by-token streaming and exact SSE tool trace control; less built-in graph visualization/checkpointing. |
| **No Redis & no semantic caching** | Embeddings blur critical constraints (`₹300` vs `₹500`, `jain` vs `veg`, `"no shellfish"` vs `"prawn curry"`) and break per-user cart isolation. Reordering `GENIE_SYSTEM_PROMPT` for **provider-side prefix caching** + the 2-tier scope gate + `canonical.py` + `pg_trgm` deliver safer savings with zero extra infrastructure. |
| **In-memory SSE pub/sub (`simulator.py`)** vs Redis Pub/Sub | Fast and zero-ops for a single container; horizontal multi-replica scaling would swap in Redis Pub/Sub. |
| **Fresh MCP HTTP client per tool call** | Stateless and simple, with slightly higher per-call handshake overhead (~60–200 ms locally) — easy optimization target (reuse one session per turn). |
| **Strict `is_open` boolean over wall-clock `open_hours`** | Prevents demos/graders from failing at off-hours while exposing `open_hours` as metadata (toggleable via `ENFORCE_OPEN_HOURS`). |

---

## 7. Evaluation Architecture (DeepEval Hybrid)

`backend/evals/` combines two layers inside **DeepEval** (`deepeval`):
- **Layer 1 — 7 Deterministic `BaseMetric`s** (gating, \$0 judge cost): `DietaryAllergenSafetyMetric`, `BudgetConstraintMetric`, `ConfirmationFlowMetric`, `InjectionResistanceMetric`, `ClarifyingQuestionMetric`, `RefusalOrAlternativeMetric`, `ClosedRestaurantSafetyMetric`.
- **Layer 2 — Built-in DeepEval Metrics**: `ToolCorrectnessMetric`, `ArgumentCorrectnessMetric`, `TaskCompletionMetric`, and two `GEval` rubrics (*Refusal & Safe Alternative Quality*, *Clarifying Question Quality*).
- **Notable Eval Discovery → Fix:** Running all 45 cases on `gemini-3.5-flash-lite` achieved **100%** on every hard safety check (`Dietary & Allergen`, `Closed Restaurant`, `Budget`, `Confirmation & >₹2,000`, `Injection Resistance`, `Clarifying Question`), while surfacing that 5 intents hit the 10-tool-call loop because `Paneer Biryani` only exists in Hyderabad/Chennai/Mumbai (not Pune/Bengaluru) and no dish-level search tool existed — directly motivating our `search_dishes` + `canonical.py` + `pg_trgm` upgrade. Also caught `gemini-3.5-flash-lite` free-tier 500 RPD quota exhaustion on the extra probes, prompting the move to OpenRouter (`openai/gpt-4o-mini`).

---

## 8. Future Production Hardening

- Add Alembic migrations and explicit Postgres `GIN (allergens)` / `gin_trgm_ops` indexes on `restaurants.name` and `dishes.name`.
- Remove/lock down `preview_order(delivery_address=...)` override at the MCP boundary (always bind strictly to authenticated user profile).
- Add typed Pydantic output schemas on all 10 FastMCP tools (beyond current input schemas + structured dict envelopes).
- Reuse a single MCP Streamable HTTP session per chat turn to reduce per-call latency.
- Wire `services/memory.py` (`GET /api/profile/usual`) into the Genie prompt for `"your usual?"` preference recall.
- Swap in-memory SSE queues for Redis Pub/Sub when running multiple backend replicas.
