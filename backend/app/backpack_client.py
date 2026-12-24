"""SSH client for BackPack v2 nodes: preflight, install, node.exec and remote helpers."""
import asyncio
import base64
import hashlib
import ipaddress
import json
import os
import re
import secrets
import shlex
import socket
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path

import asyncssh
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config
from .backpack_protocol import NODE_EXEC, decode_response, encode_request
from .db import now_iso, tx

ALLOWED_OPS = {"hello", "list", "status", "apply", "settings", "logs", "linktest", "start", "stop", "restart", "delete"}
OP_TIMEOUT = {"hello": 90, "apply": 180, "delete": 90, "linktest": 120}
INSTALL_SCRIPT = Path(__file__).resolve().parent.parent / "remote" / "install-backpack.sh"
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")

VERSION = "v2.0.0"
# Pinned: a download is only trusted when it matches these.
ASSET_SHA256 = {
    "amd64": "6e38749a1d749cbf11eb293457ddc94142a96659350acf6047fc7ef44a6115d3",
    "arm64": "7f709943079b257856349ddbb370cdd1b386ea7059e11584d9ae1fcab40616fe",
}
ARCH = {"x86_64": "amd64", "aarch64": "arm64"}

PREFLIGHT = """\
echo "uid=$(id -u)"
echo "arch=$(uname -m)"
if [ -d /run/systemd/system ]; then echo systemd=1; fi
if command -v backpack >/dev/null 2>&1; then
  echo installed=1
  echo "version=$(backpack version --json 2>/dev/null | sed -n 's/.*"version"[: ]*"\\([^"]*\\)".*/\\1/p' | head -n1)"
fi
"""


class BackpackError(Exception):
    def __init__(self, message: str, *, connect_failed: bool = False):
        super().__init__(message)
        self.connect_failed = connect_failed  # nothing was run on the node


class NotInstalled(BackpackError):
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
    except BackpackError:
        raise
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


def _connect_error(node: dict, exc: BaseException) -> str:
    where = f"{node['host']}:{node['ssh_port']}"
    if isinstance(exc, asyncssh.PermissionDenied):
        return f"ورود SSH به {where} رد شد: نام کاربری یا رمز اشتباه است، یا ورود root با رمز غیرفعال است (PermitRootLogin)"
    if isinstance(exc, asyncssh.HostKeyNotVerifiable):
        return f"اثر انگشت SSH سرور {where} تغییر کرده است. اگر سرور را دوباره نصب کرده‌اید، «بازنشانی اعتماد» را بزنید"
    if isinstance(exc, ConnectionRefusedError):
        return f"اتصال به {where} رد شد: پورت SSH اشتباه است یا سرویس SSH خاموش است"
    if isinstance(exc, socket.gaierror):
        return f"دامنه «{node['host']}» پیدا نشد (DNS)"
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return f"سرور {where} در زمان مجاز پاسخ نداد؛ فایروال، IP یا پورت SSH را بررسی کنید"
    return f"اتصال SSH به {where} برقرار نشد: {str(exc)[:200] or type(exc).__name__}"


@asynccontextmanager
async def session(node_id: int, attempts: int = 3):
    """One authenticated connection. Only network failures are retried."""
    node = _node(node_id)
    password = _decrypt(node["password_ciphertext"])
    conn = None
    for attempt in range(1, attempts + 1):
        pinned = _PinnedHost(node_id, _node(node_id)["host_fingerprint"])
        try:
            conn = await asyncssh.connect(
                node["host"], port=node["ssh_port"], username=node["ssh_username"],
                password=password, client_keys=[], agent_path=None, config=[],
                known_hosts=[], client_factory=lambda: pinned,
                connect_timeout=20, login_timeout=30, keepalive_interval=15, keepalive_count_max=4,
            )
            break
        except (asyncssh.PermissionDenied, asyncssh.HostKeyNotVerifiable, socket.gaierror) as exc:
            raise BackpackError(_connect_error(node, exc), connect_failed=True) from exc
        except (asyncssh.Error, OSError, asyncio.TimeoutError) as exc:
            if attempt == attempts:
                raise BackpackError(_connect_error(node, exc), connect_failed=True) from exc
            await asyncio.sleep(2 * attempt)
    try:
        yield conn
    except asyncssh.TimeoutError as exc:
        raise BackpackError("اجرای فرمان روی نود بیش از زمان مجاز طول کشید") from exc
    except asyncio.TimeoutError as exc:
        raise BackpackError("اجرای فرمان روی نود بیش از زمان مجاز طول کشید") from exc
    except (asyncssh.Error, OSError) as exc:
        raise BackpackError(f"ارتباط SSH وسط عملیات قطع شد: {str(exc)[:200]}") from exc
    finally:
        conn.close()


