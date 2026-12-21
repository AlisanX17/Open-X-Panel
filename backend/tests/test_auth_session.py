import pytest
from fastapi.testclient import TestClient

from test_api import H, app
from app import backpack_client, config
from app.db import now_iso, tx
from app.security import hash_password, limiter

CREDS = {"username": "session-tester", "password": "session-test-password-42"}


@pytest.fixture(autouse=True)
def own_admin():
    with TestClient(app):
        with tx() as db:
            db.execute(
                "INSERT OR IGNORE INTO admins(username,display_name,password_hash,role,is_active,created_at,password_changed_at) "
                "VALUES(?,?,?,'admin',1,?,?)",
                (CREDS["username"], "t", hash_password(CREDS["password"]), now_iso(), now_iso()),
            )


@pytest.fixture
def auto(monkeypatch):
    monkeypatch.setattr(config, "COOKIE_SECURE", "auto")
    limiter._attempts.clear()


@pytest.mark.parametrize("scheme,secure", [("http", False), ("https", True)])
def test_session_survives_and_logout_clears(auto, scheme, secure):
    with TestClient(app, base_url=f"{scheme}://testserver") as c:
        r = c.post("/api/login", json=CREDS, headers={**H, "X-Forwarded-Proto": scheme})
        assert r.status_code == 200
        assert ("secure" in r.headers["set-cookie"].lower()) is secure
        assert c.get("/api/me").status_code == 200
        assert c.get("/api/me").status_code == 200
        assert c.post("/api/logout", headers=H).status_code == 200
        assert c.get("/api/me").status_code == 401


def test_forced_secure_cookie_on_http_fails_loudly(monkeypatch):
    monkeypatch.setattr(config, "COOKIE_SECURE", "true")
    with TestClient(app) as c:
        r = c.post("/api/login", json=CREDS, headers={**H, "X-Forwarded-Proto": "http"})
        assert r.status_code == 400 and "COOKIE_SECURE" in r.json()["detail"]


def test_one_client_cannot_lock_out_another_ip(auto):
    with TestClient(app) as c:
        for i in range(10):
            c.post("/api/login", json={"username": f"x{i}", "password": "bad"}, headers={**H, "X-Real-IP": "203.0.113.5"})
        assert c.post("/api/login", json=CREDS, headers={**H, "X-Real-IP": "203.0.113.5"}).status_code == 429
        assert c.post("/api/login", json=CREDS, headers={**H, "X-Real-IP": "198.51.100.7"}).status_code == 200


@pytest.mark.parametrize("method,expected", [("GET", 5), ("POST", 1), ("DELETE", 1)])
def test_agent_rpc_retries_only_reads(monkeypatch, method, expected):
    calls = []

    async def fail(*a, **k):
        calls.append(1)
        raise backpack_client.BackpackError("down")

    async def no_sleep(_):
        pass

    monkeypatch.setattr(backpack_client, "_run_remote", fail)
    monkeypatch.setattr(backpack_client.asyncio, "sleep", no_sleep)
    with pytest.raises(backpack_client.BackpackError):
        backpack_client.run_agent_rpc_sync(1, method, "/clients")
    assert len(calls) == expected
