"""Direct SSH client for official BackPack v2 node.exec protocol."""
import asyncio
import base64
import json
import os
import re
import shlex
from pathlib import Path

import asyncssh
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config
from .db import now_iso, tx

ALLOWED_OPS = {"hello", "list", "status", "apply", "settings", "logs", "linktest", "start", "stop", "restart"}
REMOTE_COMMAND = "backpack node exec -"
INSTALL_COMMAND = "f=\"$(mktemp)\" || exit 1; if curl -fsSL \"https://raw.githubusercontent.com/AminMGMT/BackPack/v2.0.0/install.sh\" -o \"$f\" && [ -s \"$f\" ]; then bash \"$f\" </dev/null 2>&1; rc=$?; else rc=1; fi; rm -f \"$f\"; exit $rc"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class BackpackError(Exception):
    pass


def _key() -> bytes:
    try:
        raw = config.BACKPACK_KEY_FILE.read_bytes()
    except OSError as exc:
        raise BackpackError("کلید رمزنگاری اطلاعات نودها در دسترس نیست") from exc
    if len(raw) != 32:
        raise BackpackError("کلید رمزنگاری اطلاعات نودها معتبر نیست")
    return raw


def encrypt_password(password: str) -> str:
    nonce = os.urandom(12)
    return base64.urlsafe_b64encode(nonce + AESGCM(_key()).encrypt(nonce, password.encode(), b"openx-backpack-node-v1")).decode()


def _decrypt(value: str) -> str:
    try:
        raw = base64.urlsafe_b64decode(value.encode())
        return AESGCM(_key()).decrypt(raw[:12], raw[12:], b"openx-backpack-node-v1").decode()
    except Exception as exc:
        raise BackpackError("رمز SSH نود قابل رمزگشایی نیست؛ کلید رمزنگاری را بررسی کنید") from exc


def _node(node_id: int) -> dict:
    with tx(False) as db:
        row = db.execute("SELECT * FROM backpack_nodes WHERE id=?", (node_id,)).fetchone()
    if not row:
        raise BackpackError("نود BackPack پیدا نشد")
    return dict(row)


class _PinnedHost(asyncssh.SSHClient):
    def __init__(self, node_id: int, expected: str):
        self.node_id, self.expected = node_id, expected

    def validate_host_public_key(self, host, addr, port, key):
        fingerprint = key.get_fingerprint("sha256")
        if self.expected:
            return fingerprint == self.expected
        with tx() as db:
            row = db.execute("SELECT host_fingerprint FROM backpack_nodes WHERE id=?", (self.node_id,)).fetchone()
            if not row:
                return False
            if row["host_fingerprint"]:
                return row["host_fingerprint"] == fingerprint
            db.execute("UPDATE backpack_nodes SET host_fingerprint=?,updated_at=? WHERE id=? AND host_fingerprint=''",
                       (fingerprint, now_iso(), self.node_id))
        self.expected = fingerprint
        return True


async def install_node(node_id: int) -> str:
    node = _node(node_id)
    pinned = _PinnedHost(node_id, node["host_fingerprint"])
    try:
        async with asyncssh.connect(
            node["host"], port=node["ssh_port"], username=node["ssh_username"],
            password=_decrypt(node["password_ciphertext"]), client_keys=[],
            known_hosts=[], client_factory=lambda: pinned,
            connect_timeout=10, login_timeout=10,
        ) as conn:
            result = await conn.run(INSTALL_COMMAND, check=False, timeout=300)
        if result.exit_status != 0:
            detail = (result.stderr or result.stdout or "installer failed").strip()
            raise BackpackError("نصب BackPack ناموفق بود: " + detail[-500:])
        return result.stdout[-2000:]
    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
        raise BackpackError("اتصال SSH برای نصب BackPack ناموفق بود یا اثرانگشت میزبان تغییر کرده است") from exc


