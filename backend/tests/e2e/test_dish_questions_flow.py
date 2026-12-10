"""End-to-end: a price and allergen question is answered from this cafe's menu. LLM is faked."""
from types import SimpleNamespace

import pytest

from app.database.models import Cafe, MenuItem
from app.llm.graph import build_graph
from app.llm.models import UserInputAnalysis
from app.main import app

pytestmark = pytest.mark.e2e


def test_price_and_allergens_come_from_the_sessions_cafe(client, db_session):
    db_session.add(Cafe(cafe_id="CAFE002", name="Other Cafe"))
    db_session.flush()
    db_session.add(MenuItem(id=20, cafe_id="CAFE002", name="Secret Brownie", description="x", price=999, content_hash="x"))
    db_session.commit()
    analysis = UserInputAnalysis(intent="menu_question", asks_price=True, asks_allergens=True, asked_dishes=["brownie"])
    llm = SimpleNamespace(with_structured_output=lambda schema: SimpleNamespace(invoke=lambda messages: analysis))
    sid = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"}).json()["session_id"]
    app.state.graph = build_graph(llm, lambda *a, **k: [])

    reply = client.post("/api/v1/chat", json={"session_id": sid, "message": "how much is the brownie?"}).json()["response"]

    assert reply == "Brownie is ₹150. Brownie lists these allergens: nuts."
