#!/usr/bin/env python3
"""Build one end of the BackPack tunnel from a pairing spec (JSON on stdin).

reverse: applied through BackPack's own `node exec` API (BackPack owns the unit).
direct:  BackPack v2.0.0 `[l3]` config, validated with `backpack check`, run by our unit.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent.parent / "backend" / "app")]

from backpack_protocol import decode_response, encode_request  # noqa: E402
import probe  # noqa: E402

NAME = "openx"
ROOT = os.environ.get("OPENX_ROOT", "")
BACKPACK = "backpack"
CONFIG = Path(f"{ROOT}/etc/backpack/{NAME}.toml")
TUN_IP = {"exit": "10.10.0.2", "relay": "10.10.0.1"}


def node(op: str, body: dict | None = None):
    run = subprocess.run([BACKPACK, "node", "exec", "-"], input=encode_request(op, body),
                         capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        raise ValueError((run.stderr or run.stdout).strip()[-400:] or "backpack node exec failed")
    return decode_response(run.stdout)


def routed(spec: dict) -> bool:
    """TUN carriers forward to the peer's tunnel address; the others to the far loopback."""
    return spec["mode"] == "direct" and spec["transport"] != "pck"


def probe_mapping(spec: dict) -> str:
    target = str(spec["probe_port"]) if routed(spec) else f"127.0.0.1:{spec['probe_port']}"
    return f"127.0.0.1:{spec['probe_local']}={target}"


def reverse_body(spec: dict, role: str) -> dict:
    relay = role == "relay"
    return {"kind": "reverse", "tunnel": {
        "role": "server" if relay else "client",
        "transport": spec["transport"],
        "name": NAME,
        "tunnelPort": str(spec["tunnel_port"]),
        "serverAddr": "" if relay else spec["relay_ip"],
        "token": spec["secret"],
        "ports": ",".join(spec["ports"] + [probe_mapping(spec)]) if relay else "",
        "preset": "balance",
    }}


def direct_toml(spec: dict, role: str) -> str:
    relay = role == "relay"
    q = json.dumps  # values are validated ASCII: JSON strings/arrays are valid TOML
    address = f"{spec['exit_ip']}:{spec['tunnel_port']}" if relay else f"0.0.0.0:{spec['tunnel_port']}"
    lines = ["# Managed by Open X Panel installer", "[l3]",
             f"mode = {q('dial' if relay else 'listen')}", f"carrier = {q(spec['transport'])}",
             f"addr = {q(address)}", f"token = {q(spec['secret'])}"]
    if routed(spec):
        lines += [f"local_ip = {q(TUN_IP[role] + '/30')}",
                  f"peer_ip = {q(TUN_IP['relay' if role == 'exit' else 'exit'])}"]
    if relay:
        lines.append("ports = " + q(spec["ports"] + [probe_mapping(spec)]))
    return "\n".join(lines) + "\n"


def apply(spec: dict, role: str) -> None:
    if spec["mode"] == "reverse":
        node("apply", reverse_body(spec, role))
        result = node("restart", {"name": NAME})
        if isinstance(result, dict) and result.get("active") is False:
            raise ValueError("BackPack applied the tunnel, but its service is not running")
        return
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(CONFIG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(direct_toml(spec, role))
    os.chmod(CONFIG, 0o600)
    run = subprocess.run([BACKPACK, "check", "-c", str(CONFIG)], capture_output=True, text=True, timeout=60)
    if run.returncode != 0:
        raise ValueError("BackPack rejected the direct tunnel config: " + (run.stdout + run.stderr)[-400:])


def main(argv: list[str]) -> int:
    """apply <role> | verify <seconds> | probe-env"""
    spec = json.load(sys.stdin)
    try:
        if argv[0] == "apply":
            apply(spec, argv[1])
        elif argv[0] == "verify":
            if not probe.wait(spec["probe_local"], probe.key_from_secret(spec["secret"]), int(argv[1]),
                              udp=spec["transport"] == "udp"):
                return 1
        elif argv[0] == "probe-env":
            print(f"OPENX_PROBE_BIND={TUN_IP['exit'] if routed(spec) else '127.0.0.1'}\n"
                  f"OPENX_PROBE_PORT={spec['probe_port']}\nOPENX_PROBE_KEY={probe.key_from_secret(spec['secret'])}")
        else:
            raise ValueError("unknown command")
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"tunnel: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
