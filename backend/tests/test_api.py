import os
import sqlite3
import tempfile

import pytest

_tmp = tempfile.mkdtemp()
os.environ.update(DATA_DIR=_tmp, ADMIN_USERNAME="root", ADMIN_PASSWORD="correct-horse-battery",
                  SESSION_SECRET="s" * 40, WORKER_ENABLED="false", AGENT_TOKEN="t" * 40, COOKIE_SECURE="false", ALLOWED_HOSTS="testserver,localhost")

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

H = {"X-Requested-With": "OpenXPanel"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def login(client, user="root", pw="correct-horse-battery"):
    return client.post("/api/login", json={"username": user, "password": pw}, headers=H)


@pytest.fixture(scope="module")
def admin(client):
    assert login(client).status_code == 200
    return client


def test_unauthenticated_blocked(client):
    c = TestClient(app)
    assert c.get("/api/vpn/users").status_code == 401
    assert c.get("/api/health").status_code == 200


def test_csrf_header_required(client):
    r = TestClient(app).post("/api/login", json={"username": "root", "password": "x"})
    assert r.status_code == 403


def test_login_cookie_roundtrip_over_http_and_https():
    # Exercise the actual browser cookie path, not only the scheme helper.
    from app import config
    previous_cookie_setting = config.COOKIE_SECURE
    config.COOKIE_SECURE = True
    try:
        with TestClient(app, base_url="https://testserver") as secure_client:
            response = login(secure_client)
            assert response.status_code == 200
            cookie = response.headers.get("set-cookie", "").lower()
            assert "ox_session=" in cookie and "; secure" in cookie and "httponly" in cookie
            assert secure_client.get("/api/me").status_code == 200
            logout = secure_client.post("/api/logout", headers=H)
            assert logout.status_code == 200
            assert "ox_session" in logout.headers.get("set-cookie", "").lower()
            assert secure_client.get("/api/me").status_code == 401

        with TestClient(app, base_url="http://testserver") as http_client:
            response = login(http_client)
            assert response.status_code == 200
            cookie = response.headers.get("set-cookie", "").lower()
            assert "ox_session=" in cookie and "; secure" not in cookie and "httponly" in cookie
            assert http_client.get("/api/me").status_code == 200
    finally:
        config.COOKIE_SECURE = previous_cookie_setting

def test_bad_login_and_audit(client):
    r = login(TestClient(app), pw="wrong-password-123")
    assert r.status_code == 401



# ---------------------------------------------------------------- VPN
class FakeAgent:
    """Stands in for the host agent so the panel logic can be tested without OpenVPN."""
    def __init__(self):
        self.clients, self.disabled, self.revoked, self.calls = set(), set(), set(), []
        self.totals, self.online, self.management, self.down, self.fail_create = {}, [], True, False, False

    def call(self, method, path, body=None, raw=False, timeout=60):
        from app.agent_client import AgentError
        self.calls.append((method, path))
        if self.down:
            raise AgentError("ارتباط با agent روی سرور برقرار نیست", 503)
        parts = path.strip("/").split("/")
        if path == "/status":
            return {"management": self.management, "online": self.online, "totals": self.totals}
        if path == "/health":
            return {"ok": True, "version": "1.0.0"}
        if method == "POST" and path == "/clients":
            if self.fail_create:
                raise AgentError("ساخت گواهی ناموفق", 502)
            self.clients.add(body["name"]); return {"ok": True}
        name = parts[1]
        if method == "GET" and parts[2:] == ["ovpn"]:
            return "client\n<ca>\nCA\n</ca>\n"
        if method == "POST" and parts[2:] == ["disable"]:
            self.disabled.add(name); return {"ok": True}
        if method == "POST" and parts[2:] == ["enable"]:
            self.disabled.discard(name); return {"ok": True}
        if method == "POST" and parts[2:] == ["kill"]:
            return {"ok": True, "killed": any(c["name"] == name for c in self.online)}
        if method == "DELETE":
            self.revoked.add(name); self.clients.discard(name); return {"ok": True}
        raise AssertionError(path)


FAKE = FakeAgent()


@pytest.fixture(scope="module", autouse=True)
def _fake_agent():
    from app import agent_client
    real = agent_client.call
    agent_client.call = FAKE.call
    yield
    agent_client.call = real


GB = 1024 ** 3


def uid_of(c, name):
    return next(u["id"] for u in c.get("/api/vpn/users?page_size=100").json()["items"] if u["username"] == name)


def test_vpn_create_validation_and_rollback(admin):
    for bad in ("", "bad name", "../etc", "server", "é", "a" * 33):
        assert admin.post("/api/vpn/users", json={"username": bad, "volume_gb": 1, "duration_days": 1}, headers=H).status_code == 422, bad
    assert admin.post("/api/vpn/users", json={"username": "x1", "volume_gb": -1, "duration_days": 1}, headers=H).status_code == 422
    FAKE.fail_create = True
    assert admin.post("/api/vpn/users", json={"username": "ghost1", "volume_gb": 1, "duration_days": 1}, headers=H).status_code == 502
    FAKE.fail_create = False
    assert admin.get("/api/vpn/users?q=ghost1").json()["total"] == 0  # rolled back, name is free again
    r = admin.post("/api/vpn/users", json={"username": "ali", "volume_gb": 2, "duration_days": 30, "note": "=cmd|' /C calc'!A0"}, headers=H)
    assert r.status_code == 201 and "ali" in FAKE.clients
    assert admin.post("/api/vpn/users", json={"username": "ALI", "volume_gb": 1, "duration_days": 1}, headers=H).status_code == 409
    u = admin.get(f"/api/vpn/users/{r.json()['id']}").json()
    assert u["status"] == "active" and u["volume_bytes"] == 2 * GB and u["expires_at"] and u["remaining_bytes"] == 2 * GB
    unl = admin.post("/api/vpn/users", json={"username": "unlimited1", "volume_gb": 0, "duration_days": 0}, headers=H).json()["id"]
    u = admin.get(f"/api/vpn/users/{unl}").json()
    assert u["expires_at"] is None and u["volume_bytes"] == 0 and u["remaining_bytes"] is None


def test_vpn_agent_down_returns_clear_error(admin):
    FAKE.down = True
    assert admin.post("/api/vpn/users", json={"username": "nope1", "volume_gb": 1, "duration_days": 1}, headers=H).status_code == 503
    assert admin.get("/api/vpn/users?q=nope1").json()["total"] == 0
    from app import worker
    worker.sync_once()  # must not raise
    assert worker.STATE["reachable"] is False
    assert admin.get("/api/vpn/agent").json()["reachable"] is False
    FAKE.down = False


def test_vpn_usage_accounting_and_volume_block(admin):
    from app import worker
    uid = uid_of(admin, "ali")
    FAKE.totals = {"ali": {"rx": 1 * GB // 2, "tx": GB // 2}}
    FAKE.online = [{"name": "ali", "real_address": "5.6.7.8:4000", "virtual_address": "10.8.0.2", "rx": 10, "tx": 20, "connected_at": 1}]
    worker.sync_once()
    u = admin.get(f"/api/vpn/users/{uid}").json()
    assert u["used_bytes"] == GB and u["online"] and u["online_ip"] == "5.6.7.8" and u["last_ip"] == "5.6.7.8"
    assert admin.get("/api/vpn/online").json()["items"][0]["username"] == "ali"
    worker.sync_once()  # no new traffic -> no double counting
    assert admin.get(f"/api/vpn/users/{uid}").json()["used_bytes"] == GB
    FAKE.totals = {"ali": {"rx": GB, "tx": GB}}  # +1 GB -> 2 GB used = whole volume
    worker.sync_once()
    u = admin.get(f"/api/vpn/users/{uid}").json()
    assert u["used_bytes"] == 2 * GB and u["status"] == "volume" and "ali" in FAKE.disabled
    # agent counter reset (host state lost): new total smaller than before is added as fresh traffic
    FAKE.totals = {"ali": {"rx": 100, "tx": 50}}
    worker.sync_once()
    assert admin.get(f"/api/vpn/users/{uid}").json()["used_bytes"] == 2 * GB + 150
    assert admin.get("/api/vpn/users?status=volume").json()["total"] == 1
    assert admin.get("/api/vpn/users?status=active").json()["items"][0]["username"] != "ali"


def test_vpn_renew_reenables(admin):
    from app import worker
    uid = uid_of(admin, "ali")
    assert admin.post(f"/api/vpn/users/{uid}/renew", json={"volume_gb": 5, "duration_days": 30, "reset_usage": True}, headers=H).status_code == 200
    u = admin.get(f"/api/vpn/users/{uid}").json()
    assert u["status"] == "active" and u["used_bytes"] == 0 and u["volume_bytes"] == 5 * GB
    assert "ali" not in FAKE.disabled  # renew pushed enable to the host immediately
    assert admin.post(f"/api/vpn/users/{uid}/renew", json={"volume_gb": 5, "duration_days": 0, "reset_usage": False}, headers=H).status_code == 200


def test_vpn_expiry_block_and_edit(admin):
    from app import worker
    uid = uid_of(admin, "unlimited1")
    assert admin.put(f"/api/vpn/users/{uid}", json={"expires_at": "2020-01-01"}, headers=H).status_code == 200
    assert admin.get(f"/api/vpn/users/{uid}").json()["status"] == "expired"  # visible immediately
    worker.sync_once()
    assert "unlimited1" in FAKE.disabled
    assert admin.get("/api/vpn/users?status=expired").json()["total"] == 1
    assert admin.put(f"/api/vpn/users/{uid}", json={"expires_at": "2099-01-01", "note": "ok"}, headers=H).status_code == 200
    worker.sync_once()
    assert "unlimited1" not in FAKE.disabled and admin.get(f"/api/vpn/users/{uid}").json()["status"] == "active"
    assert admin.put(f"/api/vpn/users/{uid}", json={"expires_at": "31/12/2030"}, headers=H).status_code == 422


def test_vpn_toggle_kick_reset(admin):
    from app import worker
    uid = uid_of(admin, "unlimited1")
    assert admin.post(f"/api/vpn/users/{uid}/toggle", json={"enabled": False}, headers=H).status_code == 200
    assert "unlimited1" in FAKE.disabled and admin.get(f"/api/vpn/users/{uid}").json()["status"] == "disabled"
    assert admin.post(f"/api/vpn/users/{uid}/toggle", json={"enabled": True}, headers=H).status_code == 200
    assert "unlimited1" not in FAKE.disabled
    assert admin.post(f"/api/vpn/users/{uid}/kick", headers=H).json()["ok"] is True
    assert admin.post(f"/api/vpn/users/{uid}/reset-usage", headers=H).status_code == 200


def test_vpn_config_download_and_csv(admin):
    uid = uid_of(admin, "ali")
    r = admin.get(f"/api/vpn/users/{uid}/config")
    assert r.status_code == 200 and "<ca>" in r.text and 'filename="ali.ovpn"' in r.headers["content-disposition"]
    assert TestClient(app).get(f"/api/vpn/users/{uid}/config").status_code == 401
    csv = admin.get("/api/vpn/users?format=csv")
    assert csv.status_code == 200 and "ali" in csv.text and "'=cmd" in csv.text  # formula injection neutralised


def test_vpn_dashboard_is_real_data(admin):
    d = admin.get("/api/dashboard").json()
    assert d["users"]["total"] >= 2 and d["users"]["online"] == 1
    assert d["traffic"]["today"] > 0 and len(d["daily"]) == 30 and d["server"]["memory_total_gb"] > 0


def test_vpn_delete_revokes_and_name_not_reusable(admin):
    uid = uid_of(admin, "unlimited1")
    assert admin.delete(f"/api/vpn/users/{uid}", headers=H).status_code == 200
    assert "unlimited1" in FAKE.revoked
    assert admin.get(f"/api/vpn/users/{uid}").status_code == 404
    assert admin.get("/api/vpn/users?q=unlimited1").json()["total"] == 0
    assert admin.post("/api/vpn/users", json={"username": "unlimited1", "volume_gb": 1, "duration_days": 1}, headers=H).status_code == 409


def test_admin_management_and_last_admin_guard(admin):
    me = admin.get("/api/me").json()
    assert me["role"] == "admin"
    # cannot demote/delete the only admin (self)
    assert admin.put(f"/api/admins/{me['id']}", json={"role": "operator", "is_active": True}, headers=H).status_code == 409
    assert admin.delete(f"/api/admins/{me['id']}", headers=H).status_code == 409
    assert admin.post("/api/admins", json={"username": "op1", "password": "short", "role": "operator"}, headers=H).status_code == 422
    assert admin.post("/api/admins", json={"username": "bad name!", "password": "a-long-password-1", "role": "operator"}, headers=H).status_code == 422
    r = admin.post("/api/admins", json={"username": "op1", "display_name": "اپراتور", "password": "operator-pass-123", "role": "operator"}, headers=H)
    assert r.status_code == 201
    op_id = r.json()["id"]
    assert admin.post("/api/admins", json={"username": "OP1", "password": "operator-pass-123", "role": "operator"}, headers=H).status_code == 409

    op = TestClient(app)
    assert login(op, "op1", "operator-pass-123").status_code == 200
    # role-based access
    assert op.get("/api/admins").status_code == 403
    assert op.put("/api/settings", json={"panel_name": "Hack"}, headers=H).status_code == 403
    assert op.get("/api/vpn/users").status_code == 200
    uid = op.get("/api/vpn/users").json()["items"][0]["id"]
    assert op.delete(f"/api/vpn/users/{uid}", headers=H).status_code == 403
    assert op.post("/api/vpn/users", json={"username": "by-operator", "volume_gb": 1, "duration_days": 5}, headers=H).status_code == 201
    acts = op.get("/api/activity").json()["items"]
    assert acts and all(a["username"].lower() == "op1" for a in acts)  # operators only see their own

    # second admin lets us demote first? promote op1 then guard works for either
    assert admin.put(f"/api/admins/{op_id}", json={"role": "admin", "is_active": True}, headers=H).status_code == 200
    # deactivating kills sessions
    assert admin.put(f"/api/admins/{op_id}", json={"role": "admin", "is_active": False}, headers=H).status_code == 200
    assert op.get("/api/vpn/users").status_code == 401
    assert login(TestClient(app), "op1", "operator-pass-123").status_code == 401
    # reactivate as operator and reset password
    assert admin.put(f"/api/admins/{op_id}", json={"role": "operator", "is_active": True}, headers=H).status_code == 200
    assert admin.post(f"/api/admins/{op_id}/password", json={"new_password": "brand-new-pass-456"}, headers=H).status_code == 200
    assert login(TestClient(app), "op1", "operator-pass-123").status_code == 401
    assert login(TestClient(app), "op1", "brand-new-pass-456").status_code == 200
    assert admin.delete(f"/api/admins/{op_id}", headers=H).status_code == 200


def test_own_password_change(client):
    c = TestClient(app)
    login(c)
    assert c.post("/api/me/password", json={"current_password": "nope", "new_password": "another-long-pass-1"}, headers=H).status_code == 403
    assert c.post("/api/me/password", json={"current_password": "correct-horse-battery", "new_password": "root"}, headers=H).status_code == 422
    assert c.post("/api/me/password", json={"current_password": "correct-horse-battery", "new_password": "another-long-pass-1"}, headers=H).status_code == 200
    assert c.get("/api/me").status_code == 200  # current session survives
    assert login(TestClient(app)).status_code == 401
    assert login(TestClient(app), pw="another-long-pass-1").status_code == 200


def test_settings(admin):
    # fixture 'admin' client's session was closed by password change? log in fresh
    c = TestClient(app)
    assert login(c, pw="another-long-pass-1").status_code == 200
    assert c.put("/api/settings", json={"timezone": "Asia/Tehran", "accent_color": "#ff0000", "panel_name": "پنل من"}, headers=H).status_code == 200
    assert c.put("/api/settings", json={"timezone": "Mars/Base"}, headers=H).status_code == 422
    assert c.put("/api/settings", json={"accent_color": "red"}, headers=H).status_code == 422
    assert c.put("/api/settings", json={"logo": "data:image/png;base64,AAAA"}, headers=H).status_code == 422  # not a PNG
    png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
    assert c.put("/api/settings", json={"logo": png}, headers=H).status_code == 200
    s = c.get("/api/settings").json()
    assert s["timezone"] == "Asia/Tehran" and s["panel_name"] == "پنل من" and s["backend_version"]
    assert TestClient(app).get("/api/branding").json()["accent_color"] == "#ff0000"


def test_lockout_per_username(client):
    c = TestClient(app)
    for _ in range(8):
        login(c, "ghost", "whatever-pass-1")
    assert login(c, "ghost", "whatever-pass-1").status_code == 429


def test_audit_log_has_no_secrets(client):
    db = sqlite3.connect(os.path.join(_tmp, "openx.db"))
    text = " ".join(r[0] for r in db.execute("SELECT detail FROM activity"))
    for secret in ("correct-horse-battery", "another-long-pass-1", "operator-pass-123", "brand-new-pass-456"):
        assert secret not in text
    actions = {r[0] for r in db.execute("SELECT action FROM activity")}
    assert {"login_success", "login_failed", "vpn_user_created", "vpn_user_renewed", "vpn_user_deleted", "vpn_auto_blocked", "vpn_config_downloaded", "admin_created", "settings_updated"} <= actions


def test_migration_from_old_v02_database():
    """An existing 0.2.0 database (sessions/activity/settings only) upgrades without losing rows, and is backed up."""
    import importlib
    d = tempfile.mkdtemp()
    old = sqlite3.connect(os.path.join(d, "openx.db"))
    old.executescript("""CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires_at INTEGER NOT NULL);
        CREATE TABLE activity (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL, username TEXT, action TEXT NOT NULL, detail TEXT NOT NULL);
        CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO settings VALUES('panel_name','نام قدیمی'); INSERT INTO settings VALUES('timezone','Europe/Amsterdam');
        INSERT INTO activity(created_at,username,action,detail) VALUES('2026-01-01T00:00:00+00:00','admin','login_success','old');""")
    old.commit(); old.close()
    from app import config, db as dbmod
    saved = (config.DATA_DIR, config.DB_PATH, config.BACKUP_DIR)
    try:
        config.DATA_DIR, config.DB_PATH, config.BACKUP_DIR = __import__("pathlib").Path(d), __import__("pathlib").Path(d) / "openx.db", __import__("pathlib").Path(d) / "backups"
        assert dbmod.migrate() == ["001_baseline", "002_business_core", "003_vpn", "004_multi_server", "005_backpack_fleet", "006_backpack_pairs", "007_remote_vpn_nodes", "008_vpn_server_soft_delete", "009_tunnel_endpoint"]
        assert dbmod.migrate() == []  # idempotent
        conn = sqlite3.connect(config.DB_PATH)
        assert conn.execute("SELECT detail FROM activity").fetchone()[0] == "old"
        assert dict(conn.execute("SELECT key,value FROM settings").fetchall())["panel_name"] == "نام قدیمی"
        assert conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='orders'").fetchone()[0] == 1
        assert len(list(config.BACKUP_DIR.glob("openx-before-001-*.db"))) == 1
    finally:
        config.DATA_DIR, config.DB_PATH, config.BACKUP_DIR = saved


def test_upgrade_from_v1_database_keeps_business_tables():
    """A v1.0.0 database (migrations 001+002, with a customer row) upgrades to the VPN schema without losing anything."""
    import pathlib
    from app import config, db as dbmod
    d = pathlib.Path(tempfile.mkdtemp())
    conn = sqlite3.connect(d / "openx.db")
    conn.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)")
    for name in ("001_baseline", "002_business_core"):
        conn.executescript((config.MIGRATIONS_DIR / f"{name}.sql").read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations VALUES(?, 'x')", (name,))
    conn.execute("INSERT INTO customers(name,created_at,updated_at) VALUES('قدیمی','x','x')")
    conn.commit(); conn.close()
    saved = (config.DATA_DIR, config.DB_PATH, config.BACKUP_DIR)
    try:
        config.DATA_DIR, config.DB_PATH, config.BACKUP_DIR = d, d / "openx.db", d / "backups"
        assert dbmod.migrate() == ["003_vpn", "004_multi_server", "005_backpack_fleet", "006_backpack_pairs", "007_remote_vpn_nodes", "008_vpn_server_soft_delete", "009_tunnel_endpoint"]
        c2 = sqlite3.connect(config.DB_PATH)
        assert c2.execute("SELECT name FROM customers").fetchone()[0] == "قدیمی"
        assert c2.execute("SELECT COUNT(*) FROM vpn_users").fetchone()[0] == 0
        assert len(list(config.BACKUP_DIR.glob("openx-before-003-*.db"))) == 1
    finally:
        config.DATA_DIR, config.DB_PATH, config.BACKUP_DIR = saved
