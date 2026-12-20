#!/usr/bin/env bash
set -Eeuo pipefail
[[ $EUID -eq 0 ]] || { echo "Run as root."; exit 1; }
command -v ssh >/dev/null || { apt-get update && apt-get install -y openssh-client; }
if ! command -v backpack >/dev/null; then
  curl -fsSL https://raw.githubusercontent.com/AminMGMT/BackPack/v2.0.0/install.sh | bash
fi
read -r -p "Iran server IP/domain: " IRAN_HOST
read -r -p "SSH user on Iran server (root recommended): " IRAN_USER
read -r -p "Private key path on this outside server: " SSH_KEY
[[ -n "$IRAN_HOST" && -n "$IRAN_USER" && -f "$SSH_KEY" ]] || { echo "Invalid SSH details."; exit 1; }
chmod 600 "$SSH_KEY"
SSH=(ssh -i "$SSH_KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=ask -o ServerAliveInterval=30 "${IRAN_USER}@${IRAN_HOST}")
echo "Verify the SSH host fingerprint before accepting it."
"${SSH[@]}" 'test "$(id -u)" = 0' || { echo "SSH must reach root."; exit 1; }
"${SSH[@]}" "bash -lc 'curl -fsSL https://raw.githubusercontent.com/AminMGMT/BackPack/v2.0.0/install.sh | bash'"
echo "Starting the official Iran-side wizard. Select Setup Iran -> Reverse -> TCP."
"${SSH[@]}" -tt 'backpack'
echo "Copy the backpack:// Setup Link printed by the Iran wizard."
read -r -p "Paste Setup Link: " LINK
[[ "$LINK" == backpack://* ]] || { echo "Invalid setup link."; exit 1; }
backpack link apply "$LINK"
echo "Tunnel configured on outside server. Check with: backpack tunnel list && backpack tunnel status TUNNEL_NAME"