async def call_node(node_id: int, op: str, body: dict | None = None):
    if op not in ALLOWED_OPS:
        raise BackpackError("عملیات BackPack مجاز نیست")
    node = _node(node_id)
    payload = {"op": op}
    if body:
        payload["body"] = body
    request = base64.b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode() + "\n"
    pinned = _PinnedHost(node_id, node["host_fingerprint"])
    try:
        async with asyncssh.connect(
            node["host"], port=node["ssh_port"], username=node["ssh_username"],
            password=_decrypt(node["password_ciphertext"]), client_keys=[],
            known_hosts=[], client_factory=lambda: pinned,
            connect_timeout=10, login_timeout=10,
        ) as conn:
            result = await conn.run(REMOTE_COMMAND, input=request, check=False, timeout=30)
        if result.exit_status != 0:
            detail = (result.stderr or result.stdout or "").strip()
            if "not found" in detail.lower() or "no such file" in detail.lower():
                raise BackpackError("BackPack نصب نیست")
            raise BackpackError("اجرای درخواست BackPack روی نود ناموفق بود: " + detail[-300:])
        lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if not lines:
            raise BackpackError("نود BackPack پاسخ خالی برگرداند")
        response = json.loads(base64.b64decode(lines[-1], validate=True))
        if not isinstance(response, dict) or not response.get("ok"):
            reason = response.get("err", "پاسخ BackPack ناموفق بود") if isinstance(response, dict) else "پاسخ نامعتبر"
            raise BackpackError(str(reason)[:300])
        if op == "hello":
            with tx() as db:
                db.execute("UPDATE backpack_nodes SET last_seen_at=?,info_json=?,updated_at=? WHERE id=?",
                           (now_iso(), json.dumps(response.get("body", {}), ensure_ascii=False), now_iso(), node_id))
        return response.get("body", {})
    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError, ValueError, json.JSONDecodeError) as exc:
        raise BackpackError("ارتباط SSH امن با نود برقرار نشد یا اثرانگشت میزبان تغییر کرده است") from exc


def call_node_sync(node_id: int, op: str, body: dict | None = None):
    return asyncio.run(call_node(node_id, op, body))


def install_node_sync(node_id: int) -> str:
    return asyncio.run(install_node(node_id))



async def _run_remote(node_id: int, command: str, *, input_data: str | None = None, timeout: int = 60):
    node = _node(node_id)
    pinned = _PinnedHost(node_id, node["host_fingerprint"])
    try:
        async with asyncssh.connect(
            node["host"], port=node["ssh_port"], username=node["ssh_username"],
            password=_decrypt(node["password_ciphertext"]), client_keys=[],
            known_hosts=[], client_factory=lambda: pinned,
            connect_timeout=10, login_timeout=10,
        ) as conn:
            result = await conn.run(command, input=input_data, check=False, timeout=timeout)
        if result.exit_status != 0:
            detail = (result.stderr or result.stdout or "remote command failed").strip()
            raise BackpackError("عملیات روی سرور خارج ناموفق بود: " + detail[-500:])
        return result.stdout
    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
        raise BackpackError("ارتباط SSH امن با نود برقرار نشد یا اثرانگشت میزبان تغییر کرده است") from exc


async def apply_setup_link(node_id: int, setup_link: str) -> str:
    """Apply an Iran-generated official BackPack setup link on a managed Kharej node."""
    if not isinstance(setup_link, str):
        raise BackpackError("لینک راه‌اندازی معتبر نیست")
    link = "".join(setup_link.split())
    if not link.startswith("backpack://") or len(link) > 4096 or any(ord(ch) < 32 or ord(ch) == 127 for ch in link):
        raise BackpackError("لینک باید یک Setup Link معتبر backpack:// باشد")
    command = "backpack link apply " + shlex.quote(link)
    return await _run_remote(node_id, command, timeout=180)


def apply_setup_link_sync(node_id: int, setup_link: str) -> str:
    return asyncio.run(apply_setup_link(node_id, setup_link))


async def run_agent_rpc(node_id: int, method: str, path: str, body: dict | None = None, timeout: int = 60):
    if method not in {"GET", "POST", "DELETE"}:
        raise BackpackError("Agent method is not allowed")
    if not isinstance(path, str) or not path.startswith("/") or len(path) > 256 or any(x in path for x in ("\n", "\r")):
        raise BackpackError("Agent path is invalid")
    payload = json.dumps({"method": method, "path": path, "body": body or {}}, separators=(",", ":"))
    last_error = "Agent سرور خارج در دسترس نیست"
    # Only reads are retried; repeating a write after a lost response may apply it twice.
    attempts = 5 if method == "GET" else 1
    for attempt in range(attempts):
        try:
            out = await _run_remote(node_id, "python3 /opt/openx-remote-agent/remote-rpc.py",
                                    input_data=payload + "\n", timeout=timeout)
            response = json.loads(out.strip().splitlines()[-1])
            status, result = int(response["status"]), response.get("body")
            if status < 400:
                return result
            detail = result.get("detail", "خطای Agent سرور خارج") if isinstance(result, dict) else "خطای Agent سرور خارج"
            last_error = str(detail)[:300]
            if status < 500:
                break
        except (BackpackError, ValueError, KeyError, json.JSONDecodeError) as exc:
            last_error = str(exc)[:300] or last_error
        if attempt < attempts - 1:
            await asyncio.sleep(1)
    raise BackpackError(last_error)


