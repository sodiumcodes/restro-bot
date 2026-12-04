"""Concurrency and idempotency end-to-end tests."""
import threading
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.database.models import Cart, ChatSession, Order
from app.services import order_service
from tests.e2e.conftest import TestSession

pytestmark = pytest.mark.e2e

def test_concurrent_cart_updates_same_version(client):
    # Setup session and add initial item to reach version 2
    sid = client.post("/api/v1/sessions").json()["session_id"]
    client.post(f"/api/v1/cart/{sid}/items", json={"item_id": 1, "quantity": 1, "expected_version": 1})

    # First update with version 2 succeeds and increments version to 3
    res1 = client.patch(f"/api/v1/cart/{sid}", json={"item_id": 1, "quantity": 2, "expected_version": 2})
    assert res1.status_code == 200
    assert res1.json()["version"] == 3

    # Stale second update with old version 2 is rejected with 409
    res2 = client.patch(f"/api/v1/cart/{sid}", json={"item_id": 1, "quantity": 3, "expected_version": 2})
    assert res2.status_code == 409
    assert res2.json()["detail"]["version"] == 3

def test_idempotent_order_confirmation(client):
    # Setup cart with 1 item
    sid = client.post("/api/v1/sessions").json()["session_id"]
    client.post(f"/api/v1/cart/{sid}/items", json={"item_id": 1, "quantity": 1, "expected_version": 1})

    payload = {"session_id": sid, "order_type": "dine_in", "table_number": "5", "cart_version": 2}
    headers = {"Idempotency-Key": "test-key-100"}

    # Initial order placement succeeds
    res1 = client.post("/api/v1/orders", json=payload, headers=headers)
    assert res1.status_code == 201
    order_id = res1.json()["order_id"]

    # Replaying same request with same key returns original order without duplicate
    res2 = client.post("/api/v1/orders", json=payload, headers=headers)
    assert res2.status_code == 201
    assert res2.json()["order_id"] == order_id

    # Reusing same key with different payload is rejected with 409
    conflict_payload = {**payload, "table_number": "99"}
    res3 = client.post("/api/v1/orders", json=conflict_payload, headers=headers)
    assert res3.status_code == 409

    # Confirming a completed session under a new key is rejected with 409
    res4 = client.post("/api/v1/orders", json=payload, headers={"Idempotency-Key": "test-key-200"})
    assert res4.status_code == 409


def _confirm_in_parallel(monkeypatch, db, keys):
    """Run one confirm per key at the same time, each on its own database session."""
    session_id = uuid4()
    db.add(ChatSession(id=session_id, cafe_id="CAFE001"))
    db.flush()
    db.add(Cart(session_id=session_id, state={"lines": [{"item_id": 1, "quantity": 1}]}, version=2))
    db.commit()

    # Hold each request just before it writes, so unlocked requests are guaranteed to overlap.
    # A correctly locked second request never gets here, and the barrier times out.
    barrier = threading.Barrier(len(keys))

    def token_after_barrier(*_args):
        try:
            barrier.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return uuid4().hex

    monkeypatch.setattr(order_service.secrets, "token_urlsafe", token_after_barrier)

    def confirm(key):
        with TestSession() as own_db:
            try:
                return order_service.create_order(own_db, session_id, "dine_in", 2, "5", None, key).order_id
            except Exception as exc:
                return exc

    with ThreadPoolExecutor(max_workers=len(keys)) as pool:
        results = list(pool.map(confirm, keys))

    with TestSession() as check_db:
        orders = check_db.scalars(select(Order).where(Order.session_id == session_id)).all()
    return results, orders


def test_parallel_confirms_with_different_keys_place_one_order(monkeypatch, db_session):
    results, orders = _confirm_in_parallel(monkeypatch, db_session, ["key-a", "key-b"])

    assert len(orders) == 1
    assert orders[0].id in results
    assert any(isinstance(r, order_service.OrderSessionClosedError) for r in results)


def test_parallel_confirms_with_same_key_return_the_same_order(monkeypatch, db_session):
    results, orders = _confirm_in_parallel(monkeypatch, db_session, ["key-same", "key-same"])

    assert len(orders) == 1
    assert results == [orders[0].id, orders[0].id]
