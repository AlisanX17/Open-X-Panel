#!/usr/bin/env python3
"""Open X Panel host agent.

A tiny root service that lives on the VPS (NOT inside the panel container) and does only a few
OpenVPN jobs: create / disable / enable / revoke a client, build its .ovpn, disconnect it, and report
who is online with cumulative traffic per client. Python standard library only.

It listens on a Unix socket (never on the network); only the panel container may open it and every
request must carry the shared token. Names are strictly validated; no shell is ever used.
"""
import hmac
import json
import os
import re
import shutil
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler

VERSION = "1.0.0"
OVPN_DIR = os.environ.get("OPENX_OVPN_DIR", "/etc/openvpn/server")
EASYRSA_DIR = os.environ.get("OPENX_EASYRSA_DIR", os.path.join(OVPN_DIR, "easy-rsa"))
STATE_DIR = os.environ.get("OPENX_STATE_DIR", "/var/lib/openx-agent")
SOCKET_PATH = os.environ.get("OPENX_SOCKET", os.path.join(STATE_DIR, "run", "agent.sock"))
TOKEN_FILE = os.environ.get("OPENX_TOKEN_FILE", "/etc/openx-agent/token")
MGMT_HOST = os.environ.get("OPENX_MGMT_HOST", "127.0.0.1")
MGMT_PORT = int(os.environ.get("OPENX_MGMT_PORT", "7505"))
MGMT_PW_FILE = os.environ.get("OPENX_MGMT_PW_FILE", os.path.join(OVPN_DIR, "mgmt.pw"))
SOCKET_UID = int(os.environ.get("OPENX_SOCKET_UID", "10001"))  # uid of the panel container user
POLL_SECONDS = int(os.environ.get("OPENX_POLL_SECONDS", "10"))
CERT_DAYS = os.environ.get("OPENX_CERT_DAYS", "3650")

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$")
RESERVED = {"server", "ca"}
LOCK = threading.Lock()  # one easy-rsa job at a time
USAGE_FILE = os.path.join(STATE_DIR, "usage.json")


class AgentError(Exception):
    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


def log(msg):
    print(f"[openx-agent] {msg}", flush=True)


def check_name(name):
    if not isinstance(name, str) or not NAME_RE.fullmatch(name) or name.lower() in RESERVED:
        raise AgentError("نام کلاینت نامعتبر است (فقط حروف انگلیسی، عدد، - و _؛ حداکثر ۳۲ نویسه)")
    return name


def pki(*parts):
    return os.path.join(EASYRSA_DIR, "pki", *parts)


def client_exists(name):
    return os.path.isfile(pki("issued", name + ".crt"))


def easyrsa(*args):
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "EASYRSA_BATCH": "1", "HOME": "/tmp", "LC_ALL": "C"}
    p = subprocess.run(["./easyrsa", "--batch", *args], cwd=EASYRSA_DIR, env=env, capture_output=True, text=True, timeout=120)
    if p.returncode != 0:
        log("easyrsa failed: " + (p.stderr or p.stdout)[-400:])
        raise AgentError("ساخت یا ابطال گواهی با خطا روبه‌رو شد (جزئیات در لاگ agent)", 500)
    return p.stdout


