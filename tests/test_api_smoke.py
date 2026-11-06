"""Flask app wiring tests that run without Oracle: routes, auth guard, CSRF, static files."""
import pytest

from app import create_app


@pytest.fixture()
def client():
    app = create_app(start_scheduler=False)
    app.config["TESTING"] = True
    return app.test_client()


def test_login_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and b"Administrator sign in" in r.data
    assert r.headers["X-Frame-Options"] == "DENY"


def test_protected_api_requires_login(client):
    r = client.get("/api/dashboard/summary")
    assert r.status_code == 401
    assert r.get_json()["error"]["code"] == "UNAUTHENTICATED"


def test_post_without_csrf_is_rejected(client):
    r = client.post("/api/auth/login", json={"username": "x", "password": "y"})
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "CSRF_FAILED"


def test_csrf_endpoint_and_unknown_api(client):
    assert client.get("/api/auth/csrf").get_json()["data"]["csrf_token"]
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404 and r.get_json()["success"] is False


def test_path_traversal_blocked(client):
    assert client.get("/../config.py").status_code == 404
    assert client.get("/..%2Fconfig.py").status_code == 404


def test_all_pages_exist(client):
    for page in ["dashboard", "explorer", "backups", "timeline", "recovery-preview", "assistant", "anomalies",
                 "audit", "settings", "dataset-management"]:
        r = client.get(f"/{page}.html")
        assert r.status_code == 200, page