def _detail(result, limit: int = 500) -> str:
    text = f"{result.stdout or ''}\n{result.stderr or ''}"
    return ANSI_RE.sub("", text).strip()[-limit:]


async def _preflight(conn) -> dict:
    result = await conn.run("sh -s", input=PREFLIGHT, check=False, timeout=45)
    facts = dict(line.split("=", 1) for line in (result.stdout or "").splitlines() if "=" in line)
    if result.exit_status != 0 or "uid" not in facts:
        raise BackpackError("بررسی اولیه نود ناموفق بود: " + _detail(result, 300))
    return facts


def _asset_dirs() -> list[Path]:
    return [Path(os.getenv("BACKPACK_ASSETS_DIR", str(config.DATA_DIR / "backpack-assets")))]


def _asset_bytes(arch: str) -> bytes:
    """The release archive, from the panel's cache or downloaded and verified."""
    name = f"backpack_linux_{arch}.tar.gz"
    for folder in _asset_dirs():
        try:
            data = (folder / name).read_bytes()
        except OSError:
            continue
        if hashlib.sha256(data).hexdigest() == ASSET_SHA256[arch]:
            return data
    url = f"https://github.com/AminMGMT/BackPack/releases/download/{VERSION}/{name}"
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            data = response.read(64 * 1024 * 1024)
    except OSError as exc:
        raise BackpackError(
            f"نه نود و نه سرور پنل نتوانستند BackPack را از GitHub دانلود کنند. فایل {name} نسخه {VERSION} "
            f"را دستی در مسیر {_asset_dirs()[0]} روی سرور پنل قرار دهید و دوباره تلاش کنید") from exc
    if hashlib.sha256(data).hexdigest() != ASSET_SHA256[arch]:
        raise BackpackError("فایل دانلودشده BackPack با checksum رسمی مطابقت ندارد؛ نصب متوقف شد")
    try:
        _asset_dirs()[0].mkdir(parents=True, exist_ok=True)
        (_asset_dirs()[0] / name).write_bytes(data)
    except OSError:
        pass  # the cache is only an optimisation
    return data


async def _upload(conn, path: str, data: bytes) -> None:
    result = await conn.run("cat > " + shlex.quote(path), input=data, encoding=None, check=False, timeout=600)
    if result.exit_status != 0:
        raise BackpackError("ارسال فایل به نود ناموفق بود")


async def _install(conn, arch: str) -> None:
    script = INSTALL_SCRIPT.read_text(encoding="utf-8")
    result = await conn.run("bash -s", input=script, check=False, timeout=420)
    if result.exit_status == 2:  # the node cannot reach GitHub: send the archive from the panel
        data = await asyncio.to_thread(_asset_bytes, arch)
        stage = "/tmp/openx-bp-" + secrets.token_hex(8)
        name = f"backpack_linux_{arch}.tar.gz"
        made = await conn.run(f"mkdir -m 700 {stage}", check=False, timeout=20)
        if made.exit_status != 0:
            raise BackpackError("ساخت پوشه موقت روی نود ناموفق بود: " + _detail(made))
        try:
            await _upload(conn, f"{stage}/{name}", data)
            await _upload(conn, f"{stage}/SHA256SUMS", f"{ASSET_SHA256[arch]}  {name}\n".encode())
            result = await conn.run(f"BACKPACK_ASSETS={stage} bash -s", input=script, check=False, timeout=420)
        finally:
            await conn.run(f"rm -rf {stage}", check=False, timeout=20)
    if result.exit_status != 0:
        raise BackpackError("نصب BackPack ناموفق بود: " + _detail(result))


