"""Candidate emails and password reset by email. Live PG + MinIO, with a stand-in SMTP client."""
from __future__ import annotations

import asyncio
import io
import re
import smtplib
import uuid

import docx
import httpx
import psycopg
import pytest
from httpx import ASGITransport

from app.core.config import settings
from app.main import create_app
from app.services import email_service
from tests.dates import at, day

app = create_app()
PASSWORD = "Passw0rd!23"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@pytest.fixture
def outbox(monkeypatch) -> list:
    sent: list = []
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(settings, "EMAIL_FROM", "jobs@example.com")
    monkeypatch.setattr(settings, "EMAIL_TIMEZONE", "Asia/Kolkata")
    monkeypatch.setattr(settings, "APP_BASE_URL", "https://jobs.example.com/")
    monkeypatch.setattr(email_service, "_deliver", sent.append)
    monkeypatch.setattr(email_service, "_RETRY_DELAYS_S", (0, 0))
    return sent


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


def _db():
    url = "postgresql://" + settings.DATABASE_URL.split("://", 1)[1].replace("+asyncpg", "")
    return psycopg.connect(url, options=f"-c search_path={settings.PG_SCHEMA},public", autocommit=True)


def _email() -> str:
    return f"mail-{uuid.uuid4().hex[:10]}@example.com"


def _cv() -> bytes:
    d = docx.Document()
    d.add_paragraph("Engineer")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _text(msg) -> str:
    return msg.get_body(("plain",)).get_content()


def _bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _login(c, email: str, password: str = PASSWORD) -> httpx.Response:
    return await c.post("/api/v1/auth/login", json={"email": email, "password": password})


async def _staff(c, who: str) -> dict:
    return _bearer((await _login(c, f"{who}@rms.local")).json()["data"]["access_token"])


async def _signup(c, email: str) -> dict:
    r = await c.post("/api/v1/careers/signup",
                     data={"full_name": "Asha Applicant", "email": email, "password": "first-password"},
                     files={"cv_file": ("cv.docx", _cv(), DOCX)})
    assert r.status_code == 201, r.text
    return _bearer(r.json()["data"]["access_token"])


async def _application(c, email: str) -> str:
    """A signed-up candidate, shortlisted for a new role."""
    me = await _signup(c, email)
    hm, bu, hr = await _staff(c, "hm"), await _staff(c, "buhead"), await _staff(c, "hr")
    with _db() as cx:
        bu_id = cx.execute("SELECT bu_id FROM business_units ORDER BY bu_id LIMIT 1").fetchone()[0]
        skill = cx.execute("SELECT skill_id FROM skill_master LIMIT 1").fetchone()[0]
    rid = (await c.post("/api/v1/rrfs", headers=hm, json={
        "position_title": "Mail & Test Role", "positions_count": 3, "assignment_location": "India",
        "justification": "mail tests", "project_name": "P", "project_type": "T_AND_M",
        "needed_by_date": day(90), "min_experience_years": 3, "bu_id": bu_id,
        "skills": [{"skill_id": skill, "req_type": "ESSENTIAL", "priority": 5}]})).json()["data"]["rrf_id"]
    await c.post(f"/api/v1/rrfs/{rid}/transition", headers=hm, json={"action": "SUBMIT", "comment": "go"})
    await c.post(f"/api/v1/rrfs/{rid}/transition", headers=bu, json={"action": "APPROVE", "comment": "ok"})
    assert (await c.post("/api/v1/careers/apply", headers=me, json={"rrf_id": rid})).status_code == 201
    aid = (await c.get("/api/v1/careers/me", headers=me)).json()["data"]["applications"][0]["application_id"]
    r = await c.post(f"/api/v1/applications/{aid}/transition", headers=hr,
                     json={"action": "ADVANCE", "comment": "shortlist"})
    assert r.status_code == 200, r.text
    return aid


async def _schedule(c, hr: dict, aid: str) -> httpx.Response:
    with _db() as cx:
        uid = str(cx.execute("SELECT user_id FROM users WHERE email='interviewer@rms.local'").fetchone()[0])
    return await c.post("/api/v1/interviews", headers=hr, json={
        "application_id": aid, "round": "R1_TECH", "scheduled_start": at(30, "09:30"),
        "scheduled_end": at(30, "10:30"), "mode": "VIDEO", "meeting_link": "https://meet.example/x",
        "panelists": [{"user_id": uid, "is_lead": True}]})


