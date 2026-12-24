"""Build both ends of a BackPack reverse tunnel, prove it connected, or undo it."""
import re
import secrets
import shlex
import threading
import time
from contextlib import contextmanager

from . import backpack_client as bc

TRANSPORTS = ("tcp", "tcpmux", "udp", "kcp", "ws", "wss", "wsmux", "wssmux", "quic", "pck", "xdi", "stealth")
UDP_PATH = {"udp", "kcp", "quic"}  # transports whose tunnel port is a UDP port
PRESETS = ("balance", "turbo", "aggressive", "throughput")
PORT_ITEM = re.compile(
    r"^(?:(?:\d{1,3}\.){3}\d{1,3}:)?(\d{1,5})(?:-(\d{1,5}))?(?:=(?:[A-Za-z0-9.-]+:)?(\d{1,5}))?$")
CONNECT_WAIT = 100  # BackPack publishes "connected" about 30s after start

_busy: set[int] = set()
_busy_lock = threading.Lock()


class DeployError(Exception):
    pass


def parse_ports(text: str) -> list[str]:
    items = [x.strip() for x in str(text).replace("،", ",").split(",") if x.strip()]
    if not items:
        raise DeployError("حداقل یک پورت لازم است")
    seen: set[int] = set()
    for item in items:
        match = PORT_ITEM.match(item)
        numbers = [int(x) for x in match.groups() if x] if match else []
        if not numbers or not all(1 <= x <= 65535 for x in numbers):
            raise DeployError(f"فرمت پورت «{item}» نادرست است (مثال: 443 یا 443=1195 یا 2000-2010)")
        first, last = int(match[1]), int(match[2] or match[1])
        if last < first or last - first > 1000:
            raise DeployError(f"بازه پورت «{item}» نادرست است")
        span = set(range(first, last + 1))
        if span & seen:
            raise DeployError(f"پورت «{item}» دو بار وارد شده است")
        seen |= span
    return items


def check_preset(preset: str, transport: str) -> None:
    if preset not in PRESETS:
        raise DeployError("پروفایل عملکرد معتبر نیست")
    if preset == "throughput" and transport != "kcp":
        raise DeployError("پروفایل «بیشترین گذردهی» فقط برای انتقال KCP است")


def reverse_form(role, transport, name, tunnel_port, token, *, server_addr="", ports="", preset="balance",
                 carry_udp=False) -> dict:
    form = {"role": role, "transport": transport, "name": name, "tunnelPort": str(tunnel_port),
            "serverAddr": server_addr, "token": token, "ports": ports, "preset": preset}
    if role == "server":
        # BackPack forwards TCP only unless told otherwise; OpenVPN over UDP needs this.
        form["tune"] = {"acceptUDP": bool(carry_udp)}
    return {"kind": "reverse", "tunnel": form}


@contextmanager
def locked(*node_ids: int):
    """One deployment per node at a time (double clicks, two admins)."""
    with _busy_lock:
        if _busy.intersection(node_ids):
            raise DeployError("عملیات دیگری روی همین نود در حال اجراست؛ کمی صبر کنید")
        _busy.update(node_ids)
    try:
        yield
    finally:
        with _busy_lock:
            _busy.difference_update(node_ids)


def _find(items, name: str) -> dict:
    for item in items or []:
        if isinstance(item, dict) and str(item.get("name", "")).casefold() == name.casefold():
            return item
    return {}


def firewall_rules(transport: str, tunnel_port: int, ports: list[str], carry_udp: bool) -> list[str]:
    rules = []
    if transport != "xdi":  # xdi runs over ICMP and BackPack manages its own rule
        rules.append(f"{tunnel_port}/{'udp' if transport in UDP_PATH else 'tcp'}")
    for item in ports:
        match = PORT_ITEM.match(item)
        span = f"{match[1]}:{match[2]}" if match[2] else match[1]
        if transport != "udp":
            rules.append(f"{span}/tcp")
        if transport == "udp" or carry_udp:
            rules.append(f"{span}/udp")
    return rules


def open_firewall(node_id: int, rules: list[str]) -> list[str]:
    """Add rules when UFW is active; return only the ones that were really new."""
    script = "command -v ufw >/dev/null 2>&1 || exit 0\nufw status | grep -q '^Status: active' || exit 0\n"
    for rule in rules:
        script += f'out="$(ufw allow {shlex.quote(rule)})" || exit 1\ncase "$out" in *Skipping*) ;; *) echo {shlex.quote("added " + rule)} ;; esac\n'
    out = bc.run_remote_sync(node_id, "sh -s", input_data=script, timeout=90)
    return [line[6:] for line in out.splitlines() if line.startswith("added ")]


def close_firewall(node_id: int, rules: list[str]) -> None:
    if rules:
        script = "".join(f"ufw delete allow {shlex.quote(rule)} >/dev/null 2>&1 || true\n" for rule in rules)
        bc.run_remote_sync(node_id, "sh -s", input_data=script, timeout=90)


