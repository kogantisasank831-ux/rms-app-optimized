"""candidate_email_service: what candidates are told about their interviews and offers.

Each function builds one message inside the caller's transaction (it may read the database); the
caller passes it to email_service.send_soon after committing. The comments staff type when they
cancel, move or withdraw something are internal and are never included.
"""
from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.application import Application
from app.models.interview import Interview
from app.models.offer import Offer
from app.repositories import user_repo
from app.services.email_service import Email, one_line

_ROUND = {"R1_TECH": "Technical Round 1", "R2_TECH": "Technical Round 2", "MANAGEMENT": "Management Round"}
_MODE = {"VIDEO": "Video call", "IN_PERSON": "In person", "TELEPHONIC": "Phone call"}


def _when(start: datetime.datetime, end: datetime.datetime) -> str:
    """e.g. Monday 5 January 2026, 10:00 to 11:00 (Asia/Kolkata)"""
    zone = ZoneInfo(settings.EMAIL_TIMEZONE)
    s, e = start.astimezone(zone), end.astimezone(zone)
    until = f"{e:%H:%M}" if s.date() == e.date() else f"{e:%A} {e.day} {e:%B %Y}, {e:%H:%M}"
    return f"{s:%A} {s.day} {s:%B %Y}, {s:%H:%M} to {until} ({settings.EMAIL_TIMEZONE})"


async def _portal_button(db: AsyncSession, app: Application, label: str) -> tuple[str, str] | None:
    """Candidates added by HR have no portal account, so a sign-in link would be a dead end."""
    account = await user_repo.get_by_email(db, app.candidate.email)
    if account is None or not account.is_active or account.role_code != "CANDIDATE":
        return None
    return label, f"{settings.app_url}/careers/dashboard"


async def interview(
    db: AsyncSession, app: Application, iv: Interview, change: str,
    previous: tuple[datetime.datetime, datetime.datetime] | None = None,
) -> Email:
    """`change` is SCHEDULED, RESCHEDULED (with the `previous` start and end) or CANCELLED."""
    title = one_line(app.rrf.position_title)
    details = [("Round", _ROUND.get(iv.round, iv.round))]
    when = _when(iv.scheduled_start, iv.scheduled_end)
    if change == "CANCELLED":
        subject = f"Interview cancelled: {title}"
        intro = f"Your interview for the {title} role has been cancelled. You do not need to attend."
        details.append(("Was planned for", when))
        outro = "The recruitment team will contact you about any next steps."
    else:
        if change == "RESCHEDULED":
            subject = f"Interview moved to a new time: {title}"
            intro = f"Your interview for the {title} role has a new time."
            details.append(("New time", when))
            if previous:
                details.append(("Previous time", _when(*previous)))
        else:
            subject = f"Interview scheduled: {title}"
            intro = f"Your interview for the {title} role has been scheduled."
            details.append(("When", when))
        details.append(("Format", _MODE.get(iv.mode, iv.mode)))
        if iv.meeting_link:
            details.append(("Join link", iv.meeting_link))
        if iv.location:
            details.append(("Location", one_line(iv.location)))
        outro = "If you cannot make this time, please let the recruitment team know as soon as possible."
    return Email(
        to=app.candidate.email, greeting_name=app.candidate.full_name, subject=subject, intro=intro,
        details=details, button=await _portal_button(db, app, "View your application"), outro=outro,
        entity_type="INTERVIEW", entity_id=str(iv.interview_id),
    )


async def offer(db: AsyncSession, app: Application, off: Offer, action: str) -> Email:
    """`action` is RELEASE or WITHDRAW. Pay is left out: email is not private enough for it."""
    title = one_line(off.designation)
    name = off.candidate_name or app.candidate.full_name
    if action == "WITHDRAW":
        return Email(
            to=app.candidate.email, greeting_name=name,
            subject=f"Update on your offer: {title}",
            intro=f"Your offer for the {title} role ({off.offer_code}) has been withdrawn and can no longer be accepted.",
            outro="The recruitment team can answer any questions you have.",
            entity_type="OFFER", entity_id=str(off.offer_id),
        )
    button = await _portal_button(db, app, "View and respond to your offer")
    details = [("Offer reference", off.offer_code), ("Work location", one_line(off.work_location)),
               ("Joining date", _date(off.joining_date))]
    if off.valid_until:
        details.append(("Please respond by", _date(off.valid_until)))
    return Email(
        to=app.candidate.email, greeting_name=name,
        subject=f"You have an offer: {title}",
        intro=f"Congratulations! We are pleased to offer you the {title} role.",
        details=details, button=button,
        outro=("Sign in to read your offer letter, then accept or decline it there." if button
               else "The recruitment team will send you the offer letter and explain how to respond."),
        entity_type="OFFER", entity_id=str(off.offer_id),
    )


def _date(d: datetime.date) -> str:
    return f"{d.day} {d:%B %Y}"
