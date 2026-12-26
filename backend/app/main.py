"""FastAPI entrypoint mounting Commerce REST API, Genie SSE chat, and FastMCP at /mcp."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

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


@app.middleware("http")
async def _normalize_mcp_trailing_slash(request, call_next):
    # Prevent FastAPI's SPA GET /{full_path:path} from turning POST /mcp into 405
    if request.scope.get("path") == "/mcp":
        request.scope["path"] = "/mcp/"
        if "raw_path" in request.scope:
            request.scope["raw_path"] = b"/mcp/"
    return await call_next(request)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "twiggy-genie"}


# Serve built React frontend (frontend/dist) after all /api, /health, and /mcp routes
_FRONTEND_CANDIDATES = (
    Path("/app/frontend/dist"),
    Path(__file__).resolve().parents[2] / "frontend" / "dist",
)
_FRONTEND_DIR = next((p for p in _FRONTEND_CANDIDATES if (p / "index.html").is_file()), None)

if _FRONTEND_DIR is not None:
    _assets_dir = _FRONTEND_DIR / "assets"
    if _assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(_assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str):
        if full_path.startswith(("api/", "mcp")):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (_FRONTEND_DIR / full_path).resolve()
        if full_path and str(candidate).startswith(str(_FRONTEND_DIR.resolve())) and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(_FRONTEND_DIR / "index.html"))
