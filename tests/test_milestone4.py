import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.database import engine
from app.main import app
from app.models import User

client = TestClient(app)
TEST_USERS = ["m4_ahmed", "m4_sara"]


def _delete_test_users() -> None:
    with Session(engine) as db:
        db.execute(delete(User).where(User.username.in_(TEST_USERS)))
        db.commit()


@pytest.fixture(autouse=True)
def cleanup_test_users():
    _delete_test_users()
    yield
    _delete_test_users()


def _create_user_store_and_order(
    username: str,
    store_name: str,
    idem_key: str,
    ext_id: str,
    customer: str,
    amount: float,
) -> tuple[str, int]:
    reg = client.post("/register", json={"username": username, "password": "Secret123!"})
    assert reg.status_code == 201

    login = client.post("/login", json={"username": username, "password": "Secret123!"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    store_res = client.post(
        "/stores",
        json={"name": store_name},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert store_res.status_code == 201
    api_key = store_res.json()["api_key"]

    order_res = client.post(
        "/webhooks/orders",
        json={
            "external_order_id": ext_id,
            "customer_name": customer,
            "amount": amount,
        },
        headers={
            "X-API-Key": api_key,
            "Idempotency-Key": idem_key,
        },
    )
    assert order_res.status_code == 201
    return token, order_res.json()["id"]


def test_orders_endpoints_require_jwt():
    res_list = client.get("/orders")
    assert res_list.status_code == 401

    res_patch = client.patch("/orders/1/status", json={"status": "processed"})
    assert res_patch.status_code == 401


def test_list_orders_returns_only_current_users_orders():
    ahmed_token, ahmed_order_id = _create_user_store_and_order(
        "m4_ahmed", "Ahmed Shop", "m4-ord-1", "SHP-1", "Ali", 100.0
    )
    sara_token, sara_order_id = _create_user_store_and_order(
        "m4_sara", "Sara Shop", "m4-ord-2", "SHP-2", "Mona", 250.0
    )

    ahmed_list = client.get(
        "/orders",
        headers={"Authorization": f"Bearer {ahmed_token}"},
    )
    assert ahmed_list.status_code == 200
    ahmed_data = ahmed_list.json()
    assert len(ahmed_data) == 1
    assert ahmed_data[0]["id"] == ahmed_order_id
    assert ahmed_data[0]["customer_name"] == "Ali"

    sara_list = client.get(
        "/orders",
        headers={"Authorization": f"Bearer {sara_token}"},
    )
    assert sara_list.status_code == 200
    sara_data = sara_list.json()
    assert len(sara_data) == 1
    assert sara_data[0]["id"] == sara_order_id
    assert sara_data[0]["customer_name"] == "Mona"


def test_update_order_status_allows_owner_and_rejects_invalid_status():
    ahmed_token, ahmed_order_id = _create_user_store_and_order(
        "m4_ahmed", "Ahmed Shop", "m4-ord-3", "SHP-3", "Hassan", 300.0
    )

    ok_res = client.patch(
        f"/orders/{ahmed_order_id}/status",
        json={"status": "processed"},
        headers={"Authorization": f"Bearer {ahmed_token}"},
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["status"] == "processed"

    bad_res = client.patch(
        f"/orders/{ahmed_order_id}/status",
        json={"status": "hacked"},
        headers={"Authorization": f"Bearer {ahmed_token}"},
    )
    assert bad_res.status_code == 422


def test_idor_attack_blocked_when_other_user_updates_order():
    ahmed_token, ahmed_order_id = _create_user_store_and_order(
        "m4_ahmed", "Ahmed Shop", "m4-ord-4", "SHP-4", "Omar", 500.0
    )
    sara_token, _ = _create_user_store_and_order(
        "m4_sara", "Sara Shop", "m4-ord-5", "SHP-5", "Nour", 120.0
    )

    idor_attempt = client.patch(
        f"/orders/{ahmed_order_id}/status",
        json={"status": "failed"},
        headers={"Authorization": f"Bearer {sara_token}"},
    )
    assert idor_attempt.status_code == 404

    ahmed_orders = client.get(
        "/orders",
        headers={"Authorization": f"Bearer {ahmed_token}"},
    ).json()
    assert ahmed_orders[0]["status"] == "received"