async def install_remote_vpn(node_id: int, name: str, port: int, protocol: str, subnet: str, blocked_ports: list[int] | None = None):
    node = _node(node_id)
    root = Path(__file__).resolve().parent.parent / "remote"
    stage = "/tmp/openx-remote-stage-" + os.urandom(6).hex()
    files = {
        root / "openx-agent.py": stage + "/openx-agent.py",
        root / "remote-rpc.py": stage + "/remote-rpc.py",
        root / "install-remote-openvpn.sh": stage + "/install-remote-openvpn.sh",
        root / "uninstall-remote-openvpn.sh": stage + "/uninstall-remote-openvpn.sh",
    }
    pinned = _PinnedHost(node_id, node["host_fingerprint"])
    try:
        async with asyncssh.connect(
            node["host"], port=node["ssh_port"], username=node["ssh_username"],
            password=_decrypt(node["password_ciphertext"]), client_keys=[],
            known_hosts=[], client_factory=lambda: pinned,
            connect_timeout=10, login_timeout=10,
        ) as conn:
            async with conn.start_sftp_client() as sftp:
                await sftp.makedirs(stage, exist_ok=True)
                for local, remote in files.items():
                    await sftp.put(str(local), remote)
                    await sftp.chmod(remote, 0o700)
            blocked = ",".join(str(int(x)) for x in (blocked_ports or []))
            args = " ".join(shlex.quote(str(x)) for x in (name, port, protocol, subnet, "", blocked, stage))
            result = await conn.run("bash " + shlex.quote(files[root / "install-remote-openvpn.sh"]) + " " + args,
                                    check=False, timeout=900)
            if result.exit_status != 0:
                await conn.run("rm -rf " + shlex.quote(stage), check=False, timeout=10)
        if result.exit_status != 0:
            detail = (result.stderr or result.stdout or "installer failed").strip()
            raise BackpackError("نصب OpenVPN روی سرور خارج ناموفق بود: " + detail[-500:])
        selected = None
        management = None
        for line in result.stdout.splitlines():
            try:
                if line.startswith("OPENX_SELECTED_PORT="):
                    selected = int(line.split("=", 1)[1])
                elif line.startswith("OPENX_SELECTED_MGMT_PORT="):
                    management = int(line.split("=", 1)[1])
            except ValueError:
                continue
        if selected is None or management is None:
            raise BackpackError("نصب VPN انجام شد اما پورت‌های نهایی از Agent دریافت نشد")
        return {"port": selected, "management_port": management, "log": result.stdout[-1000:]}
    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
        raise BackpackError("اتصال امن SSH برای نصب VPN سرور خارج برقرار نشد") from exc


def run_agent_rpc_sync(node_id: int, method: str, path: str, body: dict | None = None, timeout: int = 60):
    return asyncio.run(run_agent_rpc(node_id, method, path, body, timeout))


def install_remote_vpn_sync(node_id: int, name: str, port: int, protocol: str, subnet: str, blocked_ports: list[int] | None = None):
    return asyncio.run(install_remote_vpn(node_id, name, port, protocol, subnet, blocked_ports))



async def uninstall_remote_vpn(node_id: int):
    node = _node(node_id)
    local = Path(__file__).resolve().parent.parent / "remote" / "uninstall-remote-openvpn.sh"
    remote = "/opt/openx-remote-agent/uninstall-remote-openvpn.sh"
    pinned = _PinnedHost(node_id, node["host_fingerprint"])
    try:
        async with asyncssh.connect(
            node["host"], port=node["ssh_port"], username=node["ssh_username"],
            password=_decrypt(node["password_ciphertext"]), client_keys=[],
            known_hosts=[], client_factory=lambda: pinned,
            connect_timeout=10, login_timeout=10,
        ) as conn:
            async with conn.start_sftp_client() as sftp:
                await sftp.put(str(local), remote)
                await sftp.chmod(remote, 0o755)
            result = await conn.run("bash " + shlex.quote(remote), input="REMOVE-OPENX-REMOTE-VPN\n", check=False, timeout=180)
            await conn.run("rm -f " + shlex.quote(remote), check=False, timeout=10)
        if result.exit_status != 0:
            raise BackpackError((result.stderr or result.stdout or "remote uninstall failed")[-500:])
        return result.stdout[-1000:]
    except BackpackError:
        raise
    except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
        raise BackpackError("ارتباط SSH برای حذف سرور VPN خارج برقرار نشد") from exc


def uninstall_remote_vpn_sync(node_id: int):
    return asyncio.run(uninstall_remote_vpn(node_id))


def public_node(row) -> dict:
    return {k: row[k] for k in ("id", "name", "host", "ssh_port", "ssh_username", "host_fingerprint", "info_json", "last_seen_at", "created_at", "updated_at")}
