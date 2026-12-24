"""Database connections must go back to the pool even when file storage does not answer. Live PG."""
from __future__ import annotations

import asyncio
import threading

import httpx
from httpx import ASGITransport
from sqlalchemy import text

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import create_app
from app.services import storage_service

app = create_app()


async def _in_transaction() -> int:
    async with SessionLocal() as db:
        return (await db.execute(text(
            "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
            "AND state = 'idle in transaction' AND query = 'SELECT 1'"
        ))).scalar_one()


async def test_health_holds_no_connection_while_storage_hangs(monkeypatch) -> None:
    release, entered = threading.Event(), threading.Event()

    class Hanging:
        def bucket_exists(self, _bucket: str) -> bool:
            entered.set()
            release.wait(10)
            return True

    monkeypatch.setattr(storage_service, "get_client", lambda: Hanging())
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        call = asyncio.create_task(c.get("/api/v1/health"))
        try:
            assert await asyncio.to_thread(entered.wait, 5)
            assert await _in_transaction() == 0
        finally:
            release.set()
        assert (await call).status_code == 200


async def test_unreachable_storage_is_a_clear_error(monkeypatch) -> None:
    monkeypatch.setattr(storage_service, "_client", None)
    monkeypatch.setattr(settings, "MINIO_ENDPOINT", "127.0.0.1:1")
    try:
        await storage_service.get_object("cvs/x")
    except storage_service.StorageError as exc:
        assert exc.http_status == 502
    else:
        raise AssertionError("expected StorageError")
