#!/usr/bin/env bash
# raise-inotify-watches.sh — lift the inotify watcher ceiling for agent harnesses.
#
# Why: Kimi Code (and any chokidar-based harness — OpenCode, VS Code, watchman
# sidecars) watches config files and repo trees. On a fleet node with 60+
# submodules, fs.inotify.max_user_watches (default 65536 on Ubuntu) is
# exhausted and every watcher-heavy launcher dies with:
#
#   Error: ENOSPC: System limit for number of file watchers reached
#   (watch '/home/<user>/.kimi-code/config.toml')
#
# Measured on PMOVES-SPARK 2026-12-17: kimi-pmoves.sh preflight healthy,
# launch ENOSPC at 65536 watches with only ~90 inotify fds open — the count
# is watches (paths), not fds, so a single recursive repo watcher dominates.
#
# Idempotent: skips when the current value already meets the target.
# ROOT REQUIRED — run as operator (agents are sudo-banned on this fleet):
#
#   sudo bash deploy/provision/raise-inotify-watches.sh
#
# Applies live via sysctl AND persists via /etc/sysctl.d/99-pmoves-inotify.conf.
set -euo pipefail

TARGET_WATCHES="${1:-524288}"
TARGET_INSTANCES="${2:-512}"
CONF_FILE="/etc/sysctl.d/99-pmoves-inotify.conf"

if [[ $EUID -ne 0 ]]; then
  echo "ERROR: must run as root (sudo bash $0). Agents cannot sudo; this is an operator Known Road." >&2
  exit 1
fi

current_watches=$(sysctl -n fs.inotify.max_user_watches)
current_instances=$(sysctl -n fs.inotify.max_user_instances)

if (( current_watches >= TARGET_WATCHES && current_instances >= TARGET_INSTANCES )); then
  echo "OK: fs.inotify already at watches=${current_watches} instances=${current_instances} (target ${TARGET_WATCHES}/${TARGET_INSTANCES}) — nothing to do."
  exit 0
fi

# Never lower a limit that is already above its target: each limit becomes
# max(current, target) on its own, so raising one does not reduce the other.
new_watches=$(( current_watches > TARGET_WATCHES ? current_watches : TARGET_WATCHES ))
new_instances=$(( current_instances > TARGET_INSTANCES ? current_instances : TARGET_INSTANCES ))

sysctl -w "fs.inotify.max_user_watches=${new_watches}"
sysctl -w "fs.inotify.max_user_instances=${new_instances}"

cat > "$CONF_FILE" <<EOF
# PMOVES fleet: watcher-heavy agent harnesses (kimi-code, OpenCode, VS Code)
# exhaust the 65536 default watching the 60+-submodule repo trees.
# Applied 2026-12-17 after kimi-pmoves ENOSPC on PMOVES-SPARK.
fs.inotify.max_user_watches=${new_watches}
fs.inotify.max_user_instances=${new_instances}
EOF
chmod 644 "$CONF_FILE"

echo "Raised: watches ${current_watches} -> ${new_watches}, instances ${current_instances} -> ${new_instances}"
echo "Persisted to ${CONF_FILE}"
echo "Verify any launcher that failed with ENOSPC (kimi-pmoves) now starts."
