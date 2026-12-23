#!/usr/bin/env python3
"""Fake system commands for running the installer in a temporary root."""
import base64, json, os, socket, subprocess, sys, threading
from pathlib import Path

ROOT = Path(os.environ["OPENX_ROOT"])
STATE = ROOT / "stub"
name, args = Path(sys.argv[0]).name, sys.argv[1:]
with open(STATE / "calls.log", "a") as log:
    log.write(" ".join([name, *args]) + "\n")


def load(key, default):
    path = STATE / key
    return json.loads(path.read_text()) if path.exists() else default


def save(key, value):
    (STATE / key).write_text(json.dumps(value))


if name in os.environ.get("STUB_FAIL", "").split(",") or " ".join([name, *args]).startswith(os.environ.get("STUB_FAIL_CMD") or "\0"):
    sys.exit(1)

if name == "systemctl":
    units = load("units", {})
    words = [a for a in args if not a.startswith("-")]
    verb, targets = words[0], words[1:]
    if verb in ("is-active", "is-enabled"):
        sys.exit(0 if units.get(targets[0], {}).get(verb[3:]) else 3)
    for unit in targets:
        entry = units.setdefault(unit, {})
        if verb in ("start", "restart"): entry["active"] = True
        if verb == "stop": entry["active"] = False
        if verb == "enable": entry["enabled"] = True; entry["active"] = entry.get("active") or "--now" in args
        if verb == "disable": entry["enabled"] = False; entry["active"] = entry.get("active", False) and "--now" not in args
    save("units", units)
elif name == "ufw":
    rules = load("ufw", [])
    words = [a for a in args if a != "--force"]
    if words[0] == "status": print("Status: active")
    elif words[:2] == ["show", "added"]: print("\n".join("ufw allow " + r for r in rules))
    elif words[0] == "allow": save("ufw", rules + [" ".join(words[1:])])
    elif words[:2] == ["delete", "allow"]: save("ufw", [r for r in rules if r != " ".join(words[2:])])
elif name == "certbot":
    domain = args[args.index("-d") + 1]
    live = ROOT / "etc/letsencrypt/live" / domain
    live.mkdir(parents=True, exist_ok=True)
    (live / "fullchain.pem").write_text("cert"); (live / "privkey.pem").write_text("key")
    renewal = ROOT / "etc/letsencrypt/renewal" / f"{domain}.conf"
    renewal.parent.mkdir(parents=True, exist_ok=True)
    renewal.write_text("authenticator = webroot\n")
elif name == "ss":
    if "sport = :80" in args and os.environ.get("STUB_PORT80_BUSY") and not (STATE / "port80-released").exists():
        print('tcp LISTEN 0 128 0.0.0.0:80 0.0.0.0:* users:(("apache2",pid=4321,fd=4))')
    elif "-lntu" in args and os.environ.get("STUB_VPN_PORT1194_BUSY"):
        print('udp UNCONN 0 0 0.0.0.0:1194 0.0.0.0:*')
elif name == "fuser":
    if "80/tcp" in args and "-k" in args: (STATE / "port80-released").touch()
elif name == "getent":
    if args[0] == "ahostsv4": print(os.environ["STUB_DNS"], "STREAM")
    else: sys.exit(2)
elif name == "curl":
    if any("codeload.github.com" in a for a in args): sys.stdout.buffer.write(Path(os.environ["STUB_TARBALL"]).read_bytes())
    elif "-o" in args: Path(args[args.index("-o") + 1]).write_text("true\n")
    elif any("/.well-known/acme-challenge/" in a for a in args):
        print("probe failed" if os.environ.get("STUB_ACME_PROBE_FAIL") else next(a.rsplit("/", 1)[-1] for a in args if "/.well-known/acme-challenge/" in a))
    else: print('{"status":"ok"}')
elif name == "id":
    print(10001)
elif name == "sysctl":
    if args == ["-n", "net.ipv4.ip_forward"]: print("0")
    elif "-n" in args: print("reno cubic bbr")
elif name == "ip":
    if args[:4] == ["-4", "-o", "addr", "show"]: print("2: eth0 inet 192.0.2.10/24 scope global eth0")
    elif args[:3] == ["-4", "route", "show"]: print("default via 192.0.2.1 dev eth0")
elif name == "openssl":
    print("ab" * 32)
elif name == "openvpn":
    if args[:2] == ["--genkey", "secret"]: Path(args[-1]).write_text("test-key\n")
elif name == "backpack":
    if args[0] == "version":
        print('{"version":"v2.0.0"}')
    elif args[:2] == ["node", "exec"]:
        request = json.loads(base64.b64decode(sys.stdin.read()))
        save("node", load("node", []) + [request])
        tunnel = (request.get("body") or {}).get("tunnel")
        if tunnel:
            (ROOT / "etc/backpack" / "openx.toml").write_text("reverse " + tunnel["role"])
            (ROOT / "etc/systemd/system" / "backpack-openx.service").write_text("[Service]\n")
            if tunnel["role"] == "server" and os.environ.get("STUB_FORWARD"):
                # stand-in for BackPack: relay the probe mapping to the "exit" responder
                local, target = tunnel["ports"].split(",")[-1].split("=")
                subprocess.Popen([sys.executable, str(Path(__file__).resolve().parent / "relay.py"),
                                  local.rsplit(":", 1)[1], target.rsplit(":", 1)[1], str(STATE / "relay.pid")],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        print(base64.b64encode(json.dumps({"ok": True, "body": {}}).encode()).decode())
