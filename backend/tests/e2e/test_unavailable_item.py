"""End-to-end: an item that sells out while it is already in a cart."""
import pytest

from app.database.models import MenuItem

pytestmark = pytest.mark.e2e


def test_sold_out_item_is_shown_removable_and_stops_blocking_the_order(client, db_session):
    sid = client.post("/api/v1/sessions", json={"cafe_id": "CAFE001"}).json()["session_id"]
    client.post(f"/api/v1/cart/{sid}/items", json={"item_id": 1, "quantity": 1, "expected_version": 1})
    client.post(f"/api/v1/cart/{sid}/items", json={"item_id": 2, "quantity": 2, "expected_version": 2})

    db_session.get(MenuItem, 1).is_available = False
    db_session.commit()

    cart = client.get(f"/api/v1/cart/{sid}").json()
    assert [l["item_id"] for l in cart["lines"]] == [2]
    assert cart["unavailable_lines"] == [{"item_id": 1, "name": "Margherita Pizza"}]
    assert float(cart["total"]) == 440.0

    payload = {"session_id": sid, "order_type": "dine_in", "table_number": "5", "cart_version": cart["version"]}
    headers = {"Idempotency-Key": "sold-out-key"}
    blocked = client.post("/api/v1/orders", json=payload, headers=headers)
    assert blocked.status_code == 409
    detail = blocked.json()["detail"]
    assert detail["code"] == "item_unavailable"
    assert "Margherita Pizza" in detail["message"]
    assert detail["unavailable_items"] == [{"item_id": 1, "name": "Margherita Pizza"}]
    assert detail["cart"] == cart

    removed = client.delete(f"/api/v1/cart/{sid}/items/1?expected_version={cart['version']}").json()
    assert removed["unavailable_lines"] == []

    # The failed attempt recorded nothing, so the same key can be used for the retry.
    placed = client.post("/api/v1/orders", json={**payload, "cart_version": removed["version"]}, headers=headers)
    assert placed.status_code == 201
    assert [i["item_name"] for i in placed.json()["items"]] == ["Paneer Tikka"]
