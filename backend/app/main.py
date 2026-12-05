"""Run with: uvicorn app.main:app --host 127.0.0.1 --port 8000"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.agent.runner import manager
from app.api import drafts, profiles, tasks, browser_actions, google_accounts
from app.auth import OwnerAuthMiddleware, router as auth_router, validate_hosted_settings
from app.services.browser import close_browser
from app.services.llm import close_clients
from app.storage import database as db


@asynccontextmanager
async def lifespan(app):
    validate_hosted_settings()
    await db.init_db()
    await db.recover_interrupted_tasks()
    try:
        yield
    finally:
        await manager.shutdown()
        close_browser()
        await close_clients()
        await db.async_engine.dispose()


app = FastAPI(title="AI Browser Assistant", version="0.3.1", lifespan=lifespan)
app.add_middleware(OwnerAuthMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_origin_regex=r"chrome-extension://[a-p]{32}",
                   allow_methods=["GET", "POST"], allow_headers=["Content-Type", "Authorization"])
app.include_router(tasks.router)
app.include_router(profiles.router)
app.include_router(drafts.router)
app.include_router(auth_router)
app.include_router(browser_actions.router)
app.include_router(google_accounts.router)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.3.1"}
