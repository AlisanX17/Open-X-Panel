#!/usr/bin/env bash
# Open X Panel native installer (Ubuntu 22.04 / 24.04). Order: the exit server first, then the relay.
set -Eeuo pipefail
umask 022

# curl -fsSL https://raw.githubusercontent.com/AlisanX17/Open-X-Panel/main/install.sh | sudo bash
bootstrap(){ # piped from curl: download the whole project, then run it with the keyboard as input
  local repo="${OPENX_REPO:-AlisanX17/Open-X-Panel}" ref="${OPENX_REF:-main}" tmp input=/dev/null
  [[ -n "${OPENX_ROOT:-}" || $EUID -eq 0 ]] || { echo "Run with sudo: curl -fsSL <url> | sudo bash" >&2; exit 1; }
  tmp="$(mktemp -d)"
  trap "rm -rf -- '$tmp'" EXIT
  echo "Downloading Open X Panel ($ref)..." >&2
  curl -fsSL --proto '=https' --retry 3 "https://codeload.github.com/$repo/tar.gz/refs/heads/$ref" </dev/null \
    | tar -xz -C "$tmp" --strip-components=1 || { echo "Download failed. Check access to GitHub." >&2; exit 1; }
  [[ -f "$tmp/installer/flow.sh" ]] || { echo "Branch '$ref' does not contain the native installer." >&2; exit 1; }
  # stdin is the script itself here, so questions must be read from the terminal
  if { : </dev/tty; } 2>/dev/null; then input=/dev/tty; fi
  bash "$tmp/install.sh" "$@" <"$input"
}

SELF="${BASH_SOURCE[0]:-}" # empty when piped into bash
if [[ -z "$SELF" || ! -f "$(dirname "$SELF")/installer/flow.sh" ]]; then
  bootstrap "$@"
  exit
fi
SRC="$(cd "$(dirname "$SELF")" && pwd)"

for lib in common txn system firewall backpack app nginx openvpn_repo panel tunnel_common; do source "$SRC/installer/lib/$lib.sh"; done
source "$SRC/installer/flow.sh"

ask_role(){ # the first question: which server is this?
  local installed; installed="$(state_get ROLE)"
  if [[ -z "${OPENX_ROLE+x}" && -z "${OPENX_NONINTERACTIVE:-}" ]]; then
    printf '\nWhich server are you on now?\n\n  1) relay  - users connect here; the panel runs here\n  2) exit   - the exit server (install this one first)\n\n' >&2
  fi
  ask ROLE "Select 1 or 2" "$installed"
  case "$ROLE" in 1|relay) ROLE=relay ;; 2|exit) ROLE=exit ;; *) die "Choose 1 (relay) or 2 (exit)." ;; esac
  [[ -z "$installed" || "$installed" == "$ROLE" ]] || die "This server is already installed as '$installed'. Uninstall first."
}

main(){
  local command="${1:-}"
  case "$command" in
    --uninstall) exec bash "$SRC/uninstall.sh" "${@:2}" ;;
    ""|token|check) ;;
    *) die "Usage: install.sh [token|check|--uninstall]" ;;
  esac
  preflight
  if [[ "$command" == token ]]; then
    [[ "$(state_get ROLE)" == exit ]] || die "Tokens are issued on the exit server."
    print_token; return
  fi
  if [[ "$command" == check ]]; then run_check; return; fi
  install -d -m 755 "$ETC" "$STATE"
  exec 9>"$STATE/install.lock"; flock -n 9 || die "Another installation is running."
  ask_role
  run_install
}
main "$@"
