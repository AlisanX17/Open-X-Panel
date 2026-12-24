#!/usr/bin/env python3
"""Provision isolated OpenVPN instances for Open X Panel."""

import ipaddress
import os
import secrets
import shutil
import socket
import subprocess
from pathlib import Path

OPENVPN_BIN = "/usr/sbin/openvpn"
EASYRSA_SOURCE = Path("/etc/openvpn/server/easy-rsa")
INSTANCE_ROOT = Path("/etc/openvpn/instances")
AGENT_ROOT = Path("/etc/openx-agent/instances")
STATE_ROOT = Path("/var/lib/openx-agent/instances")
PUBLIC_IP = os.environ.get("OPENX_PUBLIC_IP", "").strip()
AGENT_SCRIPT = "/opt/openx-agent/openx-agent.py"
PANEL_UID = int(os.environ.get("OPENX_SOCKET_UID", "10001"))  # user that runs the panel


def run(args, *, cwd=None, timeout=180):
    return subprocess.run(
        [str(x) for x in args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def occupied_port(port):
    for proto, kind in ((socket.SOCK_DGRAM, socket.IPPROTO_UDP),
                        (socket.SOCK_STREAM, socket.IPPROTO_TCP)):
        s = socket.socket(socket.AF_INET, proto)
        try:
            s.bind(("0.0.0.0", port))
        except OSError:
            return True
        finally:
            s.close()
    return False


def safe_slug(value):
    value = "".join(c.lower() for c in str(value) if c.isalnum() or c in "-_")
    value = value.strip("-_")
    if not value or len(value) > 24:
        raise ValueError("Invalid server name")
    return value


def create_server(server_id, name, port, protocol, subnet):
    """Create one isolated instance. Call only from the privileged local agent."""
    server_id = int(server_id)
    port = int(port)
    protocol = str(protocol).lower()
    network = ipaddress.ip_network(subnet, strict=True)

    if not PUBLIC_IP:
        raise ValueError("OPENX_PUBLIC_IP is not configured")
    if server_id < 2:
        raise ValueError("Server ID must be 2 or greater")
    if not 1024 <= port <= 65535 or port == 1194:
        raise ValueError("Invalid or reserved port")
    if protocol not in ("udp", "tcp"):
        raise ValueError("Protocol must be udp or tcp")
    if network.version != 4 or network.prefixlen > 28 or network.prefixlen < 16:
        raise ValueError("Invalid IPv4 subnet")
    if network.overlaps(ipaddress.ip_network("10.8.0.0/24")):
        raise ValueError("Subnet overlaps the primary server")

    slug = f"ox{server_id}"
    conf_dir = INSTANCE_ROOT / slug
    agent_dir = AGENT_ROOT / slug
    state_dir = STATE_ROOT / slug
    mgmt_port = 20000 + server_id

    if conf_dir.exists() or agent_dir.exists():
        raise ValueError("Instance already exists")
    if occupied_port(port) or occupied_port(mgmt_port):
        raise ValueError("Port is already in use")

    INSTANCE_ROOT.mkdir(parents=True, exist_ok=True)
    AGENT_ROOT.mkdir(parents=True, exist_ok=True)
    STATE_ROOT.mkdir(parents=True, exist_ok=True)

    created = []
    try:
        conf_dir.mkdir(mode=0o711)
        conf_dir.chmod(0o711)
        INSTANCE_ROOT.chmod(0o711)
        created.append(conf_dir)
        agent_dir.mkdir(mode=0o750)
        os.chown(agent_dir, 0, PANEL_UID)
        agent_dir.chmod(0o750)
        created.append(agent_dir)
        state_dir.mkdir(mode=0o750)
        os.chown(state_dir, 0, PANEL_UID)
        os.chmod(state_dir, 0o750)
        (state_dir / "run").mkdir(mode=0o755, exist_ok=True)
        created.append(state_dir)

        easyrsa = conf_dir / "easy-rsa"
        shutil.copytree(EASYRSA_SOURCE, easyrsa, symlinks=False, ignore=shutil.ignore_patterns('pki'))
        run(["./easyrsa", "init-pki"], cwd=easyrsa)
        run(["./easyrsa", "--batch", "build-ca", "nopass"], cwd=easyrsa)
        run(["./easyrsa", "--batch", "build-server-full", "server", "nopass"], cwd=easyrsa)
        run(["./easyrsa", "gen-dh"], cwd=easyrsa, timeout=300)

        run([OPENVPN_BIN, "--genkey", "secret", conf_dir / "tc.key"])

        (conf_dir / "mgmt.pw").write_text(secrets.token_urlsafe(32) + "\n")
        run(["./easyrsa", "gen-crl"], cwd=easyrsa)
        shutil.copy2(easyrsa / "pki/crl.pem", conf_dir / "crl.pem")
        (conf_dir / "ccd").mkdir(mode=0o755)
        (conf_dir / "ccd").chmod(0o755)
        (conf_dir / "crl.pem").chmod(0o644)

        client_proto = "udp" if protocol == "udp" else "tcp-client"
        (conf_dir / "client-common.txt").write_text(
            "client\n"
            "dev tun\n"
            f"proto {client_proto}\n"
            f"remote {PUBLIC_IP} {port}\n"
            "resolv-retry infinite\n"
            "nobind\n"
            "persist-key\n"
            "persist-tun\n"
            "remote-cert-tls server\n"
            "auth-nocache\n"
            "verb 3\n"
        )

        token = secrets.token_urlsafe(48)
        token_file = agent_dir / "token"
        token_file.write_text(token + "\n")
        os.chown(token_file, 0, PANEL_UID)
        token_file.chmod(0o640)

        env_file = agent_dir / "instance.env"
        env_file.write_text(
            f"OPENX_OVPN_DIR={conf_dir}\n"
            f"OPENX_EASYRSA_DIR={easyrsa}\n"
            f"OPENX_STATE_DIR={state_dir}\n"
            f"OPENX_SOCKET={state_dir}/run/agent.sock\n"
            f"OPENX_TOKEN_FILE={token_file}\n"
            f"OPENX_MGMT_PORT={mgmt_port}\n"
            f"OPENX_MGMT_PW_FILE={conf_dir}/mgmt.pw\n"
            f"OPENX_SOCKET_UID={PANEL_UID}\n"
        )
        env_file.chmod(0o600)

        proto = "udp" if protocol == "udp" else "tcp-server"
        config = f"""
port {port}
proto {proto}
dev tun{server_id}
topology subnet
server {network.network_address} {network.netmask}
ca {easyrsa}/pki/ca.crt
cert {easyrsa}/pki/issued/server.crt
key {easyrsa}/pki/private/server.key
dh {easyrsa}/pki/dh.pem
tls-crypt {conf_dir}/tc.key
crl-verify {conf_dir}/crl.pem
keepalive 10 120
persist-key
persist-tun
user nobody
group nogroup
management 127.0.0.1 {mgmt_port} {conf_dir}/mgmt.pw
management-client-user nobody
management-client-group nogroup
client-config-dir {conf_dir}/ccd
status {state_dir}/status.log
verb 3
"""
        config_file = conf_dir / "server.conf"
        config_file.write_text(config.strip() + "\n")
        config_file.chmod(0o600)

        unit = f"""[Unit]
Description=Open X Panel OpenVPN instance {slug}
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
WorkingDirectory={conf_dir}
ExecStart={OPENVPN_BIN} --config {config_file}
Restart=on-failure
RestartSec=3
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_BIND_SERVICE CAP_SETGID CAP_SETUID
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
"""
        unit_path = Path(f"/etc/systemd/system/openx-openvpn-{slug}.service")
        unit_path.write_text(unit)
        created.append(unit_path)

        agent_unit = f"""[Unit]
Description=Open X Panel Agent instance {slug}
After=network.target openx-openvpn-{slug}.service

[Service]
Type=simple
EnvironmentFile={env_file}
ExecStart=/usr/bin/python3 {AGENT_SCRIPT}
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectHome=true
PrivateTmp=true
ProtectSystem=strict
ReadOnlyPaths={agent_dir}
ReadWritePaths={conf_dir} {state_dir}

[Install]
WantedBy=multi-user.target
"""
        agent_unit_path = Path(f"/etc/systemd/system/openx-agent-{slug}.service")
        agent_unit_path.write_text(agent_unit)
        created.append(agent_unit_path)

        # Add only this instance's firewall rules.
        run(["sysctl", "-w", "net.ipv4.ip_forward=1"])
        run(["iptables", "-w", "5", "-I", "INPUT", "1",
             "-p", protocol, "--dport", port, "-j", "ACCEPT"])
        run(["iptables", "-w", "5", "-I", "FORWARD", "1",
             "-s", str(network), "-j", "ACCEPT"])
        run(["iptables", "-w", "5", "-I", "FORWARD", "1",
             "-d", str(network), "-m", "conntrack", "--ctstate", "RELATED,ESTABLISHED", "-j", "ACCEPT"])
        run(["iptables", "-w", "5", "-t", "nat", "-A", "POSTROUTING",
             "-s", str(network), "!", "-d", str(network),
             "-j", "SNAT", "--to-source", PUBLIC_IP])

        run(["systemctl", "daemon-reload"])
        run(["systemctl", "enable", "--now", f"openx-openvpn-{slug}.service"])
        run(["systemctl", "enable", "--now", f"openx-agent-{slug}.service"])

        return {
            "id": server_id,
            "name": str(name),
            "slug": slug,
            "port": port,
            "protocol": protocol,
            "subnet": str(network),
            "management_port": mgmt_port,
            "agent_socket": str(state_dir / "run/agent.sock"),
            "token_file": str(token_file),
            "status": "active",
        }

    except Exception:
        # Never touch the primary server or any pre-existing instance.
        for path in reversed(created):
            try:
                if path.is_file():
                    path.unlink()
                elif path.is_dir():
                    shutil.rmtree(path)
            except OSError:
                pass
        raise