async def test_interview_emails(outbox) -> None:
    email = _email()
    async with _client() as c:
        aid = await _application(c, email)
        hr = await _staff(c, "hr")
        r = await _schedule(c, hr, aid)
        assert r.status_code == 201, r.text
        await email_service.drain()
        assert [m["To"] for m in outbox] == [email]
        body = _text(outbox[0])
        assert outbox[0]["Subject"] == "Interview scheduled: Mail & Test Role"
        assert "15:00 to 16:00 (Asia/Kolkata)" in body  # 09:30 UTC
        assert "https://meet.example/x" in body and "https://jobs.example.com/careers/dashboard" in body
        assert "Mail &amp; Test Role" in outbox[0].get_body(("html",)).get_content()

        # A second attempt at the same round is refused, and nobody is told about it.
        assert (await _schedule(c, hr, aid)).status_code == 409

        url = "/api/v1/interviews/" + r.json()["data"]["interview_id"]
        moved = await c.patch(url, headers=hr, json={
            "action": "RESCHEDULE", "comment": "internal-note", "scheduled_start": at(31, "05:00"),
            "scheduled_end": at(31, "06:00")})
        assert moved.status_code == 200, moved.text
        await email_service.drain()
        assert len(outbox) == 2
        assert "10:30 to 11:30" in _text(outbox[1]) and "15:00 to 16:00" in _text(outbox[1])

        await c.patch("/api/v1/interviews/" + moved.json()["data"]["interview_id"], headers=hr,
                      json={"action": "CANCEL", "comment": "internal-note"})
        await email_service.drain()
        assert len(outbox) == 3 and "cancelled" in outbox[2]["Subject"]
        assert not any("internal-note" in str(m) for m in outbox)

    with _db() as cx:
        n = cx.execute("SELECT count(*) FROM audit_logs WHERE action='EMAIL_SENT' AND after_state->>'to'=%s",
                       (email,)).fetchone()[0]
    assert n == 3


async def _offer(c, hr: dict, aid: str) -> str:
    oid = (await c.post("/api/v1/offers", headers=hr, json={
        "application_id": aid, "designation": "Engineer", "ctc_annual": "INR 12,34,567", "joining_date": day(30),
        "work_location": "Remote", "valid_until": day(5)})).json()["data"]["offer_id"]
    await c.post(f"/api/v1/offers/{oid}/generate-letter", headers=hr)
    return oid


async def _act(c, hr: dict, oid: str, action: str) -> None:
    r = await c.post(f"/api/v1/offers/{oid}/transition", headers=hr, json={"action": action, "comment": "internal-note"})
    assert r.status_code == 200, r.text
    await email_service.drain()


async def test_offer_emails(outbox) -> None:
    async with _client() as c:
        hr = await _staff(c, "hr")
        email = _email()
        oid = await _offer(c, hr, await _application(c, email))
        await email_service.drain()
        assert outbox == []  # a draft is private to HR
        await _act(c, hr, oid, "RELEASE")
        assert [m["To"] for m in outbox] == [email]
        assert "/careers/dashboard" in _text(outbox[0])
        assert "12,34,567" not in str(outbox[0]) and "internal-note" not in str(outbox[0])
        await _act(c, hr, oid, "WITHDRAW")
        assert len(outbox) == 2 and "withdrawn" in _text(outbox[1])

        draft = await _offer(c, hr, await _application(c, _email()))
        await _act(c, hr, draft, "WITHDRAW")
        assert len(outbox) == 2


async def test_candidate_without_account_gets_no_portal_link(outbox) -> None:
    async with _client() as c:
        hr, email = await _staff(c, "hr"), _email()
        aid = await _application(c, email)
        with _db() as cx:
            cx.execute("UPDATE users SET email='gone-' || email WHERE email=%s", (email,))
        await _act(c, hr, await _offer(c, hr, aid), "RELEASE")
        assert "/careers/" not in _text(outbox[0])
        assert "will send you the offer letter" in _text(outbox[0])


async def test_mail_server_trouble_never_fails_the_request(outbox, monkeypatch) -> None:
    attempts: list = []

    def broken(msg) -> None:
        attempts.append(msg)
        raise ConnectionRefusedError("mail server down")

    monkeypatch.setattr(email_service, "_deliver", broken)
    email = _email()
    async with _client() as c:
        aid = await _application(c, email)
        assert (await _schedule(c, await _staff(c, "hr"), aid)).status_code == 201
        await email_service.drain()
    assert len(attempts) == 3
    with _db() as cx:
        row = cx.execute("SELECT after_state->>'error' FROM audit_logs WHERE action='EMAIL_FAILED' "
                         "AND after_state->>'to'=%s", (email,)).fetchone()
    assert row == ("mail server down",)


def test_only_temporary_errors_are_retried() -> None:
    assert email_service._is_temporary(smtplib.SMTPServerDisconnected("x"))
    assert email_service._is_temporary(smtplib.SMTPRecipientsRefused({"a": (451, b"later")}))
    assert not email_service._is_temporary(smtplib.SMTPRecipientsRefused({"a": (550, b"no such user")}))
    assert not email_service._is_temporary(smtplib.SMTPAuthenticationError(535, b"bad password"))