def wait_connected(iran_id: int, iran_name: str, kharej_id: int, kharej_name: str,
                   wait: float = CONNECT_WAIT, interval: float = 3) -> tuple[bool, str]:
    """True once the kharej engine reports its control channel up twice in a row."""
    deadline, streak, reason = time.monotonic() + wait, 0, "اتصال کنترلی برقرار نشد"
    while True:
        server = _find(bc.call_node_sync(iran_id, "list"), iran_name)
        client = _find(bc.call_node_sync(kharej_id, "list"), kharej_name)
        if not server.get("active"):
            streak, reason = 0, "سرویس تونل روی سرور ایران اجرا نمی‌ماند"
        elif not client.get("active"):
            streak, reason = 0, "سرویس تونل روی سرور خارج اجرا نمی‌ماند"
        elif client.get("connected") is True:
            streak += 1
        else:
            streak, reason = 0, "سرور خارج نتوانست به پورت تونل سرور ایران وصل شود"
        if streak >= 2:
            return True, ""
        if time.monotonic() >= deadline:
            return False, reason
        time.sleep(interval)


def _logs(node_id: int, name: str) -> str:
    try:
        text = str(bc.call_node_sync(node_id, "logs", {"name": name, "lines": 25}).get("text", ""))
    except bc.BackpackError as exc:
        return f"(لاگ دریافت نشد: {exc})"
    return bc.ANSI_RE.sub("", text).strip()[-1200:]


def deploy(iran_id: int, kharej_id: int, name: str, transport: str, tunnel_port: int, ports: list[str],
           iran_address: str, *, preset: str = "balance", carry_udp: bool = False) -> dict:
    iran_name, kharej_name = f"{name}-ir", f"{name}-kh"
    check_preset(preset, transport)
    if transport == "udp":
        carry_udp = True
    for item in ports:
        match = PORT_ITEM.match(item)
        if int(match[1]) <= tunnel_port <= int(match[2] or match[1]):
            raise DeployError("پورت تونل نباید جزو پورت‌های فوروارد باشد")
    with locked(iran_id, kharej_id):
        installed = []
        for label, node_id in (("ایران", iran_id), ("خارج", kharej_id)):
            try:
                if bc.ensure_backpack_sync(node_id)["installed_now"]:
                    installed.append(label)
            except bc.BackpackError as exc:
                raise DeployError(f"سرور {label}: {exc}") from exc
        for label, node_id, tunnel in (("ایران", iran_id, iran_name), ("خارج", kharej_id, kharej_name)):
            if _find(bc.call_node_sync(node_id, "list"), tunnel):
                raise DeployError(f"تونل «{tunnel}» از قبل روی سرور {label} وجود دارد؛ نام دیگری انتخاب کنید یا ابتدا حذفش کنید")

        token = secrets.token_urlsafe(32)
        created: list[tuple[int, str]] = []
        rules: list[str] = []
        try:
            rules = open_firewall(iran_id, firewall_rules(transport, tunnel_port, ports, carry_udp))
            created.append((iran_id, iran_name))  # listed first: a failed apply may leave files
            bc.call_node_sync(iran_id, "apply", reverse_form(
                "server", transport, iran_name, tunnel_port, token, ports=",".join(ports), preset=preset,
                carry_udp=carry_udp))
            created.append((kharej_id, kharej_name))
            bc.call_node_sync(kharej_id, "apply", reverse_form(
                "client", transport, kharej_name, tunnel_port, token, server_addr=iran_address, preset=preset))
            ok, reason = wait_connected(iran_id, iran_name, kharej_id, kharej_name)
            if not ok:
                raise DeployError(
                    f"تونل وصل نشد: {reason}. فایروال ارائه‌دهنده سرور ایران (پورت {tunnel_port}) را بررسی کنید "
                    f"یا انتقال دیگری امتحان کنید.\n\n--- لاگ ایران ---\n{_logs(iran_id, iran_name)}"
                    f"\n\n--- لاگ خارج ---\n{_logs(kharej_id, kharej_name)}")
        except (DeployError, bc.BackpackError) as exc:
            leftovers = []
            for node_id, tunnel in reversed(created):
                try:
                    bc.call_node_sync(node_id, "delete", {"name": tunnel})
                except bc.BackpackError:
                    leftovers.append(tunnel)
            try:
                close_firewall(iran_id, rules)
            except bc.BackpackError:
                pass
            note = f"\nپاک‌سازی خودکار این تونل‌ها ناموفق بود: {', '.join(leftovers)}" if leftovers else ""
            raise DeployError(str(exc) + note) from exc
    return {"iran_tunnel": iran_name, "kharej_tunnel": kharej_name, "installed": installed,
            "firewall_opened": rules, "carry_udp": carry_udp}
