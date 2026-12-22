#!/usr/bin/env bash
# Open X Panel native installer (Ubuntu 22.04 / 24.04). Order: the exit server first, then the relay.
set -Eeuo pipefail
umask 022

SRC="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [[ ! -f "$SRC/installer/lib/common.sh" ]]; then
  # Run as a single downloaded file: fetch the project, then start again from it.
  command -v git >/dev/null || { apt-get update -qq && apt-get install -y -qq git ca-certificates; }
  tmp="$(mktemp -d)"
  git clone -q --depth 1 --branch "${OPENX_REF:-release/v2.0.0-one-command}" \
    "${OPENX_REPO:-https://github.com/AlisanX17/Open-X-Panel.git}" "$tmp/src"
  [[ -f "$tmp/src/installer/lib/common.sh" ]] || { echo "That branch does not contain the native installer." >&2; exit 1; }
  exec bash "$tmp/src/install.sh" "$@"
fi

for lib in common txn system firewall backpack app nginx panel tunnel_common; do source "$SRC/installer/lib/$lib.sh"; done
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
    ""|token) ;;
    *) die "Usage: install.sh [token|--uninstall]" ;;
  esac
  preflight
  if [[ "$command" == token ]]; then
    [[ "$(state_get ROLE)" == exit ]] || die "Tokens are issued on the exit server."
    print_token; return
  fi
  install -d -m 755 "$ETC" "$STATE"
  exec 9>"$STATE/install.lock"; flock -n 9 || die "Another installation is running."
  ask_role
  run_install
}
main "$@"
