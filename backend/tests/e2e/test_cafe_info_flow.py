"""End-to-end: a question about the cafe is answered from the session's own cafe. LLM is faked."""
from types import SimpleNamespace

import pytest

from app.database.models import Cafe
from app.llm.graph import build_graph
from app.llm.models import UserInputAnalysis
from app.main import app

pytestmark = pytest.mark.e2e


def test_details_come_from_the_sessions_cafe(client, db_session):
    db_session.get(Cafe, "CAFE001").info = {"wifi": False, "parking": "Basement parking"}
    db_session.add(Cafe(cafe_id="CAFE002", name="Other Cafe", info={"wifi": True, "parking": "Valet only"}))
    db_session.commit()
    analysis = UserInputAnalysis(intent="general_question", cafe_topics=["wifi", "parking", "opening_hours"])
    llm = SimpleNamespace(with_structured_output=lambda schema: SimpleNamespace(invoke=lambda messages: analysis))
    sid = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"}).json()["session_id"]
    app.state.graph = build_graph(llm, lambda *a, **k: [])

    reply = client.post("/api/v1/chat", json={"session_id": sid, "message": "wifi, parking, timings?"}).json()["response"]

    assert reply.startswith("No") and "Basement parking" in reply and "Valet" not in reply
    assert "opening hours" in reply and "ask our staff" in reply
