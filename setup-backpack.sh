#!/usr/bin/env bash
set -Eeuo pipefail
log(){ printf '\n[BackPack] %s\n' "$*"; }
die(){ echo "[ERROR] $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || die "Run this script as root on the OUTSIDE server."
command -v ssh >/dev/null || { apt-get update -y && apt-get install -y openssh-client; }
read -r -p "Iran server IP/domain: " IRAN_HOST
read -r -p "SSH username on Iran server [root]: " IRAN_USER
IRAN_USER="${IRAN_USER:-root}"
read -r -p "Path to SSH private key on THIS outside server: " SSH_KEY
[[ "$IRAN_HOST" =~ ^[A-Za-z0-9.:-]+$ ]] || die "Invalid host."
[[ "$IRAN_USER" =~ ^[A-Za-z0-9_.-]+$ ]] || die "Invalid SSH username."
[[ -f "$SSH_KEY" ]] || die "SSH private key not found."
chmod 600 "$SSH_KEY"
SSH=(ssh -tt -i "$SSH_KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=ask -o ServerAliveInterval=30 -o ConnectTimeout=15 "${IRAN_USER}@${IRAN_HOST}")
log "Checking SSH and root privileges on Iran server"
"${SSH[@]}" 'test "$(id -u)" -eq 0' || die "SSH user must have root privileges."
log "Installing official BackPack release on Iran server"
"${SSH[@]}" "bash -lc 'set -e; curl -fsSL https://raw.githubusercontent.com/AminMGMT/BackPack/main/install.sh -o /tmp/backpack-install.sh; bash /tmp/backpack-install.sh; backpack'"
log "On the Iran server, select: 1. Setup Iran -> Reverse -> TCP. Complete the wizard and copy its backpack:// Setup Link."
echo
read -r -p "Paste the complete backpack:// Setup Link: " LINK
[[ "$LINK" == backpack://* ]] || die "Invalid Setup Link."
log "Installing official BackPack release on this outside server"
if ! command -v backpack >/dev/null 2>&1; then
  curl -fsSL https://raw.githubusercontent.com/AminMGMT/BackPack/main/install.sh -o /tmp/backpack-install.sh
  bash /tmp/backpack-install.sh
fi
log "Applying Iran-generated Setup Link on outside server"
backpack link apply "$LINK"
log "Checking local tunnel inventory"
backpack tunnel list
echo
echo "Tunnel configuration applied. Verify the named tunnel with:"
echo "  backpack tunnel status TUNNEL_NAME"
echo "For a real traffic test, use BackPack's Main Menu -> 0. Connection Test on the Iran side and join with the generated test link on the outside side."
