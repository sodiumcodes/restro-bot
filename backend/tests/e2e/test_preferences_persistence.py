"""End-to-end: preferences are stored per session and cleared by retention. LLM is faked."""
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis
from app.main import app
from app.services import retention_service

pytestmark = pytest.mark.e2e


class _LLM:
    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=lambda messages: ChatReply(reply="Sure thing!"))
        return SimpleNamespace(invoke=self._analyse)

    def _analyse(self, messages):
        if "allergic" in messages[-1].content:
            return UserInputAnalysis(intent="recommendation", allergy_status="has_allergies", allergens=["peanuts"])
        return UserInputAnalysis(intent="recommendation")


def test_preferences_persist_per_session_and_expire(client, db_session):
    seen = []

    def retrieve(dietary, allergy_status, allergens, query, cafe_id):
        seen.append(list(allergens))
        return []

    def say(session_id, message):
        assert client.post("/api/v1/chat", json={"session_id": session_id, "message": message}).status_code == 200

    def stored(session_id):
        db_session.expire_all()
        return db_session.execute(
            text("SELECT preferences FROM sessions WHERE id = :id"), {"id": session_id}).scalar_one()

    allergic, other = (client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"}).json()["session_id"]
                       for _ in range(2))
    app.state.graph = build_graph(_LLM(), retrieve)
    say(allergic, "I am allergic to peanuts")

    app.state.graph = build_graph(_LLM(), retrieve)  # restart
    say(allergic, "suggest something")
    assert seen[-1] == ["peanuts"]
    say(other, "suggest something")
    assert seen[-1] == [] and stored(other)["allergens"] == []

    db_session.execute(text("UPDATE sessions SET last_active = now() - interval '60 days' WHERE id = :id"),
                       {"id": allergic})
    db_session.commit()
    assert retention_service.cleanup_retention(db_session, days=30)["preferences_cleared"] == 1
    assert stored(allergic) is None and stored(other) is not None
