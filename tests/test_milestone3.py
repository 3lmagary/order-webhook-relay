import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import engine
from app.main import app
from app.models import User, WebhookOrder

client = TestClient(app)
TEST_USERS = ["m3_ahmed", "m3_sara"]


def _delete_test_users() -> None:
    with Session(engine) as db:
        db.execute(delete(User).where(User.username.in_(TEST_USERS)))
        db.commit()


@pytest.fixture(autouse=True)
def cleanup_test_users():
    _delete_test_users()
    yield
    _delete_test_users()


def _register_and_login(username: str) -> str:
    reg = client.post(
        "/register",
        json={"username": username, "password": "Secret123!"},
    )
    assert reg.status_code == 201
    login = client.post(
        "/login",
        json={"username": username, "password": "Secret123!"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def test_create_store_returns_one_time_api_key_and_requires_jwt():
    unauth = client.post("/stores", json={"name": "No Auth Store"})
    assert unauth.status_code == 401

    token = _register_and_login("m3_ahmed")
    res = client.post(
        "/stores",
        json={"name": "Ahmed Shop"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert res.status_code == 201
    data = res.json()
    assert "id" in data
    assert data["name"] == "Ahmed Shop"
    assert data["api_key"].startswith("whk_")
    assert "api_key_hash" not in data


def test_webhook_rejects_missing_or_invalid_api_key():
    no_key = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "SHP-1",
            "customer_name": "Ali",
            "amount": 100.0,
        },
        headers={"Idempotency-Key": "ord-1"},
    )
    assert no_key.status_code == 401

    bad_key = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "SHP-1",
            "customer_name": "Ali",
            "amount": 100.0,
        },
        headers={
            "X-API-Key": "whk_fake_key",
            "Idempotency-Key": "ord-1",
        },
    )
    assert bad_key.status_code == 401


def test_webhook_creates_order_and_deduplicates_retry():
    token = _register_and_login("m3_ahmed")
    store_res = client.post(
        "/stores",
        json={"name": "Ahmed Shop"},
        headers={"Authorization": f"Bearer {token}"},
    )
    store_id = store_res.json()["id"]
    api_key = store_res.json()["api_key"]

    missing_idem = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "SHP-100",
            "customer_name": "Mona",
            "amount": 250.0,
        },
        headers={"X-API-Key": api_key},
    )
    assert missing_idem.status_code == 400

    first = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "SHP-100",
            "customer_name": "Mona",
            "amount": 250.0,
        },
        headers={
            "X-API-Key": api_key,
            "Idempotency-Key": "ord-100",
        },
    )
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["duplicate"] is False
    assert first_data["status"] == "received"
    assert first_data["store_id"] == store_id

    retry = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "SHP-100",
            "customer_name": "Mona",
            "amount": 250.0,
        },
        headers={
            "X-API-Key": api_key,
            "Idempotency-Key": "ord-100",
        },
    )
    assert retry.status_code == 200
    retry_data = retry.json()
    assert retry_data["duplicate"] is True
    assert retry_data["id"] == first_data["id"]

    with Session(engine) as db:
        rows = db.scalars(
            select(WebhookOrder).where(WebhookOrder.store_id == store_id)
        ).all()
        assert len(rows) == 1


def test_webhook_allows_same_idempotency_key_for_different_stores():
    token_a = _register_and_login("m3_ahmed")
    token_b = _register_and_login("m3_sara")

    key_a = client.post(
        "/stores",
        json={"name": "Ahmed Store"},
        headers={"Authorization": f"Bearer {token_a}"},
    ).json()["api_key"]

    key_b = client.post(
        "/stores",
        json={"name": "Sara Store"},
        headers={"Authorization": f"Bearer {token_b}"},
    ).json()["api_key"]

    res_a = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "EXT-1",
            "customer_name": "Ali",
            "amount": 100.0,
        },
        headers={
            "X-API-Key": key_a,
            "Idempotency-Key": "shared-key-1",
        },
    )
    res_b = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": "EXT-1",
            "customer_name": "Hassan",
            "amount": 300.0,
        },
        headers={
            "X-API-Key": key_b,
            "Idempotency-Key": "shared-key-1",
        },
    )
    assert res_a.status_code == 201
    assert res_b.status_code == 201
    assert res_a.json()["duplicate"] is False
    assert res_b.json()["duplicate"] is False
    assert res_a.json()["id"] != res_b.json()["id"]
    assert res_a.json()["store_id"] != res_b.json()["store_id"]
