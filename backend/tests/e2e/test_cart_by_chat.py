"""End-to-end: chat changes the real cart and never places an order. LLM is faked."""
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from app.database.models import Cafe, MenuItem, Order
from app.llm.graph import build_graph
from app.llm.models import CartAction, UserInputAnalysis
from app.main import app

pytestmark = pytest.mark.e2e


def test_cart_actions_by_chat(client, db_session):
    db_session.add(Cafe(cafe_id="CAFE002", name="Other Cafe"))
    db_session.flush()
    db_session.add(MenuItem(id=20, cafe_id="CAFE002", name="Secret Waffle", description="x", price=1, content_hash="x"))
    db_session.commit()
    turn = {}
    llm = SimpleNamespace(with_structured_output=lambda s: SimpleNamespace(invoke=lambda m: turn["analysis"]))
    sid = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"}).json()["session_id"]
    app.state.graph = build_graph(llm, lambda *a, **k: [])

    def say(message, *actions):
        turn["analysis"] = UserInputAnalysis(intent="cart_action", cart_actions=[CartAction(**a) for a in actions])
        response = client.post("/api/v1/chat", json={"session_id": sid, "message": message})
        assert response.status_code == 200, response.text
        return response.json()

    body = say("two brownies please", {"action": "add", "dish": "brownie", "quantity": 2, "note": "warm"})
    line = body["cart"]["lines"][0]
    assert (line["name"], line["quantity"], line["special_request"]) == ("Brownie", 2, "warm")

    assert "couldn't find" in say("add the waffle", {"action": "add", "dish": "Secret Waffle"})["response"]
    assert "isn't available" in say("cold coffee", {"action": "add", "dish": "Cold Coffee"})["response"]

    body = say("make it 3", {"action": "set_quantity", "dish": "Brownie", "quantity": 3})
    assert body["cart"]["lines"][0]["quantity"] == 3

    body = say("yes, confirm and place my order", {"action": "review"})
    assert "Confirm" in body["response"] and "₹450" in body["response"]
    assert db_session.scalar(select(func.count()).select_from(Order)) == 0

    assert say("remove it", {"action": "remove", "dish": "Brownie"})["cart"]["lines"] == []
