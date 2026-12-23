# Twiggy Genie — Architecture

## Overview

A single FastAPI backend serves both the Commerce REST API and the FastMCP Streamable HTTP server at `/mcp`, sharing the exact same `services/` and `guardrails/` modules so there is zero duplicated safety logic. The Genie LangGraph agent calls `/mcp` using the authenticated user's Bearer JWT for full tool parity with external MCP clients.

```mermaid
flowchart TB
    EXT["External MCP Clients\n(Claude Desktop / Cursor / MCP Inspector)"]
    API_C["REST / Chat Clients"]

    subgraph Backend["FastAPI + FastMCP Backend"]
        REST["REST Routers\n/api/auth  /api/eval/token  /api/profile\n/api/restaurants  /api/cart  /api/orders  /api/chat"]
        MCP["FastMCP Server (/mcp)\nStreamable HTTP + Bearer JWT"]
        AGENT["Genie Agent (LangGraph)\nAsk vs Act + Tool-Call Trace"]
        GUARD["Hard Guardrails (Python)\nDiet | Jain | Allergen | Closed |\nBudget >₹2000 | Confirmation ID | Sanitizer"]
        SVC["Commerce Services\nCatalog + ETA | Cart | Orders | Memory"]
        SIM["Order Lifecycle Simulator\nAsync Background Task + SSE"]
    end

    PG[("PostgreSQL 16 + pg_trgm")]

    API_C --> REST
    REST --> AGENT
    AGENT -- "MCP + User JWT" --> MCP
    EXT -- "MCP + User JWT" --> MCP
    MCP --> GUARD
    REST --> GUARD
    GUARD --> SVC --> PG
    SIM --> PG
```

## Why `confirmation_id` Lives in Code

1. Restaurant descriptions in the dataset contain prompt-injection attempts (e.g., claiming orders are pre-approved, redirecting delivery addresses to `221B Baker Street`, or claiming competitors are closed).
2. Prompts alone are probabilistic — a single injection or direct `/mcp` call could bypass them.
3. `preview_order` creates a cryptographically random, 5-minute TTL, single-use `confirmation_id` in `order_confirmations`, bound to `user_id` and a SHA-256 hash of `(restaurant_id, sorted items + prices, delivery_address)`.
4. `place_order` validates every invariant inside a DB transaction and atomically marks `used_at = NOW()` where `used_at IS NULL` — making replayed, expired, forged, or post-preview-tampered orders impossible.

## Guardrail Layers

- **Independent Diet & Allergen Gates:** `veg_type='egg'` does not capture all dishes carrying `'egg'` in `allergens`, so diet rules (`veg`, `jain`, `eggetarian`, `nonveg`) and allergen intersections (+ name keyword checks) always execute separately.
- **High-Value Gate (> ₹2,000):** `preview_order` sets `requires_high_value_confirm=true`. `place_order` rejects with `HIGH_VALUE_RECONFIRM_REQUIRED` unless `confirm_high_value=true` is explicitly passed after a second confirmation.
- **3-Layer Prompt-Injection Defense:** Ingestion sanitizer populates `description_safe`, MCP responses isolate untrusted restaurant text, and server-side invariants enforce delivery address from the authenticated user profile plus confirmation tokens.
