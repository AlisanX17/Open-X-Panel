"""Installer tests. System commands are stubbed: this does NOT test BackPack, systemd, Nginx or Certbot."""
import hashlib
import json
import os
import pty
import select
import shutil
import signal
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path[:0] = [str(REPO / "installer/py"), str(REPO / "backend/app")]
import pairing  # noqa: E402
import probe  # noqa: E402
import tunnel  # noqa: E402

RELAY, EXIT = "192.0.2.10", "198.51.100.20"
STUBS = ("apt-get", "systemctl", "ufw", "certbot", "nginx", "getent", "curl", "id", "useradd", "groupadd", "fuser",
         "chown", "ip", "ss", "sshd", "sysctl", "modprobe", "openssl", "openvpn")


def fake_release(folder, binary_text):
    """A release archive plus SHA256SUMS, as BackPack publishes them."""
    arch = {"x86_64": "amd64", "aarch64": "arm64"}[os.uname().machine]
    folder.mkdir(exist_ok=True)
    asset = folder / f"backpack_linux_{arch}.tar.gz"
    (folder / "backpack").write_text(binary_text)
    (folder / "backpack").chmod(0o755)
    with tarfile.open(asset, "w:gz") as tar:
        tar.add(folder / "backpack", "backpack")
    (folder / "SHA256SUMS").write_text(f"{hashlib.sha256(asset.read_bytes()).hexdigest()}  {asset.name}\n")
    return folder


def spec(mode="reverse", transport="tcp", ports="443,9000-9002"):
    return pairing.new_spec(mode, transport, RELAY, EXIT, 3080, ports)


class Units(unittest.TestCase):
    def test_token_round_trip_expiry_and_corruption(self):
        s = spec()
        token = pairing.encode(s, now=1000)
        self.assertEqual(pairing.decode(token, now=1001), s)
        for bad, when in ((token, 1000 + pairing.TTL + 1), (token[:-1] + "x", 1001), (token[:20] + token[21:], 1001), ("hi", 1)):
            with self.assertRaises(pairing.PairingError):
                pairing.decode(bad, now=when)

    def test_rejects_unsafe_input(self):
        for ports in ("", "0", "70000", "80;rm", "10-5", "443,443", "1-9000", "3080"):
            with self.subTest(ports=ports), self.assertRaises(pairing.PairingError):
                spec(ports=ports)
        with self.assertRaises(pairing.PairingError):
            spec("direct", "tcp")

    def test_reinstall_keeps_secret(self):
        first = spec()
        again = pairing.new_spec("direct", "pck", RELAY, EXIT, 3080, "443", previous=first)
        self.assertEqual(again["secret"], first["secret"])

    def test_tunnel_definitions(self):
        s = spec()
        self.assertEqual(tunnel.reverse_body(s, "exit")["tunnel"]["serverAddr"], RELAY)
        self.assertEqual(tunnel.reverse_body(s, "exit")["tunnel"]["ports"], "")
        self.assertIn("127.0.0.1:", tunnel.reverse_body(s, "relay")["tunnel"]["ports"])
        pck = spec("direct", "pck")
        self.assertIn('mode = "listen"', tunnel.direct_toml(pck, "exit"))
        self.assertNotIn("local_ip", tunnel.direct_toml(pck, "relay"))
        self.assertIn(f'addr = "{EXIT}:3080"', tunnel.direct_toml(pck, "relay"))
        self.assertIn('peer_ip = "10.10.0.2"', tunnel.direct_toml(spec("direct", "xdi"), "relay"))

    def test_probe_needs_the_right_key(self):
        with probe.Server(("127.0.0.1", 0), probe.Handler) as server:
            server.key = "k"
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.assertTrue(probe.check("127.0.0.1", server.server_address[1], "k"))
            self.assertFalse(probe.check("127.0.0.1", server.server_address[1], "other"))
            server.shutdown()


