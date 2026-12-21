#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

if [[ "${1:-}" == "--uninstall" ]]; then
  curl -fsSL "https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-one-command/uninstall-one-command.sh" | bash
  exit $?
fi

# Open X Panel + BackPack guided two-server installer.
# Run once on Iran (panel + Iran endpoint), then once on outside (Kharej endpoint).
BP_REF="v2.0.0"
BP_INSTALL_URL="https://raw.githubusercontent.com/AminMGMT/BackPack/${BP_REF}/install.sh"
PANEL_INSTALL_URL="https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/release/v2.0.0-one-command/install-panel.sh"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

purple_logo(){
  local p='\033[1;38;5;141m' r='\033[0m'
  printf '\n%b' "$p"
  printf '   ____                   __  __                  \n'
  printf '  / __ \\____  ___  ____  / /_/ /_  ____  ____    \n'
  printf ' / / / / __ \\/ _ \\/ __ \/ __/ __ \/ __ \/ __ \\   \n'
  printf '/ /_/ / /_/ /  __/ / / / /_/ / /_/ / /_/ / / / /  \n'
  printf '\\____/ .___/\\___/_/ /_/\\__/_/ /_/\\____/_/ /_/   \n'
  printf '    /_/                                           \n'
  printf '          OPEN X PANEL  |  V2.0.0\n'
  printf '       IRAN + GLOBAL TUNNEL MANAGER%b\n\n' "$r"
}

say(){ printf '\n[Open-X] %s\n' "$*"; }
die(){ printf '\n[ERROR] %s\n' "$*" >&2; exit 1; }

[[ "${EUID}" -eq 0 ]] || die "Run this installer as root."
purple_logo
[[ -d /run/systemd/system ]] || die "systemd is not active on this system."
[[ -r /etc/os-release ]] || die "Unable to detect the operating system."
. /etc/os-release
[[ "$ID" == ubuntu && ( "$VERSION_ID" == "22.04" || "$VERSION_ID" == "24.04" ) ]] || die "Only Ubuntu 22.04 and 24.04 are supported."
# Install the tiny bootstrap toolset before any interactive setup.
if ! command -v curl >/dev/null 2>&1 || ! command -v ss >/dev/null 2>&1 || ! command -v openssl >/dev/null 2>&1 || ! command -v git >/dev/null 2>&1; then
  say "Installing base system prerequisites..."
  apt-get update || die "APT update failed. Check Ubuntu repositories and outbound network."
  DEBIAN_FRONTEND=noninteractive apt-get install -y curl iproute2 openssl ca-certificates git || die "Could not install base prerequisites."
fi
command -v curl >/dev/null 2>&1 || die "curl is still unavailable after prerequisite installation."
command -v ss >/dev/null 2>&1 || die "iproute2 is still unavailable after prerequisite installation."
command -v openssl >/dev/null 2>&1 || die "openssl is still unavailable after prerequisite installation."
command -v git >/dev/null 2>&1 || die "git is still unavailable after prerequisite installation."

say "Checking installer download endpoints..."
curl -fsSIL --connect-timeout 8 --max-time 20 https://raw.githubusercontent.com/ >/dev/null || die "Cannot reach GitHub raw file hosting."
curl -fsSIL --connect-timeout 8 --max-time 20 "$BP_INSTALL_URL" >/dev/null || die "Cannot download the official BackPack installer."
curl -fsSIL --connect-timeout 8 --max-time 20 "$PANEL_INSTALL_URL" >/dev/null || die "Cannot download the Open-X-Panel installer."
say "Base prerequisites and installer download endpoints are ready."

RAM_MB="$(awk '/^MemTotal/ {print int($2/1024)}' /proc/meminfo)"
FREE_MB="$(df -Pm / | awk 'NR==2 {print $4}')"
say "System: $PRETTY_NAME | RAM: ${RAM_MB}MB | Free disk: ${FREE_MB}MB"
if (( RAM_MB < 1200 )); then
  say "WARNING: RAM is below 1.2GB; building the Docker panel may require more memory."
fi
(( FREE_MB >= 3000 )) || die "At least 3GB of free disk space is required."

printf '\nSelect this server role:\n'
printf '1) IRAN - Install Open X Panel and configure the Iran tunnel endpoint\n'
printf '2) OUTSIDE - Install BackPack and apply the Iran setup link\n'
read -r -p "Select [1/2]: " ROLE

