"""Offline stand-in for the Claude SDK client, used when no ANTHROPIC_API_KEY is set.

Only the network call is replaced: prompt building, JSON parsing, schema validation and the
ai_agent_runs log all run for real. Set ANTHROPIC_API_KEY to run the same tests against Claude.
"""
from __future__ import annotations

import json
import re
from types import SimpleNamespace

_UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _screening(user: str) -> dict:
    return {"match_score": 78, "experience_fit": "MEETS", "recommendation": "SHORTLIST",
            "strengths": ["AWS"], "rationale": "Meets the essential skills."}


def _matching(user: str) -> dict:
    ids = dict.fromkeys(_UUID.findall(user))
    return {"ranked": [{"candidate_id": i, "score": 80, "reason": "Good overlap"} for i in ids]}


def _jd(user: str) -> dict:
    return {"jd_markdown": "# Role\n\nWhat you will do.", "seo_title": "Role", "keywords": ["aws"]}


def _scheduling(user: str) -> dict:
    return {"proposals": [], "no_slot_found": True}


def _feedback(user: str) -> dict:
    return {"executive_summary": "Solid round.", "final_recommendation_echo": "PROCEED"}


def _questions(user: str) -> dict:
    return {"questions": [{"category": "technical", "question": "How do you size a pool?"}], "summary": "ok"}


# matched against the start of each agent's system prompt
_REPLIES = (
    ("resume screening", _screening),
    ("matching", _matching),
    ("scheduling", _scheduling),
    ("feedback", _feedback),
    ("question", _questions),
    ("job description", _jd),
    ("test fixture", lambda user: {"ping": "pong", "n": 42}),
)


class FakeAsyncAnthropic:
    def __init__(self, **_: object) -> None:
        self.messages = SimpleNamespace(create=self._create)

    async def close(self) -> None:
        pass

    async def _create(self, *, system: str, messages: list[dict], **_: object) -> SimpleNamespace:
        head = system[:160].lower()
        for needle, reply in _REPLIES:
            if needle in head:
                body = json.dumps(reply(messages[0]["content"]))
                return SimpleNamespace(
                    content=[SimpleNamespace(type="text", text=body)],
                    usage=SimpleNamespace(input_tokens=10, output_tokens=10),
                )
        raise AssertionError(f"no fake reply for system prompt: {head!r}")
