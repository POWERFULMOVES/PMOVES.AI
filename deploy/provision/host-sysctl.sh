#!/usr/bin/env bash
# PMOVES host sysctl provisioning (Linux nodes).
#
#   host-sysctl.sh check     read-only; no root. Exit 1 if any live value is
#                            below what deploy/provision/sysctl/*.conf wants, or
#                            if /etc/sysctl.d holds a settings file that boot
#                            will ignore (name not ending in .conf).
#   host-sysctl.sh install   root. Copies each *.conf to /etc/sysctl.d, applies
#                            it now, then re-runs check.
#
# Values are minimums: a live value already above the wanted one passes.
# Test overrides: PMOVES_SYSCTL_DIR (default /etc/sysctl.d) and PMOVES_PROC_SYS
# (default /proc/sys).
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/sysctl" && pwd)"
SYSCTL_DIR="${PMOVES_SYSCTL_DIR:-/etc/sysctl.d}"
PROC_SYS="${PMOVES_PROC_SYS:-/proc/sys}"

# Print "key value" for every setting line of the given files.
settings() {
  sed -E 's/#.*//; s/[[:space:]]+//g' "$@" | grep -E '^[a-z0-9_.]+=[0-9]+$' | tr '=' ' '
}

check() {
  local rc=0 key want live f
  while read -r key want; do
    live=$(cat "$PROC_SYS/${key//.//}" 2>/dev/null || echo "")
    if [ -z "$live" ]; then
      echo "UNMEASURED $key (no $PROC_SYS/${key//.//})"; rc=1
    elif [ "$live" -lt "$want" ]; then
      echo "LOW        $key live=$live want>=$want"; rc=1
    else
      echo "ok         $key live=$live want>=$want"
    fi
  done < <(settings "$SRC_DIR"/*.conf)

  # Settings files that boot never reads. Only flag ones that contain settings,
  # so README.sysctl and the like stay quiet.
  for f in "$SYSCTL_DIR"/*; do
    [ -f "$f" ] || continue
    case "$f" in *.conf) continue ;; esac
    if settings "$f" | grep -q .; then
      echo "IGNORED    $f has settings but does not end in .conf; boot skips it."
      echo "           Once '$0 install' has run, remove it: sudo rm '$f'"
      rc=1
    fi
  done
  return "$rc"
}

install_confs() {
  if [ "$(id -u)" -ne 0 ]; then
    echo "install needs root: sudo $0 install" >&2
    exit 2
  fi
  local f
  for f in "$SRC_DIR"/*.conf; do
    install -m 0644 "$f" "$SYSCTL_DIR/$(basename "$f")"
    sysctl -q -p "$SYSCTL_DIR/$(basename "$f")"
    echo "installed + applied $SYSCTL_DIR/$(basename "$f")"
  done
  check
}

case "${1:-}" in
  check) check ;;
  install) install_confs ;;
  *) echo "usage: $0 check|install" >&2; exit 2 ;;
esac
