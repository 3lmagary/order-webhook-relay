from fastapi.testclient import TestClient

from app.main import app


def test_playground_homepage_serves_html():
    client = TestClient(app)
    res = client.get("/")
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert "Order &amp; Webhook Relay" in res.text or "Order & Webhook Relay" in res.text