install_backpack(){
  if command -v backpack >/dev/null 2>&1; then
    VERSION="$(backpack version --json 2>/dev/null || backpack version 2>/dev/null || true)"
    if grep -Eq '"version"[[:space:]]*:[[:space:]]*"v2\.(0|1)\.0"' <<<"$VERSION"; then
      say "Compatible BackPack version detected; keeping the existing installation and tunnels."
      say "$VERSION"
      return
    fi
    die "Unsupported BackPack version. Existing installation and tunnels were left untouched: $VERSION"
  fi
  say "Downloading official BackPack installer $BP_REF"
  curl -fsSL "$BP_INSTALL_URL" -o "$TMP_DIR/backpack-install.sh"
  [[ -s "$TMP_DIR/backpack-install.sh" ]] || die "Failed to download the BackPack installer."
  bash "$TMP_DIR/backpack-install.sh" </dev/null
  command -v backpack >/dev/null 2>&1 || die "BackPack installation did not complete."
  VERSION="$(backpack version --json 2>/dev/null || backpack version 2>/dev/null || true)"
  grep -q "$BP_REF" <<<"$VERSION" || die "New BackPack installation did not return expected version $BP_REF: $VERSION"
  say "BackPack $BP_REF installed successfully."
}

case "$ROLE" in
  1)
    say "The panel installer will automatically select an available web port and will not take over occupied Nginx ports."
    say "Step 1/3: Installing Open X Panel"
    if [[ -e /opt/open-x-panel ]]; then
      [[ -d /opt/open-x-panel/.git ]] || die "/opt/open-x-panel exists but is not a Git checkout; it was left untouched."
      EXISTING_REMOTE="$(git -C /opt/open-x-panel remote get-url origin 2>/dev/null || true)"
      EXISTING_BRANCH="$(git -C /opt/open-x-panel branch --show-current 2>/dev/null || true)"
      [[ "$EXISTING_REMOTE" == "https://github.com/AlisanX17/Open-X-Panel.git" && "$EXISTING_BRANCH" == "release/v2.0.0-one-command" ]] || die "Existing /opt/open-x-panel is not the expected checkout/branch; it was left untouched."
      say "Matching interrupted panel checkout found; resuming without deleting existing files or .env."
    fi
    [[ ! -e /etc/nginx/sites-available/open-x-panel ]] || die "Open X Nginx configuration already exists."
    curl -fsSL "${PANEL_INSTALL_URL}?nocache=$(date +%s)" -o "$TMP_DIR/install-panel.sh"
    [[ -s "$TMP_DIR/install-panel.sh" ]] || die "Failed to download the panel installer."
    bash "$TMP_DIR/install-panel.sh"

    say "Step 2/3: Installing BackPack on the Iran server"
    install_backpack

    cat <<'INFO'

Open X Panel is installed. The BackPack menu will now open.
In the menu, select:
  1) Setup Iran
  Reverse
  Then choose the same transport on both servers (TCP is recommended for the first test).

The tunnel port must be available on the outside server. Only enter destination ports
for services that are actually listening on the Iran server.
Copy the Setup Link at the end; it is required on the outside server.
After applying the link on the outside server, return to this panel:
  BackPack -> Add node (enter the outside server SSH credentials)
  On that node choose "Install OpenVPN".
The panel will install the dedicated OpenVPN server and connect its Agent over pinned SSH.

INFO
    exec backpack
    ;;
  2)
    say "Step 1/2: Installing BackPack on the outside server"
    install_backpack
    printf '\nPaste the complete backpack:// setup link generated on the Iran server.\n'
    read -r -p "Setup Link: " LINK
    [[ "$LINK" == backpack://* ]] || die "Invalid link; it must start with backpack://."
    say "Step 2/2: Applying the outside-server configuration"
    backpack link apply "$LINK"
    say "Configuration applied. Check tunnel status with:"
    printf '  backpack tunnel list\n'
    cat <<'INFO'

Next, in the Iran panel:
  BackPack -> Add node (enter this outside server's SSH credentials)
  On the node card choose "Install OpenVPN".
The panel will provision the dedicated VPN instance and attach its Remote Agent.
INFO
    ;;
  *)
    die "Invalid selection; enter 1 or 2."
    ;;
esac
