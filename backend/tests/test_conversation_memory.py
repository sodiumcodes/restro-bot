"""Follow-ups see recent history and the last suggested dishes. LLM is faked."""
from types import SimpleNamespace

from langchain_core.messages import AIMessage, HumanMessage

from app.core.config import settings
from app.llm.graph import build_graph
from app.llm.models import ChatReply, UserInputAnalysis

MENU = [
    {"name": "Walnut Brownie", "price": "150.00", "allergens": ["tree nuts"], "is_available": True},
    {"name": "Cheesecake", "price": "220.00", "allergens": ["milk"], "is_available": True},
    {"name": "Cookie", "price": "60.00", "allergens": None, "is_available": True},
]
SHOWN = [{"id": 1, "name": "Walnut Brownie"}, {"id": 2, "name": "Cheesecake"}]


class _Bot:
    def __init__(self, found=SHOWN):
        self.analyses = []
        self.input_calls = []
        self.reply_calls = []
        self.searches = []
        self.found = found
        self.graph = build_graph(self, self._retrieve)

    def with_structured_output(self, schema):
        if schema is ChatReply:
            return SimpleNamespace(invoke=self._reply)
        return SimpleNamespace(invoke=self._analyse)

    def _analyse(self, messages):
        self.input_calls.append(messages)
        return self.analyses.pop(0)

    def _reply(self, messages):
        self.reply_calls.append(messages)
        return ChatReply(reply="Here you go!")

    def _retrieve(self, dietary, status, allergens, query, **kwargs):
        self.searches.append({"query": query, "dietary": dietary, **kwargs})
        return [dict(i) for i in self.found]

    def ask(self, query, *extra_calls, **analysis):
        self.analyses = [UserInputAnalysis(**{"intent": "recommendation", **analysis}), *extra_calls]
        return self.graph.invoke(
            {"user_query": query, "messages": [HumanMessage(content=query)], "cafe_menu": MENU,
             "retrieved_items": [], "cafe_id": "CAFE001"},
            config={"configurable": {"thread_id": "t"}},
        )


def _texts(messages):
    return [m.content for m in messages]


def test_both_model_calls_receive_recent_history():
    bot = _Bot()
    bot.ask("show me desserts")
    bot.ask("anything with coffee?")
    for call in (bot.input_calls[-1], bot.reply_calls[-1]):
        assert "show me desserts" in _texts(call) and "Here you go!" in _texts(call)
        assert any(isinstance(m, AIMessage) for m in call)
    assert _texts(bot.input_calls[-1])[-1] == "anything with coffee?"
    assert _texts(bot.input_calls[-1]).count("anything with coffee?") == 1


def test_history_is_limited(monkeypatch):
    monkeypatch.setattr(settings, "CHAT_HISTORY_LIMIT", 2)
    bot = _Bot()
    for query in ("first", "second", "third"):
        bot.ask(query)
    assert "first" not in _texts(bot.input_calls[-1]) and "second" in _texts(bot.input_calls[-1])
    monkeypatch.setattr(settings, "CHAT_HISTORY_LIMIT", 0)
    bot.ask("fourth")
    assert len(bot.input_calls[-1]) == 2


def test_the_last_suggestions_are_numbered_for_the_model():
    bot = _Bot()
    assert bot.ask("show me desserts")["last_suggested"] == SHOWN
    bot.ask("is the second one nutty?", asks_allergens=True, asked_dishes=["Cheesecake"])
    system = bot.input_calls[-1][0].content
    assert "1. Walnut Brownie\n2. Cheesecake" in system
    # A turn that suggests nothing keeps the list.
    assert bot.ask("how much is it?", asks_price=True, asked_dishes=["Cheesecake"])["last_suggested"] == SHOWN


def test_a_follow_up_is_searched_as_a_complete_request():
    bot = _Bot()
    bot.ask("hi", search_query="ignored without history")
    assert bot.searches[-1]["query"] == "hi"
    bot.ask("yes", search_query="desserts")
    assert bot.searches[-1]["query"] == "desserts"
    bot.ask("pizza")
    assert bot.searches[-1]["query"] == "pizza"


def test_cheaper_limits_the_price_below_the_cheapest_suggestion():
    bot = _Bot()
    bot.ask("show me desserts")
    assert "max_price" not in bot.searches[-1]
    # Even if the model also calls it a price question, it is a search.
    bot.ask("something cheaper", wants_cheaper=True, asks_price=True, asked_dishes=[],
            intent="general_question", search_query="desserts")
    assert str(bot.searches[-1]["max_price"]) == "150.00"
    assert "cheaper" in bot.reply_calls[-1][-1].content
    bot.ask("pizza")
    assert "max_price" not in bot.searches[-1]


def test_cheaper_than_a_named_dish_uses_its_price():
    bot = _Bot()
    bot.ask("show me desserts")
    bot.ask("cheaper than the second one", wants_cheaper=True, asked_dishes=["Cheesecake"])
    assert str(bot.searches[-1]["max_price"]) == "220.00"


def test_nothing_cheaper_is_said_by_the_backend():
    bot = _Bot()
    bot.ask("show me desserts")
    bot.found = []
    replies = len(bot.reply_calls)
    result = bot.ask("cheaper?", wants_cheaper=True)
    assert "couldn't find anything cheaper" in result["response"]
    assert len(bot.reply_calls) == replies
    assert result["last_suggested"] == SHOWN


def test_preferences_are_taken_from_the_latest_message_only():
    bot = _Bot()
    veg = {"intent": "preference_only", "dietary_preference": "veg"}
    bot.ask("I'm vegetarian", **veg)
    anything = {"intent": "preference_only", "dietary_preference": "no-preference"}
    bot.ask("actually anything is fine", UserInputAnalysis(**anything), **anything)
    # The model repeats an old preference from history; checking the message alone rejects it.
    result = bot.ask("something to drink", UserInputAnalysis(intent="recommendation"),
                     dietary_preference="veg", allergy_status="has_allergies", allergens=["nuts"])
    assert result["dietary_preference"] == "no-preference" and not result["allergens"]
    check = bot.input_calls[-1]
    assert len(check) == 2 and check[-1].content == "something to drink"


def test_a_new_allergy_in_a_later_message_is_kept():
    bot = _Bot()
    bot.ask("show me desserts")
    found = {"intent": "preference_only", "allergy_status": "has_allergies", "allergens": ["nuts"]}
    result = bot.ask("I'm allergic to nuts", UserInputAnalysis(**found), **found)
    assert result["allergens"] == ["nuts"]