async def ensure_backpack(node_id: int, install: bool = True) -> dict:
    """Check the node can run tunnels and install BackPack when it is missing."""
    async with session(node_id) as conn:
        facts = await _preflight(conn)
        if facts["uid"] != "0":
            raise BackpackError("برای مدیریت تونل، نود باید با کاربر root ثبت شود")
        if "systemd" not in facts:
            raise BackpackError("روی این نود systemd فعال نیست؛ BackPack به systemd نیاز دارد")
        arch = ARCH.get(facts.get("arch", ""))
        if not arch:
            raise BackpackError(f"معماری پردازنده پشتیبانی نمی‌شود: {facts.get('arch')}")
        if "installed" in facts:
            version = facts.get("version", "")
            major = re.match(r"v?(\d+)", version)
            if not major or int(major[1]) < 2:
                raise BackpackError(
                    f"نسخه قدیمی BackPack ({version or 'نامشخص'}) روی نود نصب است و مدیریت از پنل را پشتیبانی نمی‌کند. "
                    "ابتدا آن را از منوی خود BackPack به نسخه ۲ به‌روزرسانی کنید")
            return {"installed_now": False, "version": version}
        if not install:
            raise NotInstalled("BackPack نصب نیست")
        await _install(conn, arch)
        return {"installed_now": True, "version": VERSION}


def ensure_backpack_sync(node_id: int, install: bool = True) -> dict:
    return asyncio.run(ensure_backpack(node_id, install))


async def call_node(node_id: int, op: str, body: dict | None = None):
    if op not in ALLOWED_OPS:
        raise BackpackError("عملیات BackPack مجاز نیست")
    async with session(node_id) as conn:
        result = await conn.run(NODE_EXEC, input=encode_request(op, body), check=False,
                                timeout=OP_TIMEOUT.get(op, 60))
    if result.exit_status != 0:
        detail = _detail(result, 300)
        if result.exit_status == 127 or "command not found" in detail.lower():
            raise NotInstalled("BackPack نصب نیست")
        if "unknown command" in detail.lower():
            raise BackpackError("نسخه BackPack نود قدیمی است؛ نسخه ۲ لازم است")
        raise BackpackError("اجرای درخواست BackPack روی نود ناموفق بود: " + detail)
    try:
        reply = decode_response(result.stdout)
    except ValueError as exc:
        raise BackpackError(str(exc)) from exc
    if op == "hello":
        with tx() as db:
            db.execute("UPDATE backpack_nodes SET last_seen_at=?,info_json=?,updated_at=? WHERE id=?",
                       (now_iso(), json.dumps(reply, ensure_ascii=False), now_iso(), node_id))
    return reply


def call_node_sync(node_id: int, op: str, body: dict | None = None):
    return asyncio.run(call_node(node_id, op, body))


async def _run_remote(node_id: int, command: str, *, input_data: str | None = None, timeout: int = 60):
    async with session(node_id) as conn:
        result = await conn.run(command, input=input_data, check=False, timeout=timeout)
    if result.exit_status != 0:
        raise BackpackError("عملیات روی سرور خارج ناموفق بود: " + _detail(result))
    return result.stdout


def run_remote_sync(node_id: int, command: str, *, input_data: str | None = None, timeout: int = 60) -> str:
    return asyncio.run(_run_remote(node_id, command, input_data=input_data, timeout=timeout))


async def apply_setup_link(node_id: int, setup_link: str) -> str:
    """Apply an Iran-generated official BackPack setup link on a managed Kharej node."""
    if not isinstance(setup_link, str):
        raise BackpackError("لینک راه‌اندازی معتبر نیست")
    link = "".join(setup_link.split())
    if not link.startswith("backpack://") or len(link) > 4096 or any(ord(ch) < 32 or ord(ch) == 127 for ch in link):
        raise BackpackError("لینک باید یک Setup Link معتبر backpack:// باشد")
    command = "backpack link apply " + shlex.quote(link)
    return ANSI_RE.sub("", await _run_remote(node_id, command, timeout=180))


def apply_setup_link_sync(node_id: int, setup_link: str) -> str:
    return asyncio.run(apply_setup_link(node_id, setup_link))


