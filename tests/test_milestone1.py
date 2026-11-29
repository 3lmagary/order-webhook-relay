import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import engine
from app.main import app
from app.models import Store, User, WebhookOrder


def test_health_endpoint():
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"


def test_idempotency_unique_per_store():
    with Session(engine) as db:
        db.execute(delete(User).where(User.username.in_(["m1_ahmed", "m1_sara"])))
        db.commit()

        try:
            user_a = User(username="m1_ahmed", password_hash="hash_a")
            user_b = User(username="m1_sara", password_hash="hash_b")
            db.add_all([user_a, user_b])
            db.commit()

            store_a = Store(
                owner_id=user_a.id,
                name="Ahmed Store",
                api_key_hash="key_hash_a",
            )
            store_b = Store(
                owner_id=user_b.id,
                name="Sara Store",
                api_key_hash="key_hash_b",
            )
            db.add_all([store_a, store_b])
            db.commit()

            first_order = WebhookOrder(
                store_id=store_a.id,
                idempotency_key="order-100",
                external_order_id="EXT-100",
                customer_name="Ali",
                amount=150.0,
                raw_payload='{"order": 100}',
            )
            db.add(first_order)
            db.commit()

            duplicate_order = WebhookOrder(
                store_id=store_a.id,
                idempotency_key="order-100",
                external_order_id="EXT-200",
                customer_name="Ali",
                amount=150.0,
                raw_payload='{"order": 100}',
            )
            db.add(duplicate_order)
            with pytest.raises(IntegrityError):
                db.commit()
            db.rollback()

            other_store_order = WebhookOrder(
                store_id=store_b.id,
                idempotency_key="order-100",
                external_order_id="EXT-SARA-1",
                customer_name="Ali",
                amount=150.0,
                raw_payload='{"order": 100}',
            )
            db.add(other_store_order)
            db.commit()
            assert other_store_order.id is not None

        finally:
            db.rollback()
            db.execute(delete(User).where(User.username.in_(["m1_ahmed", "m1_sara"])))
            db.commit()