# ---------------- management interface ----------------
class Mgmt:
    def __init__(self):
        self.s = socket.create_connection((MGMT_HOST, MGMT_PORT), timeout=5)
        self.s.settimeout(5)
        self.buf = b""
        try:
            pw = open(MGMT_PW_FILE).read().strip()
        except OSError:
            pw = ""
        if pw:
            self._read_until(lambda b: b"ENTER PASSWORD" in b)
            self.s.sendall(pw.encode() + b"\n")
            self._read_until(lambda b: b"SUCCESS: password is correct" in b)
            self.buf = b""
        else:
            time.sleep(0.2)

    def _read_until(self, done):
        deadline = time.time() + 6
        while time.time() < deadline:
            if done(self.buf):
                return
            chunk = self.s.recv(65536)
            if not chunk:
                raise AgentError("ارتباط با مدیریت OpenVPN قطع شد", 502)
            self.buf += chunk
        if not done(self.buf):
            raise AgentError("پاسخی از مدیریت OpenVPN نیامد", 502)

    def command(self, cmd, end):
        self.buf = b""
        self.s.sendall(cmd.encode() + b"\n")
        self._read_until(lambda b: end(b.decode("utf-8", "replace")))
        lines = [l for l in self.buf.decode("utf-8", "replace").splitlines() if not l.startswith(">")]
        return lines

    def status(self):
        return self.command("status 3", lambda t: "\nEND" in "\n" + t.replace("\r", ""))

    def kill(self, name):
        lines = self.command("kill " + name, lambda t: "SUCCESS:" in t or "ERROR:" in t)
        return any(l.startswith("SUCCESS") for l in lines)

    def close(self):
        try:
            self.s.sendall(b"quit\n")
        except OSError:
            pass
        self.s.close()


def with_mgmt(fn):
    try:
        m = Mgmt()
    except OSError:
        raise AgentError("رابط مدیریت OpenVPN فعال نیست؛ اسکریپت enable-management.sh را اجرا کنید", 503)
    try:
        return fn(m)
    finally:
        m.close()


def parse_clients(lines):
    """status 3 is tab separated; CLIENT_LIST rows carry cumulative per-session byte counters."""
    out = []
    for l in lines:
        p = l.rstrip("\r").split("\t")
        if p and p[0] == "CLIENT_LIST" and len(p) >= 9:
            try:
                out.append({"name": p[1], "real_address": p[2], "virtual_address": p[3], "rx": int(p[5]), "tx": int(p[6]),
                            "connected_at": int(p[8])})
            except ValueError:
                continue
    return out


# ---------------- usage accounting ----------------
class Usage:
    """Adds up traffic per client across sessions. Polls every few seconds; bytes sent in the last
    seconds before a disconnect can be missed (a few KB to a few MB at most)."""

    def __init__(self):
        self.totals = {}   # name -> {"rx":int,"tx":int}
        self.sessions = {}  # (name, real_address, connected_at) -> (rx, tx)
        self.online = []
        self.mgmt_ok = False
        self.lock = threading.Lock()
        try:
            with open(USAGE_FILE) as f:
                self.totals = json.load(f)
        except (OSError, ValueError):
            pass

    def poll(self):
        try:
            clients = with_mgmt(lambda m: parse_clients(m.status()))
        except AgentError:
            with self.lock:
                self.mgmt_ok, self.online = False, []
            return
        dirty = False
        with self.lock:
            self.mgmt_ok = True
            seen = {}
            for c in clients:
                key = (c["name"], c["real_address"], c["connected_at"])
                prev = self.sessions.get(key, (0, 0))
                drx, dtx = c["rx"] - prev[0], c["tx"] - prev[1]
                if drx < 0 or dtx < 0:
                    drx, dtx = c["rx"], c["tx"]
                if drx or dtx:
                    t = self.totals.setdefault(c["name"], {"rx": 0, "tx": 0})
                    t["rx"] += drx
                    t["tx"] += dtx
                    dirty = True
                seen[key] = (c["rx"], c["tx"])
            self.sessions = seen
            self.online = clients
        if dirty:
            self.save()

    def save(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=STATE_DIR)
        with os.fdopen(fd, "w") as f:
            json.dump(self.totals, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, USAGE_FILE)

    def snapshot(self):
        with self.lock:
            return {"management": self.mgmt_ok, "online": list(self.online),
                    "totals": {k: dict(v) for k, v in self.totals.items()}, "time": int(time.time())}


USAGE = Usage()


def poll_loop():
    while True:
        try:
            USAGE.poll()
        except Exception as exc:  # never die
            log(f"poll error: {exc!r}")
        time.sleep(POLL_SECONDS)


