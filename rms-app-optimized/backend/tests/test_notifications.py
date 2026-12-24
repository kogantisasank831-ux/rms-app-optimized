"""In-app notifications: who gets one, and that people can only see and clear their own. Live PG."""
from __future__ import annotations

from app.db.session import SessionLocal
from app.services import notification_service
from tests.dates import day
from tests.test_accounts import _signup
from tests.test_offers import CTX, _app, _approved_rrf, _client, _db, _h

LIST = "/api/v1/notifications"
TERMS = {"designation": "Engineer", "ctc_annual": "Rs. 10,00,000", "joining_date": day(60), "work_location": "Mumbai"}


async def _mine(c, token: str) -> dict:
    r = await c.get(LIST, headers=_h(token))
    assert r.status_code == 200, r.text
    return r.json()


async def _user_id(c, token: str) -> str:
    return (await c.get("/api/v1/auth/me", headers=_h(token))).json()["data"]["user_id"]


async def _notify(user_id: str, title: str, link_path: str | None = None) -> None:
    async with SessionLocal() as db:
        await notification_service.notify(db, user_id=user_id, title=title, link_path=link_path)
        await db.commit()


async def test_requires_sign_in():
    async with _client() as c:
        assert (await c.get(LIST)).status_code == 401


async def test_approval_notifies_head_then_creator():
    async with _client() as c:
        rid = await _approved_rrf(c, CTX, positions_count=1)
        for token, words in ((CTX["bu"], "is waiting for your approval"), (CTX["hm"], "was approved")):
            newest = (await _mine(c, token))["data"][0]
            assert newest["title"].endswith(words)
            assert newest["link_path"] == f"/rrfs/{rid}"
            assert newest["is_read"] is False


async def test_mark_one_read_only_your_own():
    async with _client() as c:
        await _notify(await _user_id(c, CTX["hm"]), "only for hm")
        before = await _mine(c, CTX["hm"])
        nid = before["data"][0]["notification_id"]

        assert (await c.post(f"{LIST}/{nid}/read", headers=_h(CTX["bu"]))).status_code == 404
        assert (await _mine(c, CTX["hm"]))["meta"]["unread"] == before["meta"]["unread"]

        assert (await c.post(f"{LIST}/{nid}/read", headers=_h(CTX["hm"]))).status_code == 200
        after = await _mine(c, CTX["hm"])
        assert after["data"][0]["is_read"] is True
        assert after["meta"]["unread"] == before["meta"]["unread"] - 1


async def test_mark_all_read_leaves_newer_ones_and_other_people():
    async with _client() as c:
        hm, bu = await _user_id(c, CTX["hm"]), await _user_id(c, CTX["bu"])
        await _notify(bu, "for the head")
        await _notify(hm, "on screen")
        on_screen = (await _mine(c, CTX["hm"]))["data"][0]["notification_id"]
        await _notify(hm, "arrived meanwhile")

        r = await c.post(f"{LIST}/read-all", headers=_h(CTX["hm"]), json={"up_to": on_screen})
        assert r.status_code == 200, r.text
        after = await _mine(c, CTX["hm"])
        assert after["meta"]["unread"] == 1
        assert after["data"][0]["title"] == "arrived meanwhile"
        assert (await _mine(c, CTX["bu"]))["meta"]["unread"] >= 1


async def test_very_long_name_does_not_block_the_change():
    async with _client() as c:
        await _notify(await _user_id(c, CTX["hm"]), "x" * 400)
        assert len((await _mine(c, CTX["hm"]))["data"][0]["title"]) == 160


