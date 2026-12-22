#!/usr/bin/env python3
"""SSH stdio bridge to the dedicated remote OpenVPN Agent."""
import http.client
import json
import socket
import sys

SOCKET = "/var/lib/openx-agent/remote/run/agent.sock"
TOKEN_FILE = "/etc/openx-agent/remote-token"

class UnixHTTP(http.client.HTTPConnection):
    def __init__(self):
        super().__init__("agent", timeout=65)
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)

try:
    raw = sys.stdin.readline(65537)
    if not raw or len(raw) > 65536:
        raise ValueError("invalid request")
    req = json.loads(raw)
    method, path = req.get("method"), req.get("path")
    if method not in {"GET", "POST", "DELETE"} or not isinstance(path, str) or not path.startswith("/") or len(path) > 256:
        raise ValueError("invalid request")
    token = open(TOKEN_FILE, encoding="utf-8").read().strip()
    body = json.dumps(req.get("body") or {}).encode() if req.get("body") is not None else None
    headers = {"Authorization": "Bearer " + token}
    if body is not None:
        headers["Content-Type"] = "application/json"
    conn = UnixHTTP()
    try:
        conn.request(method, path, body=body, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
        ctype = resp.getheader("Content-Type", "")
        payload = json.loads(data or b"{}") if "application/json" in ctype else data.decode("utf-8")
        print(json.dumps({"status": resp.status, "body": payload}, ensure_ascii=False, separators=(",", ":")))
    finally:
        conn.close()
except Exception:
    print(json.dumps({"status": 503, "body": {"detail": "remote agent unavailable"}}, ensure_ascii=False))
