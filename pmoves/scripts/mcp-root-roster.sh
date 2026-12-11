#!/usr/bin/env bash
# mcp-root-roster.sh — write THIS NODE's root .mcp.json from the fleet roster.
#
# Lane C (TAC_HARNESS_OVERLAY_MAP.md § Claude Code native seams, Q1 decided (a)
# 2026-12-10). Claude Code reads a project-root `.mcp.json` natively, including
# under ACP; it does not read `.claude/mcp.json` without `--mcp-config`. The
# root file is per node and gitignored (`.gitignore`: "Never commit — each node
# generates its own"), and `make -C pmoves mcp-toolkit-connect` writes the
# MCP_DOCKER gateway entry into it. So this road:
#
#   * renders the PMOVES servers from origin/main's pmoves/config/mcp_inventory.json
#     (the roster is fleet configuration, not branch content -- the rule the
#     claude launcher already follows) through the existing generator;
#   * MERGES by OWNERSHIP: it replaces or removes only entries it wrote itself
#     (hashes in the 0600 sidecar .mcp.json.pmoves-generated.json, or equal to
#     its current rendering). MCP_DOCKER and any hand-configured entry -- even
#     one under an inventory key -- is kept and named on stderr. Every run takes
#     a timestamped 0600 backup first (.mcp.json.pre-root-roster.<ts>.bak);
#   * writes ONLY servers that resolve without env (--env-free-only): a server
#     whose url/headers/args carry a ${VAR} needs the launcher's env, and a
#     plain session (no launcher) would connect it with the literal text --
#     fail-open. Those are listed on stderr as "needs launcher env" (names
#     only) and removed from the file, so this road never re-adds a server the
#     launcher's normaliser dropped. That excludes both cipher entries for now,
#     consistent with the parked cipher-auth decision (#3577). Placeholders are
#     still never expanded (--keep-placeholders), so no secret reaches disk;
#   * is idempotent, and composes with mcp-toolkit-connect in either order
#     (that script re-runs this one after it connects).
#
# Additive: .claude/mcp.json and the claude-pmoves launcher are untouched.
#
# Env:
#   PMOVES_MCP_PROJECT_ROOT   directory whose .mcp.json is written (default: repo root)
#   PMOVES_ROSTER_FROM_TREE=1 render the working tree's inventory, not origin/main
#   PMOVES_ROSTER_INVENTORY   explicit inventory path (tests); wins over both
#
# Exit: 0 written, 1 generator failed (its stderr is above), 3 could not measure
# (no python with PyYAML), 4 backup failed (nothing written).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROJECT_ROOT="${PMOVES_MCP_PROJECT_ROOT:-$REPO_ROOT}"
TARGET="$PROJECT_ROOT/.mcp.json"

# shellcheck source=pm-python.sh
. "$REPO_ROOT/pmoves/scripts/pm-python.sh"
if ! pm_pick_python yaml; then
  echo "[mcp-root-roster] no python with PyYAML; root .mcp.json not written." >&2
  exit 3
fi

SRC="working tree"
INVENTORY="$REPO_ROOT/pmoves/config/mcp_inventory.json"
_tmp=""
cleanup() { [ -n "$_tmp" ] && [ -f "$_tmp" ] && rm -- "$_tmp"; return 0; }
trap cleanup EXIT
if [ -n "${PMOVES_ROSTER_INVENTORY:-}" ]; then
  INVENTORY="$PMOVES_ROSTER_INVENTORY"
  SRC="PMOVES_ROSTER_INVENTORY"
elif [ -z "${PMOVES_ROSTER_FROM_TREE:-}" ]; then
  _tmp="$(mktemp "${TMPDIR:-/tmp}/pmoves-inventory-origin-main.XXXXXXXX.json")"
  git -C "$REPO_ROOT" fetch --quiet origin main >/dev/null 2>&1 || true
  if git -C "$REPO_ROOT" show origin/main:pmoves/config/mcp_inventory.json > "$_tmp" 2>/dev/null \
     && [ -s "$_tmp" ]; then
    INVENTORY="$_tmp"
    SRC="origin/main"
  else
    echo "[mcp-root-roster] could not read the inventory from origin/main; using the working tree." >&2
  fi
fi

# A FRESH per-run backup before any write on this path (review r2 P3-b),
# timestamped, mode 0600: the file can hold hand-configured entries and values.
# A failed backup ABORTS the write: explicit checks, not an &&-list, because
# set -e does not fire inside an &&-list or an `if` condition (final review P3).
if [ -f "$TARGET" ]; then
  _bak="$TARGET.pre-root-roster.$(date -u +%Y%m%dT%H%M%SZ)-$$.bak"
  if ! ( umask 077; cp -- "$TARGET" "$_bak" ); then
    echo "[mcp-root-roster] backup of $TARGET failed; nothing written." >&2
    exit 4
  fi
  if ! chmod 600 "$_bak"; then
    echo "[mcp-root-roster] could not set mode 600 on $_bak; nothing written." >&2
    exit 4
  fi
  echo "[mcp-root-roster] backed up $TARGET -> $_bak"
fi

echo "[mcp-root-roster] inventory: $SRC -> $TARGET (ownership merge; env-free servers only)"
PYTHONPATH="$REPO_ROOT${PYTHONPATH:+:$PYTHONPATH}" "${PM_PY[@]}" -m pmoves.tools.mcp_config_generator \
  --client claude --inventory "$INVENTORY" --output "$TARGET" --keep-placeholders --env-free-only || {
    echo "[mcp-root-roster] generator failed; $TARGET left as it was." >&2
    exit 1
  }