async def test_panel_is_told_but_not_the_person_who_scheduled():
    async with _client() as c:
        aid = await _app(c, at_offer=False)
        hr, hm = await _user_id(c, CTX["hr"]), await _user_id(c, CTX["hm"])
        r = await c.post("/api/v1/interviews", headers=_h(CTX["hr"]), json={
            "application_id": aid, "round": "R1_TECH", "mode": "VIDEO",
            "scheduled_start": f"{day(5)}T10:00:00Z", "scheduled_end": f"{day(5)}T11:00:00Z",
            "panelists": [{"user_id": hm, "is_lead": True}, {"user_id": hr, "is_lead": False}],
        })
        assert r.status_code in (200, 201), r.text
        link = f"/interviews/{r.json()['data']['interview_id']}"

        told = (await _mine(c, CTX["hm"]))["data"][0]
        assert told["link_path"] == link
        assert told["title"] == "You are interviewing Offer Cand"
        assert told["body"].startswith(f"Round 1, {day(5)}T10:00:00")
        assert link not in [n["link_path"] for n in (await _mine(c, CTX["hr"]))["data"]]


async def test_offer_answer_reaches_the_recruiter_who_sent_it():
    async with _client() as c:
        aid = await _app(c, at_offer=True)
        r = await c.post("/api/v1/offers", headers=_h(CTX["hr"]), json={"application_id": aid, **TERMS})
        assert r.status_code in (200, 201), r.text
        oid = r.json()["data"]["offer_id"]
        assert (await c.post(f"/api/v1/offers/{oid}/generate-letter", headers=_h(CTX["hr"]))).status_code == 200
        r = await c.post(f"/api/v1/offers/{oid}/transition", headers=_h(CTX["hr"]),
                         json={"action": "RELEASE", "comment": "sent"})
        assert r.status_code == 200, r.text
        admin = (await c.post("/api/v1/auth/login", json={"email": "admin@rms.local", "password": "Passw0rd!23"}))
        r = await c.post(f"/api/v1/offers/{oid}/transition", headers=_h(admin.json()["data"]["access_token"]),
                         json={"action": "ACCEPT", "comment": "yes"})
        assert r.status_code == 200, r.text

        for token in (CTX["hr"], CTX["hm"]):
            newest = (await _mine(c, token))["data"][0]
            assert newest["title"] == "Offer accepted by Offer Cand"
            assert newest["link_path"] == f"/offers/{oid}"


async def _apply(c, rid: str) -> str:
    """Sign up on the careers page and apply; returns the link staff should be sent."""
    me = _h((await _signup(c)).json()["data"]["access_token"])
    r = await c.post("/api/v1/careers/apply", headers=me, json={"rrf_id": rid})
    assert r.status_code == 201, r.text
    assert (await _mine(c, me["Authorization"].split()[1]))["data"] == []
    return f"/applications/{r.json()['data']['application_id']}"


async def _links(c, token: str) -> list[str]:
    return [n["link_path"] for n in (await _mine(c, token))["data"]]


async def test_careers_application_alerts_the_manager_and_hr():
    async with _client() as c:
        rid = await _approved_rrf(c, CTX, positions_count=1)
        link = await _apply(c, rid)
        for token in (CTX["hr"], CTX["hm"]):
            newest = (await _mine(c, token))["data"][0]
            assert newest["title"] == "Asha Applicant applied for Offer Test Role"
            assert newest["link_path"] == link
        assert link not in await _links(c, CTX["bu"])


async def test_careers_application_goes_only_to_the_assigned_recruiter():
    async with _client() as c:
        rid = await _approved_rrf(c, CTX, positions_count=1)
        login = await c.post("/api/v1/auth/login", json={"email": "interviewer@rms.local", "password": "Passw0rd!23"})
        rep = login.json()["data"]["access_token"]
        with _db() as cx:
            cx.execute("UPDATE rrf SET hr_rep_user_id = %s WHERE rrf_id = %s", (await _user_id(c, rep), rid))
        link = await _apply(c, rid)
        assert link in await _links(c, rep)
        assert link in await _links(c, CTX["hm"])
        assert link not in await _links(c, CTX["hr"])


async def test_application_added_by_staff_sends_no_new_applicant_alert():
    async with _client() as c:
        link = f"/applications/{await _app(c, at_offer=False)}"
        assert link not in await _links(c, CTX["hm"])
