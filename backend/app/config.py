import os
from pathlib import Path

APP_VERSION = "2.0.4"

DATA_DIR = Path(os.getenv("DATA_DIR", "./data"))
DB_PATH = DATA_DIR / "openx.db"
BACKUP_DIR = DATA_DIR / "backups"
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
BACKPACK_KEY_FILE = Path(os.getenv("BACKPACK_KEY_FILE", "/etc/openx/keys/node-encryption.key"))

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
SESSION_SECRET = os.getenv("SESSION_SECRET", "")
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "true").lower() == "true"
ALLOWED_HOSTS = [x.strip() for x in os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if x.strip()]
# Behind Cloudflare Tunnel the real client IP is in CF-Connecting-IP.
TRUST_CF_HEADER = os.getenv("TRUST_CF_HEADER", "false").lower() == "true"
# Optional: serve the static frontend from the API process (off by default; Nginx does it).
FRONTEND_DIR = os.getenv("FRONTEND_DIR", "")

# Host agent (see /agent): reached over a Unix socket.
AGENT_SOCKET = os.getenv("AGENT_SOCKET", "/var/lib/openx-agent/run/agent.sock")
AGENT_INSTANCES_DIR = Path(os.getenv("AGENT_INSTANCES_DIR", "/var/lib/openx-agent/instances"))
AGENT_CONFIGS_DIR = Path(os.getenv("AGENT_CONFIGS_DIR", "/etc/openx-agent/instances"))
AGENT_TOKEN = os.getenv("AGENT_TOKEN", "")
WORKER_ENABLED = os.getenv("WORKER_ENABLED", "true").lower() == "true"
WORKER_SECONDS = int(os.getenv("WORKER_SECONDS", "15"))

CSRF_HEADER_VALUE = "OpenXPanel"
MIN_PASSWORD_LENGTH = 12

ROLES = ("admin", "operator")
ORDER_STATUSES = ("active", "inactive", "expired")
PAYMENT_STATUSES = ("success", "failed", "pending")

DEFAULT_SETTINGS = {
    "panel_name": "Open X Panel",
    "timezone": "UTC",
    "accent_color": "#ff8a24",
    "logo": "",
    "currency_label": "تومان",
    "session_hours": "8",
    "max_login_attempts": "8",
    "lockout_minutes": "5",
}
