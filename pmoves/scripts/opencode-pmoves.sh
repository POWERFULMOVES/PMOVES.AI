#!/usr/bin/env bash
# opencode-pmoves — launch OpenCode as its PMOVES node identity
# Usage: opencode-pmoves [opencode-args...]
#
# OpenCode V2 reads its own configuration from the filesystem -- the global
# ~/.config/opencode/opencode.json, a project opencode.json / .opencode/, and
# managed config -- and takes no config-file flag, so this launcher passes
# NONE. It does two things and hands every argument through to `opencode`:
#
#   1. resolves the node identity for harness `opencode`
#      (node-vocabulary.yaml spark.default_identity.opencode -> opencode_spark)
#   2. binds the minted cipher token for that identity and measures the carry
#   3. hands off to the generator-managed env layer in this checkout
#      (deploy/provision/opencode-pmoves.sh: env.shared loaded with the
#      client's own control vars stripped), which execs `opencode`
#
# What this deliberately does NOT do, and why:
#   - No `--config pmoves/configs/claws/opencode-<node>.json`. v2.5.1 has no
#     such flag, and those files are the Claude-shaped MCP reference that
#     `make opencode-bootstrap` maintains -- not a launch config (the
#     kilo-pmoves header records the same lesson from the Kilo side).
#   - No `$OPENCODE_CONFIG` / `$OPENCODE_CONFIG_CONTENT`. Measured 2026-12-17
#     on v2.5.1 with `opencode debug config`: neither is a configuration
#     source, so a per-node config handed over that way is silently ignored.
#   - No cwd binding. OpenCode discovers project config from the working
#     directory, and a lane's worktree is a legitimate working directory.
#
# The per-node pin trio (deploy/provision/opencode-pmoves-spark.*) sets
# PMOVES_NODE_ID and runs the env layer directly, for the Windows-aware entry
# surface; this wrapper is the one entry point that binds identity AND loads
# the env layer, for a POSIX shell.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
# ---------------------------------------------------------------------------
# NODE IDENTITY + CIPHER CARRY
#
# Same rule as every sibling wrapper (kilo-pmoves.sh, kimi-pmoves.sh): the two
# measurements are SHARED FRAGMENTS, never copied blocks. Cipher is shared by
# every agent on a node -- an unwired harness files its writes under
# `bootstrap`, attributed to none -- so an unbound OpenCode session would
# pollute everyone's recall, not merely lose its own.
#
# FAIL-OPEN, ALWAYS LOUD. Neither call can cost the launch, and every path
# prints its reason -- an unbound session is degraded, not broken, but never
# silent.
# ---------------------------------------------------------------------------
if [ -f "$PROJECT_ROOT/pmoves/scripts/pm-node-identity.sh" ]; then
  # shellcheck source=./pm-node-identity.sh
  . "$PROJECT_ROOT/pmoves/scripts/pm-node-identity.sh"
  pm_node_identity "$PROJECT_ROOT" opencode opencode-pmoves || true
  echo "${PM_IDENT_LINE}" >&2
  if [ -f "$PROJECT_ROOT/pmoves/scripts/pm-cipher-token-bind.sh" ]; then
    # shellcheck source=./pm-cipher-token-bind.sh
    . "$PROJECT_ROOT/pmoves/scripts/pm-cipher-token-bind.sh"
    pm_cipher_token_bind "$PROJECT_ROOT" "${PM_IDENT_CIPHER_ID:-}" || true
    echo "[opencode-pmoves] ${PM_CARRY_BIND_LINE}" >&2
  fi
  if [ -f "$PROJECT_ROOT/pmoves/scripts/pm-cipher-identity.sh" ]; then
    # shellcheck source=./pm-cipher-identity.sh
    . "$PROJECT_ROOT/pmoves/scripts/pm-cipher-identity.sh"
    pm_cipher_identity "$PROJECT_ROOT" "${PM_IDENT_CIPHER_ID:-${PMOVES_NODE_IDENTITY:-}}" ${PM_IDENT_PY[@]+"${PM_IDENT_PY[@]}"} || true
    echo "[opencode-pmoves] ${PM_CARRY_LINE}" >&2
  fi
fi

if ! command -v opencode >/dev/null 2>&1; then
  echo "[!] opencode not found on PATH. Install it with: curl -fsSL https://opencode.ai/install | bash"
  exit 127
fi

# ENV LAYER. Hand off to the generator-managed launcher in this checkout when
# it is present: it loads env.shared with the client's own control vars
# (OPENCODE_*) stripped, then execs `opencode` in the caller's cwd. On a
# checkout older than this family, exec the binary directly.
ENV_LAYER="$PROJECT_ROOT/deploy/provision/opencode-pmoves.sh"
if [ -f "$ENV_LAYER" ]; then
  exec bash "$ENV_LAYER" "$@"
fi

exec opencode "$@"