# ---------------- operations ----------------
def ccd_path(name):
    return os.path.join(OVPN_DIR, "ccd", name)


def op_create(name):
    check_name(name)
    with LOCK:
        if client_exists(name) or os.path.exists(pki("reqs", name + ".req")):
            raise AgentError("کلاینتی با این نام قبلاً ساخته شده است", 409)
        easyrsa("--days=" + CERT_DAYS, "build-client-full", name, "nopass")
    return {"ok": True}


def client_profile(common):
    """Force remote/proto/port to match the server.conf of the OpenVPN instance this agent manages."""
    try:
        with open(os.path.join(OVPN_DIR, "server.conf"), encoding="utf-8") as f:
            server = {w[0]: w[1] for w in (line.split() for line in f) if len(w) > 1 and w[0] in ("port", "proto")}
        port = int(server.get("port", "1194"))
    except (OSError, ValueError):
        raise AgentError("خواندن تنظیمات OpenVPN سرور ممکن نیست", 500)
    proto = "tcp-client" if server.get("proto", "udp").startswith("tcp") else "udp"
    lines = common.splitlines()
    host = os.environ.get("OPENX_PUBLIC_IP", "").strip()
    if not host:
        host = next((w[1] for w in (line.split() for line in lines) if len(w) > 1 and w[0] == "remote"), "")
    if not host or not 1 <= port <= 65535:
        raise AgentError("آدرس یا پورت سرور OpenVPN مشخص نیست", 500)
    kept = [line for line in lines if line.split()[:1] not in (["remote"], ["proto"])]
    return "\n".join(kept + [f"proto {proto}", f"remote {host} {port}"])


def op_ovpn(name):
    check_name(name)
    if not client_exists(name):
        raise AgentError("کلاینت پیدا نشد", 404)

    def read(*p):
        with open(os.path.join(*p), encoding="utf-8") as f:
            return f.read()

    def after(text, marker):
        i = text.find(marker)
        return text[i:] if i >= 0 else text

    common = client_profile(read(OVPN_DIR, "client-common.txt"))
    ca = read(pki("ca.crt")).strip()
    cert = after(read(pki("issued", name + ".crt")), "-----BEGIN CERTIFICATE-----").strip()
    key = read(pki("private", name + ".key")).strip()
    tc = after(read(OVPN_DIR, "tc.key"), "-----BEGIN OpenVPN Static key").strip()
    return (f"{common}\n<ca>\n{ca}\n</ca>\n<cert>\n{cert}\n</cert>\n<key>\n{key}\n</key>\n"
            f"<tls-crypt>\n{tc}\n</tls-crypt>\n")


def kill_quiet(name):
    try:
        with_mgmt(lambda m: m.kill(name))
    except AgentError:
        pass


def op_disable(name):
    check_name(name)
    if not client_exists(name):
        raise AgentError("کلاینت پیدا نشد", 404)
    os.makedirs(os.path.join(OVPN_DIR, "ccd"), mode=0o755, exist_ok=True)
    with open(ccd_path(name), "w") as f:
        f.write("disable\n")
    os.chmod(ccd_path(name), 0o644)
    kill_quiet(name)
    return {"ok": True}


def op_enable(name):
    check_name(name)
    if not client_exists(name):
        raise AgentError("کلاینت پیدا نشد", 404)
    try:
        os.remove(ccd_path(name))
    except FileNotFoundError:
        pass
    return {"ok": True}


def op_revoke(name):
    check_name(name)
    with LOCK:
        if client_exists(name):
            easyrsa("revoke", name)
            easyrsa("--days=" + CERT_DAYS, "gen-crl")
            shutil.copyfile(pki("crl.pem"), os.path.join(OVPN_DIR, "crl.pem"))
            os.chmod(os.path.join(OVPN_DIR, "crl.pem"), 0o644)
    try:
        os.remove(ccd_path(name))
    except FileNotFoundError:
        pass
    kill_quiet(name)
    return {"ok": True}


