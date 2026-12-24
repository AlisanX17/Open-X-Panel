#!/usr/bin/env python3
"""Pairing token: everything the relay server needs to build its end of the tunnel.

The token CONTAINS the tunnel secret, so it must be handled like a password.
The checksum detects copy errors; it is not a signature. Secrets travel on
stdin/stdout only, never in argv.
"""
import base64
import hashlib
import ipaddress
import json
import re
import secrets
import sys
import time
import zlib

PREFIX = "openx1"
TTL = 24 * 3600
REVERSE = ("tcp", "tcpmux", "stealth", "pck", "ws", "wsmux", "kcp", "quic", "udp", "xdi")
DIRECT = ("pck", "xdi", "sni")
PORT_RE = re.compile(r"^(\d{1,5})(?:-(\d{1,5}))?(?:=(\d{1,5}))?$")


class PairingError(ValueError):
    pass


def ipv4(value: str) -> str:
    try:
        return str(ipaddress.IPv4Address(value.strip()))
    except (ValueError, AttributeError) as exc:
        raise PairingError(f"invalid IPv4 address: {value!r}") from exc


def port(value) -> int:
    if not str(value).isdigit() or not 1 <= int(value) <= 65535:
        raise PairingError(f"invalid port: {value!r}")
    return int(value)


def parse_ports(text) -> list[str]:
    """Validate optional BackPack service mappings. The tunnel health probe is always automatic."""
    items = text if isinstance(text, list) else [x.strip() for x in str(text).split(",") if x.strip()]
    if not items:
        return []
    seen: set[int] = set()
    for item in items:
        m = PORT_RE.match(str(item))
        if not m or (m[2] and m[3]):
            raise PairingError(f"invalid port mapping: {item!r} (use 443, 8443=2096 or 2000-2010)")
        first, last = port(m[1]), port(m[2] or m[1])
        if m[3]:
            port(m[3])
        if last < first or last - first > 1000:
            raise PairingError(f"invalid port range: {item!r}")
        span = set(range(first, last + 1))
        if span & seen:
            raise PairingError(f"port listed twice: {item!r}")
        seen |= span
    return items


def listen_ranges(mappings: list[str]) -> list[tuple[int, int]]:
    out = []
    for item in mappings:
        m = PORT_RE.match(item)
        out.append((int(m[1]), int(m[2] or m[1])))
    return out


def validate(spec: dict) -> dict:
    try:
        mode, transport = spec["mode"], spec["transport"]
        if mode not in ("reverse", "direct"):
            raise PairingError("mode must be reverse or direct")
        if transport not in (REVERSE if mode == "reverse" else DIRECT):
            raise PairingError(f"transport {transport!r} is not supported in {mode} mode")
        clean = {
            "mode": mode, "transport": transport,
            "relay_ip": ipv4(spec["relay_ip"]), "exit_ip": ipv4(spec["exit_ip"]),
            "tunnel_port": port(spec["tunnel_port"]),
            "ports": parse_ports(spec["ports"]),
            "probe_port": port(spec["probe_port"]),
            "probe_local": port(spec["probe_local"]),
            "secret": str(spec["secret"]),
        }
    except (KeyError, TypeError) as exc:
        raise PairingError("token is missing required fields") from exc
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", clean["secret"]):
        raise PairingError("tunnel secret is malformed")
    if clean["relay_ip"] == clean["exit_ip"]:
        raise PairingError("the two server addresses must differ")
    for first, last in listen_ranges(clean["ports"]):
        if any(first <= p <= last for p in (clean["tunnel_port"], clean["probe_local"])):
            raise PairingError("a forwarded port collides with the tunnel or probe port")
    if clean["tunnel_port"] in (clean["probe_port"], clean["probe_local"]):
        raise PairingError("the tunnel port collides with the private health probe port")
    return clean


def _pick(first: int, *avoid) -> int:
    taken = {str(value) for value in avoid}
    while True:
        value = first + secrets.randbelow(5000)
        if str(value) not in taken:
            return value


def repick(spec: dict, field: str, *avoid) -> dict:
    """Move one private probe port away from a port that is already in use."""
    first = {"probe_local": 20000, "probe_port": 25000}[field]
    return validate(dict(spec, **{field: _pick(first, spec["tunnel_port"], spec[field], *avoid)}))


def new_spec(mode, transport, relay_ip, exit_ip, tunnel_port, ports, previous: dict | None = None) -> dict:
    previous = previous or {}
    return validate({
        "mode": mode, "transport": transport, "relay_ip": relay_ip, "exit_ip": exit_ip,
        "tunnel_port": tunnel_port, "ports": ports,
        "probe_local": previous["probe_local"] if str(previous.get("probe_local", tunnel_port)) != str(tunnel_port)
        else _pick(20000, tunnel_port),
        "probe_port": previous["probe_port"] if str(previous.get("probe_port", tunnel_port)) != str(tunnel_port)
        else _pick(25000, tunnel_port),
        "secret": previous.get("secret") or secrets.token_urlsafe(48),
    })


def _checksum(body: str) -> str:
    return hashlib.sha256(body.encode()).hexdigest()[:16]


def encode(spec: dict, now: float | None = None) -> str:
    data = dict(validate(spec), exp=int(now or time.time()) + TTL)
    body = base64.urlsafe_b64encode(zlib.compress(json.dumps(data, sort_keys=True).encode(), 9)).decode().rstrip("=")
    return f"{PREFIX}.{body}.{_checksum(body)}"


def decode(token: str, now: float | None = None) -> dict:
    parts = "".join(token.split()).split(".")
    if len(parts) != 3 or parts[0] != PREFIX or len(parts[1]) > 8192:
        raise PairingError("not an Open X pairing token")
    body = parts[1]
    if _checksum(body) != parts[2]:
        raise PairingError("token is corrupted or incomplete")
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
        data = json.loads(zlib.decompressobj().decompress(raw, 65536))
        expires = int(data["exp"])
    except (ValueError, KeyError, TypeError, zlib.error) as exc:
        raise PairingError("token cannot be decoded") from exc
    if (now or time.time()) > expires:
        raise PairingError("token has expired; print a new one on the exit server: install.sh token")
    return validate(data)


def main(argv: list[str]) -> int:
    """new|encode|decode|get|ranges — JSON/token on stdin, result on stdout."""
    cmd = argv[0] if argv else ""
    try:
        if cmd == "new":  # args: mode transport relay exit tunnel_port ports; stdin: previous spec or empty
            previous = sys.stdin.read().strip()
            print(json.dumps(new_spec(*argv[1:7], previous=json.loads(previous) if previous else None)))
        elif cmd == "encode":
            print(encode(json.load(sys.stdin)))
        elif cmd == "decode":
            print(json.dumps(decode(sys.stdin.read())))
        elif cmd == "relay":
            spec = validate(json.load(sys.stdin))
            spec["ports"] = []
            print(json.dumps(spec, sort_keys=True))
        elif cmd == "repick":  # args: field [ports to avoid]
            print(json.dumps(repick(validate(json.load(sys.stdin)), *argv[1:]), sort_keys=True))
        elif cmd == "get":
            value = json.load(sys.stdin)[argv[1]]
            print(",".join(value) if isinstance(value, list) else value)
        elif cmd == "ranges":
            for first, last in listen_ranges(parse_ports(json.load(sys.stdin)["ports"])):
                print(f"{first}:{last}" if last > first else first)
        else:
            raise PairingError("unknown command")
    except (PairingError, ValueError) as exc:
        print(f"pairing: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
