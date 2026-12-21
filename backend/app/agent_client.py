"""Unix-socket client for the Open X Panel host agents."""
import http.client
import json
import socket
from pathlib import Path

from . import config
from .db import tx


class AgentError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float):
        super().__init__("agent", timeout=timeout)
        self._path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self._path)


def _call_at(socket_path, token, method, path, body=None, raw=False, timeout=60):
    if not token:
        raise AgentError("توکن Agent تنظیم نشده است", 503)

    conn = _UnixConnection(str(socket_path), timeout)
    try:
        payload = json.dumps(body).encode() if body is not None else None
        headers = {"Authorization": "Bearer " + token}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        data = resp.read()
    except (OSError, http.client.HTTPException):
        raise AgentError("ارتباط با Agent برقرار نیست", 503)
    finally:
        conn.close()

    if resp.status >= 400:
        try:
            detail = json.loads(data).get("detail", "")
        except (ValueError, AttributeError):
            detail = ""
        status = resp.status if resp.status in (404, 409, 503) else 502
        raise AgentError(detail or f"خطای Agent ({resp.status})", status)

    try:
        return data.decode("utf-8") if raw else json.loads(data or b"{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AgentError("پاسخ نامعتبر از Agent دریافت شد", 502)


def call(method, path, body=None, raw=False, timeout=60):
    """Primary server: preserve the existing API and test compatibility."""
    return _call_at(
        config.AGENT_SOCKET, config.AGENT_TOKEN,
        method, path, body, raw, timeout
    )


def call_for(server_id, method, path, body=None, raw=False, timeout=60):
    """Select the isolated Agent belonging to a VPN server."""
    server_id = int(server_id)
    if server_id == 1:
        return call(method, path, body, raw, timeout)

    with tx(False) as db:
        row = db.execute(
            "SELECT agent_socket, token_file, remote_node_id FROM vpn_servers WHERE id=?",
            (server_id,)
        ).fetchone()

    if not row:
        raise AgentError("سرور VPN پیدا نشد", 404)

    if row["remote_node_id"] is not None:
        from . import backpack_client
        try:
            result = backpack_client.run_agent_rpc_sync(
                int(row["remote_node_id"]), method, path, body, timeout
            )
            if raw:
                return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
            return result
        except backpack_client.BackpackError as exc:
            raise AgentError(str(exc), 503) from exc

    try:
        socket_rel = Path(row["agent_socket"]).relative_to(
            "/var/lib/openx-agent/instances"
        )
        token_rel = Path(row["token_file"]).relative_to(
            "/etc/openx-agent/instances"
        )
        socket_path = Path("/agent-instances") / socket_rel
        token_path = Path("/agent-configs") / token_rel
        token = token_path.read_text(encoding="utf-8").strip()
    except (ValueError, OSError):
        raise AgentError("دسترسی به تنظیمات Agent این سرور برقرار نیست", 503)

    return _call_at(socket_path, token, method, path, body, raw, timeout)
