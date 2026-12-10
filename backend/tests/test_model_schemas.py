"""Models often send null for fields they have nothing for; the provider rejects it unless the schema allows it."""
import pytest

from app.llm.models import CartAction, ChatReply, UserInputAnalysis

REQUIRED = {UserInputAnalysis: {"intent": "cart_action"}, CartAction: {"action": "review"}, ChatReply: {"reply": "Hi"}}


@pytest.mark.parametrize("model", list(REQUIRED))
def test_every_optional_field_accepts_null_and_falls_back_to_its_default(model):
    schema = model.model_json_schema()
    optional = set(schema["properties"]) - set(schema.get("required", []))
    for name in optional:
        assert {"type": "null"} in schema["properties"][name].get("anyOf", []), name

    filled = model(**REQUIRED[model], **{name: None for name in optional})
    assert filled == model(**REQUIRED[model])


def test_the_reply_that_failed_in_the_app_is_accepted():
    analysis = UserInputAnalysis(
        intent="cart_action", cart_actions=[{"action": "set_quantity", "dish": "Paneer Tikka", "quantity": 2}],
        asked_dishes=None, asked_allergens=None,
    )
    assert analysis.asked_dishes == [] and analysis.cart_actions[0].quantity == 2
