"""Offer letter rendering: Jinja2 fill of the FIXED template, then WeasyPrint -> PDF.

Risk R3 (LLD): WeasyPrint needs libpango/cairo. If those aren't present (e.g. local Windows dev),
we fall back to storing the rendered HTML so the feature still works; Docker/Linux produces PDF.
"""
from __future__ import annotations

import logging

from jinja2 import Environment

_log = logging.getLogger("rms.pdf")
# Names come from public sign-up. Unescaped, one could add markup that makes the PDF renderer
# read files off this server and embed them in the letter.
_env = Environment(autoescape=True)


def _block_external_resources(url: str, *_args, **_kwargs):
    """The letter template is self-contained, so nothing may be fetched while rendering it."""
    raise ValueError(f"External resource blocked in offer letter: {url[:80]}")


def render_offer_letter(template_html: str, variables: dict) -> tuple[bytes, str, str]:
    """Return (data, content_type, ext). Attempts PDF; falls back to HTML."""
    html = _env.from_string(template_html).render(**variables)
    try:
        from weasyprint import HTML  # heavy import; may raise OSError without system libs

        pdf = HTML(string=html, url_fetcher=_block_external_resources).write_pdf()
        return pdf, "application/pdf", "pdf"
    except Exception as exc:  # noqa: BLE001 — missing system deps -> HTML fallback (R3)
        _log.warning("PDF rendering unavailable, storing the letter as HTML: %s", exc)
        return html.encode("utf-8"), "text/html", "html"
