#!/usr/bin/env python3
"""End-to-end tunnel check.

The exit server answers an HMAC challenge on a private port; the relay server
sends the challenge into its local end of the tunnel. A correct answer proves
that bytes crossed BackPack in both directions to the intended peer.
"""
import hashlib
import hmac
import os
import secrets
import socket
import socketserver
import threading
import time


def key_from_secret(secret: str) -> str:
    return hmac.new(secret.encode(), b"openx-probe-v1", hashlib.sha256).hexdigest()


def answer(key: str, nonce: str) -> str:
    return hmac.new(key.encode(), nonce.encode(), hashlib.sha256).hexdigest()


class Handler(socketserver.StreamRequestHandler):
    timeout = 10

    def handle(self):
        nonce = self.rfile.readline(128).decode("ascii", "replace").strip()
        if len(nonce) == 32:
            self.wfile.write((answer(self.server.key, nonce) + "\n").encode())


def free_bind(sock: socket.socket) -> None:
    # IP_FREEBIND: a tunnel address may not exist yet when the service starts.
    sock.setsockopt(socket.IPPROTO_IP, getattr(socket, "IP_FREEBIND", 15), 1)


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True

    def server_bind(self):
        free_bind(self.socket)
        super().server_bind()


class UdpHandler(socketserver.BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        nonce = data[:128].decode("ascii", "replace").strip()
        if len(nonce) == 32:
            sock.sendto((answer(self.server.key, nonce) + "\n").encode(), self.client_address)


class UdpServer(socketserver.UDPServer):
    allow_reuse_address = True

    def server_bind(self):
        free_bind(self.socket)
        super().server_bind()


def check_udp(host: str, port: int, key: str, timeout: float = 5) -> bool:
    nonce = secrets.token_hex(16)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.connect((host, port))
            sock.send((nonce + "\n").encode())
            reply = sock.recv(256).strip()
    except OSError:
        return False
    return hmac.compare_digest(reply, answer(key, nonce).encode())


def check(host: str, port: int, key: str, timeout: float = 5) -> bool:
    nonce = secrets.token_hex(16)
    try:
        with socket.create_connection((host, port), timeout=timeout) as conn:
            conn.settimeout(timeout)
            conn.sendall((nonce + "\n").encode())
            reply = conn.makefile("r", encoding="ascii", errors="replace").readline(128).strip()
    except OSError:
        return False
    return hmac.compare_digest(reply.encode(), answer(key, nonce).encode())


def wait(port: int, key: str, seconds: int, udp: bool = False) -> bool:
    deadline = time.monotonic() + seconds
    while True:
        if (check_udp if udp else check)("127.0.0.1", port, key):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(3)


def main() -> None:
    address = (os.environ.get("OPENX_PROBE_BIND", "127.0.0.1"), int(os.environ["OPENX_PROBE_PORT"]))
    server, udp = Server(address, Handler), UdpServer(address, UdpHandler)
    server.key = udp.key = os.environ["OPENX_PROBE_KEY"]
    threading.Thread(target=udp.serve_forever, daemon=True).start()
    server.serve_forever()


if __name__ == "__main__":
    main()
