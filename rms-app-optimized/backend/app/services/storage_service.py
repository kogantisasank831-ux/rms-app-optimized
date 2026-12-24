"""storage_service — MinIO access (single provided bucket, key prefixes per ADR-003).

Uploads are server-side only (never presigned PUT from browser). Downloads use short-lived
presigned GET urls. All blocking MinIO calls are offloaded from the event loop.
"""
from __future__ import annotations

import io
import os
import time
from datetime import timedelta

import certifi
import urllib3
from fastapi.concurrency import run_in_threadpool
from minio import Minio
from minio.error import S3Error

from app.core.config import settings
from app.core.errors import NotFoundError, StorageError

# allowed logical prefixes inside the single bucket
CV_PREFIX = "cvs/"
OFFER_PREFIX = "offers/"
TEMPLATE_PREFIX = "templates/"
AVATAR_PREFIX = "avatars/"  # profile photos (icon + profile WebP renditions)
ALLOWED_PREFIXES = (CV_PREFIX, OFFER_PREFIX, TEMPLATE_PREFIX, AVATAR_PREFIX)

_PRESIGN_EXPIRY = timedelta(minutes=15)

# A link is reused for a few minutes so the browser can cache avatars instead of re-downloading them
# under a new signature on every refresh. It always has at least 10 of its 15 minutes left.
_URL_REUSE_SECONDS = 300.0
_URL_CACHE_MAX = 5000
_url_cache: dict[str, tuple[float, str]] = {}

# The library default waits 5 minutes per attempt, during which the request keeps its database
# connection. Fail within seconds instead.
_TIMEOUT = urllib3.Timeout(connect=3, read=15)
_RETRY = urllib3.Retry(total=1, backoff_factor=0.2)

_client: Minio | None = None
_link_client: Minio | None = None


def get_client() -> Minio:
    global _client
    if _client is None:
        if not settings.MINIO_ENDPOINT or not settings.MINIO_BUCKET:
            raise StorageError("MinIO is not configured")
        _client = Minio(
            settings.MINIO_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_SECURE,
            http_client=urllib3.PoolManager(
                maxsize=10, timeout=_TIMEOUT, retries=_RETRY,
                cert_reqs="CERT_REQUIRED", ca_certs=os.environ.get("SSL_CERT_FILE") or certifi.where(),
            ),
        )
    return _client


def _get_link_client() -> Minio:
    """Client that signs download links. The host is part of the signature, so links for a browser
    must be signed for the public address. An explicit region keeps signing offline."""
    global _link_client
    if not settings.MINIO_PUBLIC_ENDPOINT:
        return get_client()
    if _link_client is None:
        _link_client = Minio(
            settings.MINIO_PUBLIC_ENDPOINT,
            access_key=settings.MINIO_ACCESS_KEY,
            secret_key=settings.MINIO_SECRET_KEY,
            secure=settings.MINIO_PUBLIC_SECURE,
            region=settings.MINIO_REGION,
        )
    return _link_client


def is_allowed_key(object_key: str) -> bool:
    return object_key.startswith(ALLOWED_PREFIXES)


async def put_object(object_key: str, data: bytes, content_type: str,
                     metadata: dict[str, str] | None = None) -> str:
    """Upload bytes to the bucket; returns the object key. Raises StorageError on failure."""
    client = get_client()
    try:
        await run_in_threadpool(
            client.put_object,
            settings.MINIO_BUCKET,
            object_key,
            io.BytesIO(data),
            len(data),
            content_type,
            metadata,
        )
    except S3Error as exc:
        raise StorageError(f"Upload failed: {exc.code}") from exc
    except urllib3.exceptions.HTTPError as exc:
        raise StorageError("File storage is not reachable. Please try again.") from exc
    _url_cache.pop(object_key, None)
    return object_key


async def get_object(object_key: str) -> bytes:
    """Fetch an object's bytes (e.g. the fixed offer template). Raises StorageError on failure."""
    client = get_client()

    def _read() -> bytes:
        resp = client.get_object(settings.MINIO_BUCKET, object_key)
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()

    try:
        return await run_in_threadpool(_read)
    except S3Error as exc:
        raise StorageError(f"Read failed: {exc.code}") from exc
    except urllib3.exceptions.HTTPError as exc:
        raise StorageError("File storage is not reachable. Please try again.") from exc


async def object_exists(object_key: str) -> bool:
    client = get_client()
    try:
        await run_in_threadpool(client.stat_object, settings.MINIO_BUCKET, object_key)
        return True
    except S3Error as exc:
        if exc.code in ("NoSuchKey", "NoSuchObject", "NotFound"):
            return False
        raise StorageError(f"Stat failed: {exc.code}") from exc
    except urllib3.exceptions.HTTPError as exc:
        raise StorageError("File storage is not reachable. Please try again.") from exc


async def presigned_get_url(object_key: str, *, ensure_exists: bool = True) -> str:
    """Return a presigned GET url (15m). 404 if the object is missing."""
    client = _get_link_client()
    if ensure_exists and not await object_exists(object_key):
        raise NotFoundError(f"Object not found: {object_key}")
    now = time.monotonic()
    hit = _url_cache.get(object_key)
    if hit and hit[0] > now:
        return hit[1]
    try:
        url = await run_in_threadpool(
            client.presigned_get_object,
            settings.MINIO_BUCKET,
            object_key,
            _PRESIGN_EXPIRY,
        )
    except S3Error as exc:
        raise StorageError(f"Presign failed: {exc.code}") from exc
    except urllib3.exceptions.HTTPError as exc:
        raise StorageError("File storage is not reachable. Please try again.") from exc
    if len(_url_cache) >= _URL_CACHE_MAX:
        _url_cache.clear()
    _url_cache[object_key] = (now + _URL_REUSE_SECONDS, url)
    return url