async def _reset_link(c, outbox, email: str) -> str:
    assert (await c.post("/api/v1/auth/forgot-password", json={"email": email})).status_code == 200
    await email_service.drain()
    return re.search(r"https://\S+", _text(outbox[-1]))[0]


async def test_reset_password_by_email(outbox) -> None:
    email = _email()
    async with _client() as c:
        old_session = await _signup(c, email)
        for _ in range(settings.LOGIN_MAX_FAILURES):
            await _login(c, email, "forgotten")
        assert (await _login(c, email, "forgotten")).status_code == 429

        link = await _reset_link(c, outbox, email.upper())
        assert link.startswith("https://jobs.example.com/careers/reset-password#token=")
        token = link.split("token=")[1]
        url = "/api/v1/auth/reset-password"
        assert (await c.get("/api/v1/auth/me", headers=_bearer(token))).status_code == 401  # not a sign-in

        assert (await c.post(url, json={"token": token, "new_password": "short"})).status_code == 422
        ok = await c.post(url, json={"token": token, "new_password": "second-password"})
        assert ok.status_code == 200, ok.text
        again = await c.post(url, json={"token": token, "new_password": "third-password"})
        assert again.status_code == 422 and again.json()["error"]["code"] == "RMS-E-4002"

        # Signed in again straight away despite the earlier lock, and the old session is over.
        assert (await _login(c, email, "second-password")).status_code == 200
        assert (await c.get("/api/v1/auth/me", headers=old_session)).status_code == 401


async def test_reset_link_expires_and_staff_get_the_staff_page(outbox, monkeypatch) -> None:
    async with _client() as c:
        new = (await c.post("/api/v1/users", headers=await _staff(c, "admin"), json={
            "full_name": "New Person", "email": _email(), "role": "HR"})).json()["data"]
        monkeypatch.setattr(settings, "PASSWORD_RESET_MINUTES", -1)
        link = await _reset_link(c, outbox, new["email"])
        assert link.startswith("https://jobs.example.com/reset-password#")
        for token in (link.split("token=")[1], "rubbish"):
            r = await c.post("/api/v1/auth/reset-password", json={"token": token, "new_password": "second-password"})
            assert r.status_code == 422 and r.json()["error"]["code"] == "RMS-E-4002"


async def test_forgot_password_reveals_nothing_and_is_limited(outbox) -> None:
    email = _email()
    async with _client() as c:
        url = "/api/v1/auth/forgot-password"
        unknown = await c.post(url, json={"email": _email()})
        await _signup(c, email)
        for _ in range(settings.PASSWORD_RESET_MAX_REQUESTS + 2):
            r = await c.post(url, json={"email": email})
            assert (r.status_code, r.json()) == (unknown.status_code, unknown.json())
        await email_service.drain()
        assert [m["To"] for m in outbox] == [email] * settings.PASSWORD_RESET_MAX_REQUESTS


async def test_forgot_password_says_so_when_email_is_not_set_up(monkeypatch) -> None:
    monkeypatch.setattr(settings, "APP_ENV", "production")
    async with _client() as c:
        r = await c.post("/api/v1/auth/forgot-password", json={"email": _email()})
        assert r.status_code == 503


async def test_change_password_keeps_this_session_and_ends_others(outbox) -> None:
    email = _email()
    async with _client() as c:
        old = await _signup(c, email)
        r = await c.post("/api/v1/auth/change-password", headers=old,
                         json={"current_password": "first-password", "new_password": "second-password"})
        assert (await c.get("/api/v1/auth/me", headers=_bearer(r.json()["data"]["access_token"]))).status_code == 200
        assert (await c.get("/api/v1/auth/me", headers=old)).status_code == 401


async def test_real_smtp_conversation(outbox, monkeypatch) -> None:
    """The actual SMTP client against a minimal local server."""
    monkeypatch.undo()
    received = asyncio.get_running_loop().create_future()

    async def serve(reader, writer) -> None:
        writer.write(b"220 test\r\n")
        while line := await reader.readline():
            verb = line[:4].upper()
            if verb == b"DATA":
                writer.write(b"354 go\r\n")
                received.set_result(await reader.readuntil(b"\r\n.\r\n"))
            elif verb == b"QUIT":
                writer.write(b"221 bye\r\n")
                break
            writer.write(b"250 ok\r\n")
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(serve, "127.0.0.1", 0)
    for key, value in {"SMTP_HOST": "127.0.0.1", "SMTP_PORT": server.sockets[0].getsockname()[1],
                       "SMTP_SECURITY": "none", "EMAIL_FROM": "jobs@example.com"}.items():
        monkeypatch.setattr(settings, key, value)
    async with server:
        email_service.send_soon(email_service.Email(
            to="a@example.com", subject="Hi\nthere", greeting_name="Asha", intro="Body",
            entity_type="USER", entity_id="smtp-test"))
        await email_service.drain()
        assert b"Subject: Hi there" in await asyncio.wait_for(received, 5)