async def run_agent_rpc(node_id: int, method: str, path: str, body: dict | None = None, timeout: int = 60):
    if method not in {"GET", "POST", "DELETE"}:
        raise BackpackError("Agent method is not allowed")
    if not isinstance(path, str) or not path.startswith("/") or len(path) > 256 or any(x in path for x in ("\n", "\r")):
        raise BackpackError("Agent path is invalid")
    payload = json.dumps({"method": method, "path": path, "body": body or {}}, separators=(",", ":"))
    last_error = "Agent سرور خارج در دسترس نیست"
    for attempt in range(3):
        try:
            out = await _run_remote(node_id, "python3 /opt/openx-remote-agent/remote-rpc.py",
                                    input_data=payload + "\n", timeout=timeout)
            response = json.loads(out.strip().splitlines()[-1])
            status, result = int(response["status"]), response.get("body")
            if status < 400:
                return result
            detail = result.get("detail", "خطای Agent سرور خارج") if isinstance(result, dict) else "خطای Agent سرور خارج"
            last_error = str(detail)[:300]
            retry = method == "GET" and status >= 500
        except BackpackError as exc:
            last_error = str(exc)[:300] or last_error
            retry = method == "GET" and not exc.connect_failed  # connect already retried
        except (ValueError, KeyError, IndexError) as exc:
            last_error = "پاسخ نامعتبر از Agent سرور خارج"
            retry = method == "GET"
        if not retry:
            break
        await asyncio.sleep(1 + attempt)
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
    try:
        public_ip = str(ipaddress.IPv4Address(node["host"]))
    except ValueError:
        public_ip = ""  # a domain: the script detects the address itself
    try:
        async with session(node_id) as conn:
            made = await conn.run("mkdir -m 700 " + shlex.quote(stage), check=False, timeout=20)
            if made.exit_status != 0:
                raise BackpackError("ساخت پوشه موقت روی نود ناموفق بود: " + _detail(made))
            for local, remote in files.items():
                await _upload(conn, remote, local.read_bytes())
            blocked = ",".join(str(int(x)) for x in (blocked_ports or []))
            args = " ".join(shlex.quote(str(x)) for x in (name, port, protocol, subnet, public_ip, blocked, stage))
            result = await conn.run("bash " + shlex.quote(files[root / "install-remote-openvpn.sh"]) + " " + args,
                                    check=False, timeout=900)
            if result.exit_status != 0:
                await conn.run("rm -rf " + shlex.quote(stage), check=False, timeout=20)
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
    except OSError as exc:
        raise BackpackError("خواندن فایل‌های نصب روی سرور پنل ناموفق بود") from exc


def run_agent_rpc_sync(node_id: int, method: str, path: str, body: dict | None = None, timeout: int = 60):
    return asyncio.run(run_agent_rpc(node_id, method, path, body, timeout))


def install_remote_vpn_sync(node_id: int, name: str, port: int, protocol: str, subnet: str, blocked_ports: list[int] | None = None):
    return asyncio.run(install_remote_vpn(node_id, name, port, protocol, subnet, blocked_ports))



async def uninstall_remote_vpn(node_id: int):
    local = Path(__file__).resolve().parent.parent / "remote" / "uninstall-remote-openvpn.sh"
    remote = "/tmp/openx-uninstall-" + secrets.token_hex(8) + ".sh"
    async with session(node_id) as conn:
        await _upload(conn, remote, local.read_bytes())
        result = await conn.run("bash " + remote, input="REMOVE-OPENX-REMOTE-VPN\n", check=False, timeout=240)
        await conn.run("rm -f " + remote, check=False, timeout=20)
    if result.exit_status != 0:
        raise BackpackError("حذف VPN سرور خارج ناموفق بود: " + _detail(result))
    return result.stdout[-1000:]


def uninstall_remote_vpn_sync(node_id: int):
    return asyncio.run(uninstall_remote_vpn(node_id))


def public_node(row) -> dict:
    return {k: row[k] for k in ("id", "name", "host", "ssh_port", "ssh_username", "host_fingerprint", "info_json", "last_seen_at", "created_at", "updated_at")}
