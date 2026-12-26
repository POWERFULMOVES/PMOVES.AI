#!/usr/bin/env bash
# a0lite-pmoves — launch Agent Zero Lite as its PMOVES node identity
# Usage: a0lite-pmoves [a0lite-args...]
#
# WHAT THIS DOES AND DOES NOT DO
# A0 Lite is a native harness (installed by its own install.sh under
# ~/.a0lite/app; upstream ships no Dockerfile and no image). PMOVES overlays
# through its OWN surfaces only:
#   - settings: the documented `--config='{...}'` launch option, which merges a
#     JSON object for this process only (A0 Lite AGENTS.md, "Config hierarchy")
#   - identity: the shared node-identity / cipher fragments, as every launcher
#   - cwd:    bound to this checkout, as every launcher
# It does NOT write A0 Lite's config.json, does NOT install a plugin, and does
# NOT wire an MCP roster: A0 Lite's ACP docs list MCP servers as not there.
#
# MODEL ROAD (operator doctrine 2026-12-26: every node is sovereign and runs on
# its own LLM tier): the node's own Ollama CLI, http://localhost:11434/v1, no
# key. That is also A0 Lite's built-in `ollama` provider default, so nothing
# is overridden unless a variable below is set.
#
#   A0LITE_MODEL        model id (default: the first local chat weight the
#                       node's Ollama lists, smallest first)
#   A0LITE_PROVIDER     provider name from A0 Lite's table (default: ollama)
#   A0LITE_PROVIDER_URL override that provider's url (default: none)
#
# MEASURED on PMOVES-SPARK 2026-12-26: `a0lite --isolated` with stdin piped
# answers headless (one line in, one reply); on models tagged `:cloud` the
# node CLI proxies to Ollama cloud; on a local weight the first answer can
# take longer than two minutes while the weight loads.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"

# ---------------------------------------------------------------------------
# NODE IDENTITY + CIPHER CARRY. The shared fragments, never a copied block.
# FAIL-OPEN, ALWAYS LOUD: neither call can cost the launch, and every path
# prints its reason (an unbound session is degraded, not broken, never silent).
# ---------------------------------------------------------------------------
if [ -f "$PROJECT_ROOT/pmoves/scripts/pm-node-identity.sh" ]; then
  # shellcheck source=./pm-node-identity.sh
  . "$PROJECT_ROOT/pmoves/scripts/pm-node-identity.sh"
  pm_node_identity "$PROJECT_ROOT" a0lite a0lite-pmoves || true
  echo "${PM_IDENT_LINE}" >&2
  if [ -f "$PROJECT_ROOT/pmoves/scripts/pm-cipher-token-bind.sh" ]; then
    # shellcheck source=./pm-cipher-token-bind.sh
    . "$PROJECT_ROOT/pmoves/scripts/pm-cipher-token-bind.sh"
    pm_cipher_token_bind "$PROJECT_ROOT" "${PM_IDENT_CIPHER_ID:-}" || true
    echo "[a0lite-pmoves] ${PM_CARRY_BIND_LINE}" >&2
  fi
  if [ -f "$PROJECT_ROOT/pmoves/scripts/pm-cipher-identity.sh" ]; then
    # shellcheck source=./pm-cipher-identity.sh
    . "$PROJECT_ROOT/pmoves/scripts/pm-cipher-identity.sh"
    pm_cipher_identity "$PROJECT_ROOT" "${PM_IDENT_CIPHER_ID:-${PMOVES_NODE_IDENTITY:-}}" ${PM_IDENT_PY[@]+"${PM_IDENT_PY[@]}"} || true
    echo "[a0lite-pmoves] ${PM_CARRY_LINE}" >&2
  fi
fi

# Bind the session to this checkout (same rule as kimi-pmoves / codex-pmoves):
# A0 Lite reads project config, AGENTS.md and .agents/skills from the working
# directory, so a launch from elsewhere would run against another tree.
ROOT_P="$(CDPATH='' cd -P -- "$PROJECT_ROOT" && pwd)" || exit 1
HERE_P="$(pwd -P)"
case "$HERE_P/" in
  "$ROOT_P"/*) ;;
  *)
    if [ -z "${PMOVES_LAUNCH_KEEP_CWD:-}" ]; then
      cd -- "$ROOT_P" || exit 1
      echo "[a0lite-pmoves] cwd=$ROOT_P (was $HERE_P, outside this checkout; PMOVES_LAUNCH_KEEP_CWD=1 keeps it)" >&2
    fi
    ;;
esac

A0LITE_BIN="${A0LITE_BIN:-$(command -v a0lite 2>/dev/null || true)}"
if [ -z "$A0LITE_BIN" ]; then
  for candidate in "$HOME/.local/bin/a0lite" "$HOME/.a0lite/bin/a0lite"; do
    [ -x "$candidate" ] && A0LITE_BIN="$candidate" && break
  done
fi
if [ -z "$A0LITE_BIN" ]; then
  echo "[!] a0lite not found. Install Agent Zero Lite (https://github.com/agent0ai/a0lite, install.sh)."
  exit 127
fi

PROVIDER="${A0LITE_PROVIDER:-ollama}"
MODEL="${A0LITE_MODEL:-}"
if [ -z "$MODEL" ]; then
  # The node's own tier, smallest local chat weight first: a `:cloud` tag is a
  # proxy to Ollama cloud, not a weight on this node, so it is skipped here.
  MODEL="$(curl -s --max-time 5 http://127.0.0.1:11434/api/tags 2>/dev/null \
    | "${PM_IDENT_PY[@]:-python3}" -c '
import json, sys
try:
    ms = [m for m in json.load(sys.stdin).get("models", []) if not m["name"].endswith(":cloud")
          and "embed" not in m["name"].lower()
          and (m.get("details") or {}).get("family") not in ("nomic-bert", "bert")]
    ms.sort(key=lambda m: m.get("size") or 0)
    print(ms[0]["name"] if ms else "")
except Exception:
    print("")
' 2>/dev/null)"
fi

# The one overlay seam A0 Lite documents for a launcher: a per-process merge.
OVERRIDE='{"provider":"'"$PROVIDER"'"'
[ -n "$MODEL" ] && OVERRIDE="$OVERRIDE"',"model":"'"$MODEL"'"'"
if [ -n "${A0LITE_PROVIDER_URL:-}" ]; then
  OVERRIDE="$OVERRIDE"',"providers":{"'"$PROVIDER"'":{"url":"'"$A0LITE_PROVIDER_URL"'"}}'
fi
OVERRIDE="$OVERRIDE"'}"

echo "[a0lite-pmoves] model road: provider=$PROVIDER model=${MODEL:-<A0 Lite default>}" >&2
exec "$A0LITE_BIN" --config="$OVERRIDE" "$@"
