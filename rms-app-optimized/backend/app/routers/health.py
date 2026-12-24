"""/health router — public liveness (DB + MinIO ping)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import get_db
from app.services import storage_service

router = APIRouter(tags=["health"])


@router.get("/health")
async def health(response: Response, db: AsyncSession = Depends(get_db)) -> dict:
    checks: dict[str, str] = {}

    try:
        await db.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:  # noqa: BLE001
        checks["db"] = f"error: {type(exc).__name__}"
    # Give the connection back before asking MinIO. This runs every few seconds, so with MinIO
    # hanging, held connections would pile up until the pool is empty and the whole app stops.
    await db.close()

    if settings.MINIO_ENDPOINT and settings.MINIO_BUCKET:
        try:
            client = storage_service.get_client()
            # bucket_exists is blocking IO — run off the event loop
            exists = await run_in_threadpool(client.bucket_exists, settings.MINIO_BUCKET)
            checks["minio"] = "ok" if exists else "bucket_missing"
        except Exception as exc:  # noqa: BLE001
            checks["minio"] = f"error: {type(exc).__name__}"
    else:
        checks["minio"] = "not_configured"

    healthy = checks.get("db") == "ok"
    if not healthy:
        response.status_code = 503  # container health checks look at the status, not the body
    return {"success": True, "data": {"status": "ok" if healthy else "degraded", "checks": checks}}
