# shellcheck shell=bash
# Shared settings, logging, prompts and validation. Sourced, never executed.
# OPENX_ROOT relocates every managed path (used by the tests).
R="${OPENX_ROOT:-}"
ETC="$R/etc/openx"
STATE="$R/var/lib/openx"
APP="$R/opt/openx"
UNITS="$R/etc/systemd/system"
STATE_ENV="$ETC/install.env"
SPEC_FILE="$ETC/tunnel.json"
PYTHON="${OPENX_PYTHON:-python3}"

say(){ printf '\n\033[1;36m[Open X]\033[0m %s\n' "$*" >&2; }
warn(){ printf '\033[1;33m[warning]\033[0m %s\n' "$*" >&2; }
die(){ printf '\n\033[1;31m[error]\033[0m %s\n' "$*" >&2; exit 1; }
py(){ local script="$1"; shift; "$PYTHON" -B "$SRC/installer/py/$script" "$@"; }

# ask VAR "prompt" [default] [secret] — a preset OPENX_<VAR> answers without a prompt.
ask(){
  local var="$1" prompt="$2" default="${3-}" secret="${4-}" env="OPENX_$1" value=""
  if [[ -n "${!env+x}" ]]; then value="${!env}"
  elif [[ -n "${OPENX_NONINTERACTIVE:-}" ]]; then [[ $# -ge 3 ]] || die "Missing $env"
  elif [[ -n "$secret" ]]; then read -r -s -p "  $prompt: " value || die "No input"; printf '\n' >&2
  else read -r -p "  $prompt${default:+ [$default]}: " value || die "No input"; fi
  printf -v "$var" '%s' "${value:-$default}"
}
confirm(){ ask "$1" "$2 (y/N)" n; [[ "${!1}" =~ ^([yY]|yes)$ ]]; }

valid_ip(){ local IFS=. o; [[ "$1" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]] || return 1; for o in $1; do ((10#$o<=255)) || return 1; done; }
valid_port(){ [[ "$1" =~ ^[0-9]{1,5}$ ]] && ((10#$1>=1 && 10#$1<=65535)); }
valid_domain(){ [[ "$1" =~ ^([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,}$ ]]; }

# Persisted non-secret answers, used as defaults on re-install. Parsed, never sourced.
state_get(){ [[ -f "$STATE_ENV" ]] || return 0; sed -n "s/^$1=//p" "$STATE_ENV" | tail -n1; }
state_set(){
  local tmp; txn_backup "$STATE_ENV"; install -d -m 755 "$ETC"; tmp="$(mktemp "$ETC/.state.XXXXXX")"
  if [[ -f "$STATE_ENV" ]]; then grep -v "^$1=" "$STATE_ENV" >"$tmp" || true; fi
  printf '%s=%s\n' "$1" "$2" >>"$tmp"; chmod 644 "$tmp"; mv -f "$tmp" "$STATE_ENV"
}
write_file(){ # write_file PATH MODE  (content on stdin): transactional and atomic
  local tmp; txn_backup "$1"; install -d "$(dirname "$1")"; tmp="$(mktemp "$1.XXXXXX")"
  cat >"$tmp"; chmod "$2" "$tmp"; mv -f "$tmp" "$1"
}
