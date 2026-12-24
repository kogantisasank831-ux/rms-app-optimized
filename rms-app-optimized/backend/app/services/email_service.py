"""email_service: outgoing email over SMTP, so any provider works (settings: SMTP_*, EMAIL_*).

Sending never delays or fails the request that caused it: callers hand over a finished message
after their commit, and it goes out in the background with a few retries. Each result is written
to the audit log as EMAIL_SENT or EMAIL_FAILED.
"""
from __future__ import annotations

import asyncio
import html
import logging
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from fastapi.concurrency import run_in_threadpool

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import audit_service

_log = logging.getLogger("rms.email")
_TIMEOUT_S = 20
_RETRY_DELAYS_S = (2, 10)  # waits before the second and third attempt
_tasks: set[asyncio.Task] = set()  # strong references, so pending sends are not garbage-collected


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    greeting_name: str
    intro: str
    # What the message is about, for the audit log.
    entity_type: str
    entity_id: str
    details: list[tuple[str, str]] = field(default_factory=list)  # (label, value) lines
    button: tuple[str, str] | None = None  # (label, url)
    outro: str | None = None


def one_line(value: str) -> str:
    """Collapse whitespace: a line break inside a mail header is an error."""
    return " ".join(value.split())


def _greeting(mail: Email) -> str:
    return f"Hello {one_line(mail.greeting_name)},"


def _plain_text(mail: Email) -> str:
    text = [_greeting(mail), mail.intro]
    if mail.details:
        text.append("\n".join(f"{label}: {value}" for label, value in mail.details))
    if mail.button:
        text.append(f"{mail.button[0]}: {mail.button[1]}")
    if mail.outro:
        text.append(mail.outro)
    text.append(settings.sender_name)
    return "\n\n".join(text)


def render(mail: Email) -> EmailMessage:
    """Build one message with a plain-text and an HTML version."""
    sender = settings.sender_name
    esc = html.escape
    p = '<p style="margin:0 0 16px">{}</p>'
    body = [p.format(esc(_greeting(mail))), p.format(esc(mail.intro))]
    if mail.details:
        rows = "".join(
            f'<tr><td style="padding:4px 16px 4px 0;color:#5b6b7c;vertical-align:top">{esc(label)}</td>'
            f'<td style="padding:4px 0">{_value_html(value)}</td></tr>'
            for label, value in mail.details
        )
        body.append(f'<table role="presentation" style="margin:0 0 16px;border-collapse:collapse">{rows}</table>')
    if mail.button:
        label, url = mail.button
        body.append(
            f'<p style="margin:0 0 16px"><a href="{esc(url)}" style="display:inline-block;padding:10px 18px;'
            f'background:#0b62a8;color:#ffffff;border-radius:6px;text-decoration:none">{esc(label)}</a></p>'
        )
    if mail.outro:
        body.append(p.format(esc(mail.outro)))
    body.append(p.format(esc(sender)))

    msg = EmailMessage()
    msg["Subject"] = one_line(mail.subject)
    msg["From"] = formataddr((sender, settings.EMAIL_FROM))
    msg["To"] = mail.to
    if settings.EMAIL_REPLY_TO:
        msg["Reply-To"] = settings.EMAIL_REPLY_TO
    msg["Date"] = formatdate()
    msg["Message-ID"] = make_msgid(domain=settings.EMAIL_FROM.rpartition("@")[2] or "localhost")
    msg["Auto-Submitted"] = "auto-generated"  # stops out-of-office replies
    msg.set_content(_plain_text(mail))
    msg.add_alternative(
        '<!doctype html><html><body style="margin:0;padding:24px;font-family:Arial,sans-serif;'
        f'font-size:15px;line-height:1.5;color:#1c2733">{"".join(body)}</body></html>',
        subtype="html",
    )
    return msg


def _value_html(value: str) -> str:
    safe = html.escape(value)
    if value.startswith(("https://", "http://")):
        return f'<a href="{safe}" style="color:#0b62a8">{safe}</a>'
    return safe


def _deliver(msg: EmailMessage) -> None:
    """One SMTP conversation (blocking; runs in a worker thread)."""
    context = ssl.create_default_context()
    if settings.SMTP_SECURITY == "ssl":
        client: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.SMTP_HOST, settings.SMTP_PORT, timeout=_TIMEOUT_S, context=context)
    else:
        client = smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=_TIMEOUT_S)
    with client:
        if settings.SMTP_SECURITY == "starttls":
            client.starttls(context=context)
        if settings.SMTP_USERNAME:
            client.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
        client.send_message(msg)


def _is_temporary(exc: Exception) -> bool:
    """Worth retrying: network trouble and 4xx replies. A wrong password or address is not."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return all(400 <= code < 500 for code, _ in exc.recipients.values())
    if isinstance(exc, smtplib.SMTPResponseException):
        return 400 <= exc.smtp_code < 500
    if isinstance(exc, smtplib.SMTPServerDisconnected):
        return True
    if isinstance(exc, (smtplib.SMTPException, ssl.SSLCertVerificationError)):
        return False
    return isinstance(exc, OSError)


async def _send(mail: Email) -> None:
    error: Exception | None = None
    try:
        msg = render(mail)
        for delay in (*_RETRY_DELAYS_S, None):
            try:
                await run_in_threadpool(_deliver, msg)
                error = None
                break
            except Exception as exc:  # noqa: BLE001 (reported below)
                error = exc
                if delay is None or not _is_temporary(exc):
                    break
                await asyncio.sleep(delay)
    except Exception as exc:  # noqa: BLE001 (e.g. an address that cannot be put in a header)
        error = exc

    if error is not None:
        _log.error("Email '%s' to %s failed: %s", mail.subject, mail.to, error)
    try:
        async with SessionLocal() as db:
            await audit_service.record(
                db, entity_type=mail.entity_type, entity_id=mail.entity_id,
                action="EMAIL_FAILED" if error is not None else "EMAIL_SENT",
                after_state={"to": mail.to, "subject": mail.subject,
                             **({"error": str(error)[:300]} if error is not None else {})},
            )
            await db.commit()
    except Exception:  # noqa: BLE001
        _log.exception("Could not record the result of email '%s'", mail.subject)


def send_soon(mail: Email) -> None:
    """Queue one message. Call it after the commit, so nobody is told about a change that failed."""
    if not settings.email_enabled:
        if settings.is_local:
            # Lets a developer follow reset links without a mail server. Never outside dev/test:
            # the text may contain a password reset link.
            _log.warning("Email is not set up (SMTP_HOST, EMAIL_FROM). Would have sent to %s:\n%s\n\n%s",
                         mail.to, mail.subject, _plain_text(mail))
        else:
            _log.warning("Email is not set up (SMTP_HOST, EMAIL_FROM); not sent: '%s'", mail.subject)
        return
    task = asyncio.create_task(_send(mail))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def drain(timeout: float = 8) -> None:
    """Let messages being sent finish before the process stops (Docker allows 10 seconds)."""
    if _tasks:
        await asyncio.wait(set(_tasks), timeout=timeout)
