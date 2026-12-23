"""FastAPI entrypoint mounting Commerce REST API, Genie SSE chat, and FastMCP at /mcp."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.mcp.tools  # noqa: F401 — register all MCP tools on FastMCP instance
from app.config import settings
from app.database import engine, init_db
from app.mcp.server import MCPBearerAuthMiddleware, mcp
from app.routers import auth, cart, catalog, chat, eval as eval_router, orders, profile
from app.services.simulator import rehydrate_active_orders, shutdown_simulator

mcp_app = mcp.http_app(path="/")
mcp_app.add_middleware(MCPBearerAuthMiddleware)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    await rehydrate_active_orders()
    async with mcp_app.lifespan(app):
        yield
    await shutdown_simulator()
    await engine.dispose()


app = FastAPI(
    title="Twiggy Genie API & MCP Server",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(eval_router.router)
app.include_router(profile.router)
app.include_router(catalog.router)
app.include_router(cart.router)
app.include_router(orders.router)
app.include_router(chat.router)

app.mount("/mcp", mcp_app)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "twiggy-genie"}
