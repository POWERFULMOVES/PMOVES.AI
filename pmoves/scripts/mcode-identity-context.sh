#!/usr/bin/env bash
# mcode-identity-context.sh — SessionStart hook runner for MiniMax Code.
#
# The MCode desktop app does not run deploy/provision/minimax-pmoves.sh, so
# the project hook is the session-start surface. It picks Python through the
# shared dependency-aware discovery (pm-python.sh) with a PyYAML probe,
# because node_identity.py imports yaml; a bare `python3` misses a host where
# PyYAML lives only in pmoves/.venv-pmoves or behind PMOVES_PYTHON.
#
# Contract: fail-open and always loud — prints one line and exits 0 even when
# no interpreter with PyYAML can be found.
set -u

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
wrapper="$root/pmoves/tools/mcode_identity_context.py"

if [ ! -f "$wrapper" ]; then
  printf '%s\n' "PMOVES node identity (harness minimax-code): unresolved (wrapper error: mcode_identity_context.py not found)"
  exit 0
fi

if [ -f "$root/pmoves/scripts/pm-python.sh" ]; then
  # shellcheck source=./pm-python.sh
  . "$root/pmoves/scripts/pm-python.sh"
fi

if command -v pm_pick_python >/dev/null 2>&1 && pm_pick_python yaml; then
  exec "${PM_PY[@]}" "$wrapper"
fi

printf '%s\n' "PMOVES node identity (harness minimax-code): unresolved (no Python with PyYAML found; set PMOVES_PYTHON or run make -C pmoves preflight)"
exit 0
