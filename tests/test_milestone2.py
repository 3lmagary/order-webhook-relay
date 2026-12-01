from wsgiref import headers

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.database import engine
from app.main import app
from app.models import User

client = TestClient(app)
TEST_USERS = ["m2_alice", "m2_ghost"]


def _delete_test_users() -> None:
    with Session(engine) as db:
        db.execute(delete(User).where(User.username.in_(TEST_USERS)))
        db.commit()


@pytest.fixture(autouse=True)
def cleanup_test_users():
    _delete_test_users()
    yield
    _delete_test_users()


def test_register_creates_user_hides_password_and_blocks_duplicate():
    response = client.post(
        "/register",
        json={"username": "m2_alice", "password": "Secret123!"},
    )
    assert response.status_code == 201
    data = response.json()
    assert "id" in data
    assert data["username"] == "m2_alice"
    assert "password_hash" not in data
    assert "password" not in data

    duplicate = client.post(
        "/register",
        json={"username": "m2_alice", "password": "Secret123!"},
    )
    assert duplicate.status_code == 409


def test_login_success_and_prevents_username_enumeration():
    reg = client.post(
        "/register",
        json={"username": "m2_alice", "password": "Secret123!"},
    )
    assert reg.status_code == 201

    wrong_pw = client.post(
        "/login",
        json={"username": "m2_alice", "password": "WrongPassword!"},
    )
    assert wrong_pw.status_code == 401

    unknown_user = client.post(
        "/login",
        json={"username": "m2_ghost", "password": "Secret123!"},
    )
    assert unknown_user.status_code == 401

    # Username Enumeration defense: identical status & message for both
    assert wrong_pw.json()["detail"] == unknown_user.json()["detail"]

    ok_login = client.post(
        "/login",
        json={"username": "m2_alice", "password": "Secret123!"},
    )
    assert ok_login.status_code == 200
    token_data = ok_login.json()
    assert token_data["token_type"] == "bearer"
    assert token_data["access_token"]


def test_me_returns_current_user_with_valid_token():
    client.post(
        "/register",
        json={"username": "m2_alice", "password": "Secret123!"},
    )
    login_res = client.post(
        "/login",
        json={"username": "m2_alice", "password": "Secret123!"},
    )
    token = login_res.json()["access_token"]

    me_res = client.get(
        "/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_res.status_code == 200
    data = me_res.json()
    assert data["username"] == "m2_alice"
    assert "password_hash" not in data


def test_me_rejects_missing_and_forged_token():
    me_re = client.get(
        "/me",
    )
    assert me_re.status_code == 401
    me_fake_aut = client.get(
        "/me",
        headers={"Authorization": "Bearer fake.jwt.token"},
    )
    assert me_fake_aut.status_code == 401