class BackPackInstall(unittest.TestCase):
    def install(self, tamper=False):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        fake_release(root, "#!/bin/sh\n")
        if tamper:
            sums = root / "SHA256SUMS"
            sums.write_text("0" * 64 + sums.read_text()[64:])
        env = dict(os.environ, OPENX_ROOT=str(root / "fs"), BACKPACK_ASSETS=str(root))
        run = subprocess.run(["bash", str(REPO / "backend/remote/install-backpack.sh")], env=env, capture_output=True)
        return run.returncode, root / "fs/usr/local/bin/backpack"

    @unittest.skipIf(shutil.which("backpack"), "a real BackPack is installed")
    def test_verified_archive_only(self):
        code, binary = self.install()
        self.assertEqual(code, 0)
        self.assertTrue(os.access(binary, os.X_OK))
        code, binary = self.install(tamper=True)
        self.assertNotEqual(code, 0)
        self.assertFalse(binary.exists())


class Flows(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        for d in ("stub", "bin", "etc/systemd/system", "etc/nginx/sites-available", "etc/nginx/sites-enabled",
                  "run/systemd/system", "usr/local/sbin"):
            (self.root / d).mkdir(parents=True)
        (self.root / "etc/os-release").write_text('ID=ubuntu\nVERSION_ID="24.04"\n')
        easyrsa = self.root / "usr/share/easy-rsa/easyrsa"
        easyrsa.parent.mkdir(parents=True)
        easyrsa.write_text("#!/bin/sh\nmkdir -p pki/issued pki/private\nprintf cert > pki/crl.pem\n")
        easyrsa.chmod(0o755)
        for name in STUBS:
            (self.root / "bin" / name).symlink_to(HERE / "stubs.py")
        os.chmod(HERE / "stubs.py", 0o755)
        (self.root / "stub/backpack").symlink_to(HERE / "stubs.py")
        self.backpack = f'#!/bin/sh\nexec "{self.root}/stub/backpack" "$@"\n'
        fake_release(self.root / "release", self.backpack)
        python = self.root / "python"
        python.write_text(f'''#!/bin/sh
if [ "$1 $2" = "-m venv" ]; then mkdir -p "$3/bin"; printf '#!/bin/sh\\nexit ${{STUB_PIP_RC:-0}}\\n' > "$3/bin/pip"; chmod +x "$3/bin/pip"; exit 0; fi
exec {sys.executable} "$@"
''')
        python.chmod(0o755)
        self.addCleanup(self.stop_relay)

    def stop_relay(self):
        pid = self.root / "stub/relay.pid"
        if pid.exists():
            try:
                os.kill(int(pid.read_text()), signal.SIGTERM)
            except ProcessLookupError:
                pass
            pid.unlink()

    def run_installer(self, script, *args, **extra):
        env = dict(os.environ, PATH=f"{self.root}/usr/local/bin:{self.root}/bin:{os.environ['PATH']}", OPENX_ROOT=str(self.root),
                   BACKPACK_ASSETS=str(self.root / "release"), OPENX_IF_INET6="/dev/null", OPENX_PYTHON=str(self.root / "python"), OPENX_NONINTERACTIVE="1", OPENX_SETTLE_SECONDS="0",
                   OPENX_RELAY_IP=RELAY, OPENX_EXIT_IP=EXIT, OPENX_DOMAIN="s.example.com",
                   OPENX_VERIFY_SECONDS="6", OPENX_HEALTH_TRIES="1")
        env.update(extra)
        return subprocess.run(["bash", str(REPO / script), *args], env=env, capture_output=True, text=True, timeout=120)

    def exit(self, **extra):
        opts = dict(STUB_DNS=EXIT, OPENX_PORTS="443,8443", OPENX_BBR="y")
        opts.update(extra)
        return self.run_installer("install.sh", OPENX_ROLE="2", **opts)

    def relay(self, token, **extra):
        path = self.root / "token"
        path.write_text(token)
        opts = dict(STUB_DNS=RELAY, OPENX_TOKEN_FILE=str(path), STUB_FORWARD="1")
        opts.update(extra)
        return self.run_installer("install.sh", OPENX_ROLE="1", **opts)

    def test_relay_installs_local_openvpn_and_agent(self):
        exit_result = self.exit()
        self.assertEqual(exit_result.returncode, 0, exit_result.stderr)
        token = exit_result.stdout.strip()
        relay_result = self.relay(token)
        self.assertEqual(relay_result.returncode, 0, relay_result.stderr)
        root = self.root
        conf = (root / "etc/openvpn/server/server.conf").read_text()
        self.assertIn("port 1194", conf)
        self.assertIn("management 127.0.0.1 7505", conf)
        self.assertTrue((root / "etc/systemd/system/openx-local-openvpn.service").exists())
        self.assertTrue((root / "etc/systemd/system/openx-local-vpn-firewall.service").exists())
        agent_unit = (root / "etc/systemd/system/openx-agent.service").read_text()
        self.assertIn("OPENX_MGMT_PORT=7505", agent_unit)
        token_path = root / "etc/openx-agent/token"
        self.assertEqual(token_path.stat().st_mode & 0o777, 0o600)
        db = sqlite3.connect(root / "var/lib/openx/panel/openx.db")
        self.assertEqual(db.execute("SELECT port,protocol,subnet,management_port FROM vpn_servers WHERE id=1").fetchone(),
                         (1194, "udp", "10.8.0.0/24", 7505))
        db.close()

    def test_relay_chooses_free_openvpn_port_when_default_is_busy(self):
        exit_result = self.exit()
        self.assertEqual(exit_result.returncode, 0, exit_result.stderr)
        relay_result = self.relay(exit_result.stdout.strip(), STUB_VPN_PORT1194_BUSY="1")
        self.assertEqual(relay_result.returncode, 0, relay_result.stderr)
        self.assertIn("port 1195", (self.root / "etc/openvpn/server/server.conf").read_text())
        self.assertIn("UDP/1194 is occupied; selected free OpenVPN port 1195/udp", relay_result.stderr)
        db = sqlite3.connect(self.root / "var/lib/openx/panel/openx.db")
        self.assertEqual(db.execute("SELECT port FROM vpn_servers WHERE id=1").fetchone()[0], 1195)
        db.close()

    def units(self):
        return json.loads((self.root / "stub/units").read_text())

    def rules(self):
        path = self.root / "stub/ufw"
        return json.loads(path.read_text()) if path.exists() else []

    def test_outside_install_reinstall_and_token(self):
        first = self.exit()
        self.assertEqual(first.returncode, 0, first.stderr)
        s = pairing.decode(first.stdout.strip())
        self.assertEqual((s["mode"], s["transport"]), ("reverse", "tcp"))
        self.assertNotIn(s["secret"], first.stderr + (self.root / "stub/calls.log").read_text())
        self.assertEqual((self.root / "etc/openx/tunnel.json").stat().st_mode & 0o777, 0o600)
        self.assertFalse((self.root / "etc/nginx/sites-available/openx.conf").exists())
        again = self.exit()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(pairing.decode(again.stdout.strip())["secret"], s["secret"])
        self.assertEqual(len(self.rules()), len(set(self.rules())))
        installed = self.run_installer(str(self.root / "opt/openx/current/install.sh"), OPENX_ROLE="exit",
                                       STUB_DNS=EXIT, OPENX_PORTS="443,8443", OPENX_BBR="n")
        self.assertEqual(installed.returncode, 0, installed.stderr)
        printed = self.run_installer("install.sh", "token")
        self.assertEqual(pairing.decode(printed.stdout.strip())["secret"], s["secret"])

    def test_failed_first_install_is_rolled_back(self):
        result = self.exit(STUB_FAIL_CMD="systemctl enable openx-probe.service")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Rollback finished", result.stderr)
        self.assertNotIn("rollback step failed", result.stderr)
        for path in ("etc/openx/tunnel.json", "etc/openx/probe.env", "etc/systemd/system/openx-probe.service",
                     "etc/systemd/system/backpack-openx.service", "etc/nginx/sites-available/openx.conf",
                     "etc/nginx/sites-enabled/openx.conf", "etc/backpack", "opt/openx/current"):
            self.assertFalse((self.root / path).exists() or (self.root / path).is_symlink(), path)
        self.assertEqual(self.rules(), [])
        self.assertFalse(self.units()["openx-probe.service"]["active"])

    def test_failed_reinstall_restores_previous_version(self):
        token = self.both()
        self.assertEqual(self.relay(token).returncode, 0)
        files = ["etc/openx/tunnel.json", "etc/nginx/sites-available/openx.conf", "etc/openx/firewall.rules"]
        before = {f: (self.root / f).read_text() for f in files}
        release, rules = os.readlink(self.root / "opt/openx/current"), sorted(self.rules())
        result = self.relay(token, STUB_FAIL_CMD="systemctl enable --now certbot.timer")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual({f: (self.root / f).read_text() for f in files}, before)
        self.assertEqual(os.readlink(self.root / "opt/openx/current"), release)
        self.assertEqual(sorted(self.rules()), rules)
        self.assertTrue(self.units()["openx-panel.service"]["active"])

    def both(self, **extra):
        """Exit install, then a fresh root for the relay server with a live probe responder."""
        first = self.exit(OPENX_MODE="reverse", **extra)
        self.assertEqual(first.returncode, 0, first.stderr)
        token = first.stdout.strip()
        s = pairing.decode(token)
        server = probe.Server(("127.0.0.1", s["probe_port"]), probe.Handler)
        server.key = probe.key_from_secret(s["secret"])
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.setUp()
        return token

    def test_relay_detects_settings_verifies_and_installs_panel(self):
        token = self.both()
        result = self.relay(token)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("reverse / tcp", result.stderr)
        self.assertIn("data crossed", result.stderr)
        env = (self.root / "etc/openx/panel.env").read_text()
        self.assertIn("ALLOWED_HOSTS=s.example.com", env)
        self.assertEqual((self.root / "etc/openx/panel.env").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.root / "etc/openx/keys/node-encryption.key").stat().st_mode & 0o777, 0o640)
        self.assertTrue(self.units()["openx-panel.service"]["active"])
        self.assertIn(f"from {EXIT} to any port 3080 proto tcp", self.rules())
        self.assertIn("listen 2443 ssl", (self.root / "etc/nginx/sites-available/openx.conf").read_text())
        self.assertIn("listen 80", (self.root / "etc/nginx/sites-available/openx.conf").read_text())
        self.assertIn("80/tcp", self.rules())
        calls = (self.root / "stub/calls.log").read_text()
        self.assertIn("--webroot", calls)
        self.assertTrue(self.units().get("certbot.timer", {}).get("enabled", False))
        self.assertTrue((self.root / "opt/openx/current/web/index.html").exists())
        self.stop_relay()
        key = (self.root / "etc/openx/keys/node-encryption.key").read_bytes()
        again = self.relay(token)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual((self.root / "etc/openx/panel.env").read_text(), env)
        self.assertEqual((self.root / "etc/openx/keys/node-encryption.key").read_bytes(), key)
        removed = self.run_installer("uninstall.sh", OPENX_REMOVE="y")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertEqual(self.rules(), [])
        self.assertTrue((self.root / "etc/openx/panel.env").exists())
        self.assertFalse((self.root / "opt/openx").exists())

    def test_relay_rolls_back_when_tunnel_or_dependencies_fail(self):
        token = self.both()
        for extra, message in ((dict(STUB_FORWARD=""), "No answer through the tunnel"),
                               (dict(STUB_PIP_RC="1"), "pip install failed")):
            with self.subTest(message=message):
                result = self.relay(token, **extra)
                self.stop_relay()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertNotIn("rollback step failed", result.stderr)
                self.assertFalse((self.root / "etc/openx/panel.env").exists())
                self.assertFalse((self.root / "etc/systemd/system/openx-panel.service").exists())
                self.assertEqual(self.rules(), [])

    def test_http01_renews_automatically(self):
        token = self.both()
        result = self.relay(token)
        self.assertEqual(result.returncode, 0, result.stderr)
        renewal = self.root / "etc/letsencrypt/renewal/s.example.com.conf"
        self.assertEqual(renewal.read_text(), "authenticator = webroot\n")
        self.assertTrue(self.units().get("certbot.timer", {}).get("enabled", False))

    def test_existing_dns_certificate_is_migrated_to_http01(self):
        token = self.both()
        live = self.root / "etc/letsencrypt/live/s.example.com"
        live.mkdir(parents=True)
        (live / "fullchain.pem").write_text("old cert")
        (live / "privkey.pem").write_text("old key")
        renewal = self.root / "etc/letsencrypt/renewal/s.example.com.conf"
        renewal.parent.mkdir(parents=True)
        renewal.write_text("authenticator = dns-cloudflare\n")
        result = self.relay(token)
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = (self.root / "stub/calls.log").read_text()
        self.assertIn("--force-renewal", calls)
        self.assertIn("--webroot", calls)
        self.assertEqual(renewal.read_text(), "authenticator = webroot\n")

    def test_port80_listener_is_stopped_before_http01(self):
        token = self.both()
        result = self.relay(token, STUB_PORT80_BUSY="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("fuser -k -TERM 80/tcp", (self.root / "stub/calls.log").read_text())

    def test_external_certbot_validation_runs_when_local_probe_fails(self):
        token = self.both()
        result = self.relay(token, STUB_ACME_PROBE_FAIL="1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Continuing to Certbot", result.stderr)
        self.assertIn("--webroot", (self.root / "stub/calls.log").read_text())

    def test_imports_previous_docker_installation(self):
        token = self.both()
        app = self.root / "opt/open-x-panel"
        volume = self.root / "var/lib/docker/volumes/open-x-panel_openx-data/_data"
        key = self.root / "etc/openx-backpack"
        for d in (app, volume, key):
            d.mkdir(parents=True)
        (app / ".env").write_text("ADMIN_USERNAME='boss'\nADMIN_PASSWORD='pa\\'ss-word-long-enough'\nSESSION_SECRET='" + "s" * 40 + "'\n")
        (app / "docker-compose.yml").write_text("services: {}\n")
        (key / "node-encryption.key").write_bytes(b"k" * 32)
        db = sqlite3.connect(volume / "openx.db")
        db.execute("CREATE TABLE marker(v)")
        db.execute("INSERT INTO marker VALUES('old')")
        db.commit()
        db.close()
        result = self.relay(token)
        self.assertEqual(result.returncode, 0, result.stderr)
        env = (self.root / "etc/openx/panel.env").read_text()
        self.assertIn('ADMIN_USERNAME="boss"', env)
        self.assertIn('ADMIN_PASSWORD="pa\'ss-word-long-enough"', env)
        self.assertEqual((self.root / "etc/openx/keys/node-encryption.key").read_bytes(), b"k" * 32)
        new = sqlite3.connect(self.root / "var/lib/openx/panel/openx.db")
        self.assertEqual(new.execute("SELECT v FROM marker").fetchone()[0], "old")
        new.close()
        self.assertTrue((volume / "openx.db").exists())

    def test_menu_asks_which_server_first(self):
        env = dict(os.environ, PATH=f"{self.root}/bin:{os.environ['PATH']}", OPENX_ROOT=str(self.root))
        run = subprocess.run(["bash", str(REPO / "install.sh")], env=env, input="3\n", capture_output=True, text=True, timeout=30)
        self.assertIn("1) relay", run.stderr)
        self.assertIn("2) exit", run.stderr)
        self.assertIn("Choose 1 (relay) or 2 (exit)", run.stderr)
        self.assertFalse((self.root / "stub/units").exists())

    def test_curl_pipe_downloads_project_and_asks_on_the_terminal(self):
        tarball = self.root / "src.tar.gz"
        with tarfile.open(tarball, "w:gz") as tar:
            for name in ("install.sh", "uninstall.sh", "installer"):
                tar.add(REPO / name, "repo-branch/" + name)
        env = dict(os.environ, PATH=f"{self.root}/bin:{os.environ['PATH']}", OPENX_ROOT=str(self.root),
                   STUB_TARBALL=str(tarball))
        pid, terminal = pty.fork()  # gives the child a real /dev/tty, as in an SSH session
        if pid == 0:
            os.chdir("/")
            os.execvpe("bash", ["bash", "-c", f"cat '{REPO}/install.sh' | bash"], env)
        output, answered = b"", False
        try:
            while True:
                self.assertTrue(select.select([terminal], [], [], 20)[0], output)
                chunk = os.read(terminal, 4096)
                if not chunk:
                    break
                output += chunk
                if not answered and b"Select 1 or 2" in output:
                    os.write(terminal, b"3\n")
                    answered = True
        except OSError:  # the terminal closes when the installer exits
            pass
        os.waitpid(pid, 0)
        os.close(terminal)
        self.assertIn(b"Which server are you on now?", output)
        self.assertIn(b"Choose 1 (relay) or 2 (exit)", output)

    def previous_backpack(self):
        files = {"usr/local/bin/backpack": self.backpack + "# previous\n",
                 "etc/backpack/mine.toml": "old tunnel\n",
                 "etc/systemd/system/backpack-mine.service": "[Service]\n"}
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text(text)
        (self.root / "usr/local/bin/backpack").chmod(0o755)
        (self.root / "stub/units").write_text(json.dumps({"backpack-mine.service": {"active": True, "enabled": True}}))
        return files

    def test_previous_backpack_is_replaced(self):
        files = self.previous_backpack()
        result = self.exit()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "usr/local/bin/backpack").read_text(), self.backpack)
        for name in ("etc/backpack/mine.toml", "etc/systemd/system/backpack-mine.service"):
            self.assertFalse((self.root / name).exists(), name)
        kept = next((self.root / "var/lib/openx").glob("backpack-old-*"))
        self.assertEqual((kept / "etc-backpack/mine.toml").read_text(), files["etc/backpack/mine.toml"])
        self.assertFalse(self.units()["backpack-mine.service"]["active"])
        # a second run must not wipe the tunnel Open X itself created
        again = self.exit()
        self.assertNotIn("Removing the previous", again.stderr)

    def test_previous_backpack_survives_a_failed_install(self):
        for extra in (dict(BACKPACK_ASSETS="/nonexistent"), dict(STUB_FAIL_CMD="systemctl enable openx-probe.service")):
            with self.subTest(extra=extra):
                files = self.previous_backpack()
                result = self.exit(**extra)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("rollback step failed", result.stderr)
                for name, text in files.items():
                    self.assertEqual((self.root / name).read_text(), text, name)
                unit = self.units()["backpack-mine.service"]
                self.assertTrue(unit["active"] and unit["enabled"])

    def test_wrong_ip_changes_nothing(self):
        token = pairing.encode(spec())
        result = self.relay(token, OPENX_RELAY_IP="192.0.2.99")
        self.assertIn("do not match", result.stderr)
        self.assertFalse((self.root / "stub/units").exists())

    def test_direct_mode_uses_own_unit(self):
        result = self.exit(OPENX_MODE="direct", OPENX_TRANSPORT="pck")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('carrier = "pck"', (self.root / "etc/backpack/openx.toml").read_text())
        self.assertTrue(self.units()["openx-tunnel.service"]["active"])
        self.assertIn(f"from {RELAY} to any port 3080 proto tcp", self.rules())


if __name__ == "__main__":
    unittest.main()
