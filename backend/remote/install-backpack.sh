#!/usr/bin/env bash
# Install exactly BackPack v2.0.0 from its release archive, verified with SHA256SUMS.
# (BackPack's own install.sh always fetches the latest release, even from a tag.)
# Used by the Open X installer and, over SSH, by the panel.
# Offline: set BACKPACK_ASSETS=/dir containing the archive and SHA256SUMS.
# BACKPACK_REPLACE=1 replaces an existing binary, only after the download is verified.
set -euo pipefail
VERSION=v2.0.0
case "$(uname -m)" in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; *) echo "unsupported CPU: $(uname -m)" >&2; exit 1 ;; esac
root="${OPENX_ROOT:-}"
bin="$root/usr/local/bin/backpack"
if [[ -z "${BACKPACK_REPLACE:-}" ]] && command -v backpack >/dev/null 2>&1; then
  backpack version --json 2>/dev/null | grep -qF "$VERSION" || { echo "another BackPack version is installed; left untouched" >&2; exit 3; }
  exit 0
fi
asset="backpack_linux_$arch.tar.gz"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
for file in "$asset" SHA256SUMS; do
  if [[ -n "${BACKPACK_ASSETS:-}" ]]; then cp "$BACKPACK_ASSETS/$file" "$tmp/$file"
  else
    url="https://github.com/AminMGMT/BackPack/releases/download/$VERSION/$file"
    curl -fsSL --proto '=https' --retry 3 -o "$tmp/$file" "$url" || { echo "download failed: $url" >&2; exit 2; }
  fi
done
(cd "$tmp" && awk -v a="$asset" '$2==a || $2=="*"a' SHA256SUMS >check && [[ -s check ]] && sha256sum -c --quiet check) \
  || { echo "checksum verification failed" >&2; exit 4; }
mkdir -p "$tmp/x" "$root/etc/backpack" "$root/root/BackPack/backups" "$(dirname "$bin")"
tar -xzf "$tmp/$asset" -C "$tmp/x"
found="$(find "$tmp/x" -type f -name backpack | head -n1)"
[[ -n "$found" ]] || { echo "archive has no backpack binary" >&2; exit 5; }
install -m 0755 "$found" "$bin"
echo /root/BackPack >"$root/etc/backpack/install_path"
