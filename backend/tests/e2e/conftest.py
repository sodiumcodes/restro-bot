"""Fixtures for end-to-end integration and conversation testing."""
from decimal import Decimal
import os
from urllib.parse import urlparse
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.database.connection import get_db, engine
from app.database.models import Cafe, MenuItem
from app.core.rate_limit import chat_limiter, session_limiter

TestSession = sessionmaker(bind=engine)


def _require_test_db() -> None:
    """Skip e2e tests unless TEST_DATABASE_URL is set and targets a *_test database."""
    test_db_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not test_db_url:
        pytest.skip("TEST_DATABASE_URL is not set; skipping e2e tests to protect the real database.")
    db_name = urlparse(test_db_url).path.lstrip("/")
    if not db_name.endswith("_test"):
        pytest.skip(f"TEST_DATABASE_URL database '{db_name}' must end with '_test'; skipping e2e tests.")


@pytest.fixture(scope="session")
def setup_test_db():
    _require_test_db()
    # Verify vector extension exists on test database
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector;"))
        conn.commit()

@pytest.fixture
def db_session(setup_test_db):
    _require_test_db()
    # Reset all tables between tests to ensure test isolation
    with engine.connect() as conn:
        conn.execute(text("TRUNCATE TABLE chat_messages, order_idempotency, order_items, orders, carts, menu_embeddings, menu_items, sessions, staff_users, cafes, llm_fallback_log CASCADE;"))
        conn.commit()
    session = TestSession()
    session.add(Cafe(cafe_id="CAFE001", name="Test Cafe", tagline="All-day test cafe", cuisine="Global"))
    session.flush()
    # Seed fixed known menu for deterministic assertions
    items = [
        MenuItem(id=1, cafe_id="CAFE001", name="Margherita Pizza", description="Classic cheese pizza", price=Decimal("250.00"), diet_label="veg", category="Pizza", allergens=[], is_available=True, content_hash="h1"),
        MenuItem(id=2, cafe_id="CAFE001", name="Paneer Tikka", description="Spiced cottage cheese skewers", price=Decimal("220.00"), diet_label="veg", category="Starters", allergens=["dairy"], is_available=True, content_hash="h2"),
        MenuItem(id=3, cafe_id="CAFE001", name="Chicken Biryani", description="Aromatic spiced rice with chicken", price=Decimal("300.00"), diet_label="non_veg", category="Mains", allergens=[], is_available=True, content_hash="h3"),
        MenuItem(id=4, cafe_id="CAFE001", name="Brownie", description="Warm chocolate brownie with walnuts", price=Decimal("150.00"), diet_label="veg", category="Dessert", allergens=["nuts"], is_available=True, content_hash="h4"),
        MenuItem(id=5, cafe_id="CAFE001", name="Cold Coffee", description="Chilled brewed coffee with milk", price=Decimal("120.00"), diet_label="veg", category="Beverages", allergens=["milk"], is_available=False, content_hash="h5"),
    ]
    session.add_all(items)
    session.commit()
    yield session
    session.close()

@pytest.fixture
def client(db_session):
    # Clear in-memory rate limit windows between tests
    chat_limiter.requests.clear()
    session_limiter.requests.clear()
    # Override database dependency with isolated test session
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
