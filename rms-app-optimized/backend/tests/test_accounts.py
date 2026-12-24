"""Sign-in lockout, password changes and resets, career sign-up and offer expiry. Live PG + MinIO."""
from __future__ import annotations

import io
import uuid

import docx
import httpx
import psycopg
from httpx import ASGITransport

from app.core.config import settings
from app.main import create_app
from tests.dates import day

app = create_app()
transport = ASGITransport(app=app)
ADMIN = {"email": "admin@rms.local", "password": "Passw0rd!23"}
HR = {"email": "hr@rms.local", "password": "Passw0rd!23"}
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=transport, base_url="http://test")


def _db():
    url = "postgresql://" + settings.DATABASE_URL.split("://", 1)[1].replace("+asyncpg", "")
    return psycopg.connect(url, options=f"-c search_path={settings.PG_SCHEMA},public")


def _email() -> str:
    return f"acc-{uuid.uuid4().hex[:10]}@example.com"


async def _login(c, email: str, password: str) -> httpx.Response:
    return await c.post("/api/v1/auth/login", json={"email": email, "password": password})


async def _headers(c, creds: dict) -> dict:
    r = await _login(c, **creds)
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


async def _new_user(c, h: dict) -> dict:
    r = await c.post("/api/v1/users", headers=h, json={
        "full_name": "New Person", "email": _email(), "role": "INTERVIEWER"})
    assert r.status_code == 200, r.text
    return r.json()["data"]


async def _signup(c, **over) -> httpx.Response:
    data = {"full_name": "Asha Applicant", "email": _email(), "password": "a-good-password", **over}
    d = docx.Document()
    d.add_paragraph("Engineer")
    b = io.BytesIO()
    d.save(b)
    return await c.post("/api/v1/careers/signup", data=data, files={"cv_file": ("cv.docx", b.getvalue(), DOCX)})


async def test_lockout_after_repeated_failures() -> None:
    email = _email()
    async with _client() as c:
        for _ in range(settings.LOGIN_MAX_FAILURES):
            assert (await _login(c, email, "wrong")).status_code == 401
        r = await _login(c, email, "wrong")
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "RMS-E-4291"


async def test_new_user_gets_own_password_and_can_change_it() -> None:
    async with _client() as c:
        admin = await _headers(c, ADMIN)
        user = await _new_user(c, admin)
        temp = user["temporary_password"]
        assert temp and temp != "Passw0rd!23"
        h = await _headers(c, {"email": user["email"], "password": temp})

        bad = await c.post("/api/v1/auth/change-password", headers=h,
                           json={"current_password": "nope", "new_password": "another-password"})
        assert bad.status_code == 422
        ok = await c.post("/api/v1/auth/change-password", headers=h,
                          json={"current_password": temp, "new_password": "another-password"})
        assert ok.status_code == 200, ok.text
        assert (await _login(c, user["email"], temp)).status_code == 401
        assert (await _login(c, user["email"], "another-password")).status_code == 200

        reset = await c.post(f"/api/v1/users/{user['user_id']}/reset-password", headers=admin)
        assert reset.status_code == 200, reset.text
        assert (await _login(c, user["email"], reset.json()["data"]["temporary_password"])).status_code == 200
        assert (await c.post(f"/api/v1/users/{user['user_id']}/reset-password",
                             headers=await _headers(c, HR))).status_code == 403


async def test_admin_cannot_lock_themselves_out() -> None:
    async with _client() as c:
        h = await _headers(c, ADMIN)
        me = (await c.get("/api/v1/auth/me", headers=h)).json()["data"]
        r = await c.patch(f"/api/v1/users/{me['user_id']}", headers=h, json={"is_active": False})
        assert r.status_code == 422


async def test_signup_rejects_bad_input() -> None:
    async with _client() as c:
        for over in ({"email": "not-an-email"}, {"password": "short"}, {"password": "x" * 73},
                     {"full_name": "x" * 121}, {"phone": "9" * 21}):
            r = await _signup(c, **over)
            assert r.status_code == 422, (over, r.text)


async def test_candidate_search_matches_text_literally() -> None:
    async with _client() as c:
        name = f"Zed {uuid.uuid4().hex[:8]}"
        assert (await _signup(c, full_name=name)).status_code == 201
        h = await _headers(c, HR)
        hit = await c.get("/api/v1/candidates", params={"q": name.lower()}, headers=h)
        assert [x["full_name"] for x in hit.json()["data"]] == [name]
        assert (await c.get("/api/v1/candidates", params={"q": "%zed_"}, headers=h)).json()["data"] == []


async def test_expired_offer_cannot_be_accepted() -> None:
    async with _client() as c:
        s = await _signup(c)
        me = {"Authorization": f"Bearer {s.json()['data']['access_token']}"}
        job = (await c.get("/api/v1/careers/jobs")).json()["data"][0]["rrf_id"]
        assert (await c.post("/api/v1/careers/apply", headers=me, json={"rrf_id": job})).status_code == 201
        app_id = (await c.get("/api/v1/careers/me", headers=me)).json()["data"]["applications"][0]["application_id"]
        with _db() as cx:
            cx.execute("UPDATE applications SET current_stage='OFFER' WHERE application_id=%s", (app_id,))
            cx.commit()
        hr = await _headers(c, HR)
        oid = (await c.post("/api/v1/offers", headers=hr, json={
            "application_id": app_id, "designation": "Engineer", "ctc_annual": "INR 1",
            "joining_date": day(30), "work_location": "Remote", "valid_until": day(5)})).json()["data"]["offer_id"]
        await c.post(f"/api/v1/offers/{oid}/generate-letter", headers=hr)
        await c.post(f"/api/v1/offers/{oid}/transition", headers=hr, json={"action": "RELEASE", "comment": "go"})

        def expire(d: str) -> None:
            with _db() as cx:
                cx.execute("UPDATE offers SET valid_until=%s WHERE offer_id=%s", (d, oid))
                cx.commit()

        url = f"/api/v1/careers/offers/{oid}/respond"
        expire(day(-2))
        offer = (await c.get("/api/v1/careers/me", headers=me)).json()["data"]["applications"][0]["offer"]
        assert offer["expired"] is True
        assert (await c.post(url, headers=me, json={"action": "ACCEPT"})).status_code == 422
        expire(day(2))
        ok = await c.post(url, headers=me, json={"action": "ACCEPT"})
        assert ok.status_code == 200, ok.text
