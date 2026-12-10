"""Questions about the cafe itself are answered from its stored details. LLM is faked."""
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from langchain_core.messages import HumanMessage

from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis
from app.services.menu_ingestion import CAFE_INFO_COLUMNS, parse_cafe_workbook

INFO = {
    "opening_hours": "Every day, 8:00 AM to 10:00 PM",
    "wifi": True,
    "parking": "Free two-wheeler parking out front.",
    "restroom": "At the back, past the counter",
    "charging_points": "At the window seats",
    "seating": "Indoor and outdoor tables",
    "payment_methods": "Cash, UPI and cards",
}
DATA_DIR = Path(__file__).resolve().parents[2] / "data"


class _Bot:
    def __init__(self):
        self.analysis = None
        self.reply_calls = 0
        self.graph = build_graph(self, lambda *a, **k: [])

    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=self._reply)
        return SimpleNamespace(invoke=lambda messages: self.analysis)

    def _reply(self, messages):
        self.reply_calls += 1
        return ChatReply(reply="Happy to help!")

    def ask(self, *topics, info=INFO, **analysis):
        self.analysis = UserInputAnalysis(**{"intent": "general_question", "cafe_topics": list(topics), **analysis})
        return self.graph.invoke(
            {"user_query": "q", "messages": [HumanMessage(content="q")], "cafe_menu": [], "retrieved_items": [],
             "cafe_name": "Juniper", "cafe_info": info},
            config={"configurable": {"thread_id": "t"}},
        )["response"]


@pytest.mark.parametrize("topic", [t for t in INFO if t != "wifi"])
def test_a_stored_detail_is_repeated_as_written_without_the_reply_model(topic):
    bot = _Bot()
    reply = bot.ask(topic)
    assert INFO[topic].rstrip(".") in reply and ".." not in reply
    assert bot.reply_calls == 0


def test_wifi_is_a_yes_or_no_from_the_stored_value():
    assert _Bot().ask("wifi").startswith("Yes")
    assert _Bot().ask("wifi", info={"wifi": False}).startswith("No")


def test_the_wifi_password_is_always_left_to_staff():
    reply = _Bot().ask("wifi_password")
    assert "ask our staff" in reply and "password" in reply
    both = _Bot().ask("wifi", "wifi_password")
    assert both.startswith("Yes") and "ask our staff" in both


def test_no_password_is_offered_where_there_is_no_wifi():
    reply = _Bot().ask("wifi_password", info={"wifi": False})
    assert reply.startswith("No") and "password" not in reply


@pytest.mark.parametrize("topic", [*INFO, "wifi_password"])
def test_a_missing_detail_is_referred_to_staff(topic):
    reply = _Bot().ask(topic, info={})
    assert "ask our staff" in reply and not reply.startswith(("Yes", "No,"))


def test_several_topics_are_answered_together_and_do_not_carry_over():
    bot = _Bot()
    reply = bot.ask("opening_hours", "parking")
    assert "8:00 AM" in reply and "two-wheeler" in reply
    assert bot.ask(intent="recommendation") == "Happy to help!"


def _workbook(path: Path, cafe: dict) -> Path:
    row = {"cafe_id": "CAFE001", "cafe_name": "Juniper", "tagline": "", "cuisine": "", "location": "", **cafe}
    menu = {"cafe_id": "CAFE001", "cafe_name": "Juniper", "name": "Idli", "description": "Steamed idli",
            "price": 80, "category": "Tiffin", "allergens": None, "is_available": True, "url": None}
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        pd.DataFrame([row]).to_excel(writer, sheet_name="Cafe", index=False)
        pd.DataFrame([menu]).to_excel(writer, sheet_name="Menu", index=False)
    return path


def test_cafe_details_are_read_from_the_cafe_sheet(tmp_path: Path):
    cafe, _, _ = parse_cafe_workbook(_workbook(tmp_path / "a.xlsx", {"wifi": "no", "parking": " Street ", "seating": ""}))
    assert cafe["info"] == {"wifi": False, "parking": "Street"}
    cafe, _, _ = parse_cafe_workbook(_workbook(tmp_path / "b.xlsx", {"wifi": True}))
    assert cafe["info"] == {"wifi": True}


def test_a_workbook_without_cafe_details_still_loads(tmp_path: Path):
    cafe, items, _ = parse_cafe_workbook(_workbook(tmp_path / "a.xlsx", {}))
    assert cafe["info"] is None and len(items) == 1


def test_an_unreadable_wifi_value_rejects_the_file(tmp_path: Path):
    with pytest.raises(ValueError, match=r"a.xlsx \[Cafe\]: wifi"):
        parse_cafe_workbook(_workbook(tmp_path / "a.xlsx", {"wifi": "sometimes"}))


def test_every_sample_cafe_has_all_details():
    files = [p for p in sorted(DATA_DIR.glob("*.xlsx")) if not p.name.startswith("~$")]
    assert files
    for path in files:
        cafe, _, _ = parse_cafe_workbook(path)
        assert set(cafe["info"] or {}) == set(CAFE_INFO_COLUMNS), path.name