def op_kill(name):
    check_name(name)
    return {"ok": True, "killed": with_mgmt(lambda m: m.kill(name))}


# ---------------- http over unix socket ----------------
TOKEN = ""


class Handler(BaseHTTPRequestHandler):
    server_version = "openx-agent"
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):  # keep tokens/paths out of logs
        pass

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _auth(self):
        got = self.headers.get("Authorization", "")
        return TOKEN and hmac.compare_digest(got.encode(), ("Bearer " + TOKEN).encode())

    def _handle(self, method):
        if not self._auth():
            return self._send(401, {"detail": "unauthorized"})
        path = self.path.split("?")[0].rstrip("/")
        try:
            body = {}
            n = int(self.headers.get("Content-Length") or 0)
            if n:
                body = json.loads(self.rfile.read(min(n, 4096)) or b"{}")
            parts = path.strip("/").split("/")
            if method == "GET" and path == "/health":
                return self._send(200, {"ok": True, "version": VERSION, "easyrsa": os.path.isfile(os.path.join(EASYRSA_DIR, "easyrsa"))})
            if method == "GET" and path == "/status":
                return self._send(200, USAGE.snapshot())
            if method == "POST" and path == "/servers":
                from multi_server import create_server
                required = ("server_id", "name", "port", "protocol", "subnet")
                if not isinstance(body, dict) or any(k not in body for k in required):
                    return self._send(400, {"detail": "اطلاعات ساخت سرور ناقص است"})
                try:
                    result = create_server(
                        body["server_id"], body["name"], body["port"],
                        body["protocol"], body["subnet"]
                    )
                    return self._send(201, result)
                except (ValueError, TypeError) as exc:
                    return self._send(400, {"detail": str(exc)})
            if method == "POST" and path == "/clients":
                return self._send(201, op_create(body.get("name")))
            if len(parts) >= 2 and parts[0] == "clients":
                name = parts[1]
                if method == "GET" and parts[2:] == ["ovpn"]:
                    return self._send(200, op_ovpn(name), "text/plain")
                if method == "POST" and parts[2:] == ["disable"]:
                    return self._send(200, op_disable(name))
                if method == "POST" and parts[2:] == ["enable"]:
                    return self._send(200, op_enable(name))
                if method == "POST" and parts[2:] == ["kill"]:
                    return self._send(200, op_kill(name))
                if method == "DELETE" and len(parts) == 2:
                    return self._send(200, op_revoke(name))
            self._send(404, {"detail": "not found"})
        except AgentError as exc:
            self._send(exc.code, {"detail": str(exc)})
        except Exception as exc:
            log(f"error {method} {path}: {exc!r}")
            self._send(500, {"detail": "خطای داخلی agent"})

    def do_GET(self): self._handle("GET")
    def do_POST(self): self._handle("POST")
    def do_DELETE(self): self._handle("DELETE")


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        sock, _ = super().get_request()
        return sock, ("local", 0)


def main():
    global TOKEN
    try:
        TOKEN = open(TOKEN_FILE).read().strip()
    except OSError:
        sys.exit(f"توکن پیدا نشد: {TOKEN_FILE}")
    if len(TOKEN) < 32:
        sys.exit("توکن باید حداقل ۳۲ نویسه باشد")
    os.makedirs(os.path.dirname(SOCKET_PATH), mode=0o755, exist_ok=True)
    try:
        os.remove(SOCKET_PATH)
    except FileNotFoundError:
        pass
    srv = Server(SOCKET_PATH, Handler)
    os.chmod(SOCKET_PATH, 0o600)
    try:
        os.chown(SOCKET_PATH, SOCKET_UID, -1)
    except (PermissionError, OSError):
        os.chmod(SOCKET_PATH, 0o666)  # not root (tests); the token still protects it
    threading.Thread(target=poll_loop, daemon=True).start()
    log(f"v{VERSION} listening on {SOCKET_PATH}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
