#!/usr/bin/env bash
# session-env-check.sh — SessionStart hook for environment validation.
#
# Runs on fresh session starts (source: "startup"). Reports Python, uv, git
# worktree, and platform status as additionalContext visible to Claude.
#
# Must always exit 0 — never block session startup.

set -o pipefail 2>/dev/null || true

INPUT="$(cat 2>/dev/null)" || INPUT=""

# Extract source field — only emit full status on "startup"
SOURCE="$(echo "$INPUT" | sed -n 's/.*"source"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' 2>/dev/null)" || SOURCE="startup"
if [ "$SOURCE" != "startup" ]; then
    exit 0
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/resolve-python.sh"

STATUS=""
add() { STATUS="${STATUS}${STATUS:+@@NL@@}$1"; }

# Platform
PLATFORM="$(uname -s 2>/dev/null || echo "Unknown")"
if [ -n "${MSYSTEM:-}" ]; then PLATFORM="Windows ($MSYSTEM)"; fi
add "Platform: $PLATFORM"

# Python
if [ -n "$PYTHON_CMD" ]; then
    PY_VER="$("$PYTHON_CMD" --version 2>&1 | head -1)"
    add "Python: $PY_VER ($PYTHON_CMD)"
else
    add "Python: NOT FOUND (hooks requiring Python will skip gracefully)"
fi

# uv
if command -v uv >/dev/null 2>&1; then
    UV_VER="$(uv --version 2>&1 | head -1)"
    add "uv: $UV_VER"
else
    add "uv: NOT FOUND"
fi

# Git
if command -v git >/dev/null 2>&1; then
    WT_COUNT="$(git worktree list 2>/dev/null | wc -l | tr -d ' ')"
    BRANCH="$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "detached")"
    add "Git: branch=$BRANCH worktrees=$WT_COUNT"
fi

# PMOVES node identity + Cipher health (Layer 0 — Hermes session awareness)
NODE_HOSTNAME="$(hostname 2>/dev/null || echo 'unknown')"
# The DECLARED cipher agentId, from the same resolver the launchers use
# (pmoves/tools/node_identity.py reads node-vocabulary.yaml; honours
# PMOVES_NODE_ID and PMOVES_CIPHER_AGENT_ID). Parsed, never eval'd. The
# hostname map below is only the fallback when python/PyYAML is unavailable;
# it used to send every unmatched host -- PMOVES-B850-AI-TOP included -- to
# 4090-claude, and Z890 to 5090-claude (#3540 post-merge review).
NODE_ID=""
_HOOK_REPO="$(cd "$SCRIPT_DIR/../.." && pwd)"
if [ -n "$PYTHON_CMD" ] && [ -f "$_HOOK_REPO/pmoves/tools/node_identity.py" ]; then
    NODE_ID="$("$PYTHON_CMD" "$_HOOK_REPO/pmoves/tools/node_identity.py" --format shell 2>/dev/null \
        | sed -n "s/^PMOVES_CIPHER_AGENT_ID='\([A-Za-z0-9_-]*\)'\$/\1/p" | head -1)"
fi
if [ -z "$NODE_ID" ]; then
    case "$NODE_HOSTNAME" in
      *SPARK*|*spark*)                     NODE_ID="spark-claude" ;;
      *B850*|*b850*|*KNUCKLES*|*knuckles*) NODE_ID="b850-claude" ;;
      *Z890*|*z890*)                       NODE_ID="z890-claude" ;;
      *5090*|*SONIC*|*sonic*)              NODE_ID="5090-claude" ;;
      *4090*)                              NODE_ID="4090-claude" ;;
      *)                                   NODE_ID="unresolved (host $NODE_HOSTNAME)" ;;
    esac
fi
# Does THIS session carry a cipher bearer? Presence and FORM only, never the
# value: a cipher_ prefix resolves per-agent in auth.ts, anything else files
# every write under 'bootstrap'.
case "${CIPHER_API_TOKEN:-}" in
    "")       CIPHER_CARRY="no" ;;
    cipher_*) CIPHER_CARRY="yes (per-agent form)" ;;
    *)        CIPHER_CARRY="yes (bootstrap form)" ;;
esac
# Cipher AUTH POSTURE, not just liveness. /health is in PUBLIC_PATHS and
# answers 200 whether the service is enforcing or wide open (CIPHER_AUTH_RUNBOOK
# §1: "Cipher: UP" used to read equally happily while every MCP client 401ed).
# The discriminating probe is a no-header GET /mcp/sse (runbook §3 matrix):
# enforcing -> 401 immediately; fail-open -> 200 (status line arrives before
# the stream, so --max-time 2 still captures the code). No || fallback echo:
# curl ALWAYS writes the -w format — on timeout it has already written the
# code (or 000 for no response), and an appended fallback would produce
# "200000"/"000000" and bypass the case arms.
CIPHER_CODE="$(curl -s -o /dev/null --max-time 2 -w '%{http_code}' -H 'Accept: text/event-stream' http://localhost:8105/mcp/sse 2>/dev/null)"
[ -n "$CIPHER_CODE" ] || CIPHER_CODE="000"
case "$CIPHER_CODE" in
    401) CIPHER_STATUS="UP/enforcing" ;;
    200) CIPHER_STATUS="UP/FAIL-OPEN (no token on the wire is accepted)" ;;
    000) CIPHER_STATUS="DOWN" ;;
    *)   CIPHER_STATUS="UP? (HTTP $CIPHER_CODE)" ;;
esac
add ""
add "PMOVES Node: $NODE_ID | Profile: pmoves-full | Cipher: $CIPHER_STATUS | Session cipher token: $CIPHER_CARRY"

# PHI.t1 active claims (3 max — surfaces what's in-flight on this node)
REPO_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
CLAIMS="$(grep -Em 3 "CLAIM|feat/hermes|4090-CLAUDE" "$REPO_DIR/pmoves/docs/AGENTS/AGNOTE4482PHI.t1.md" 2>/dev/null | head -3 | tr '\n' '|')"
if [ -n "$CLAIMS" ]; then
    add "Active PHI.t1: $CLAIMS"
fi

# Emperor-CHIT-Humility disclosure reminder — appended before final emit so the
# session opens with a posture cue. Kept factual; not preachy.
add ""
add "Emperor-CHIT-Humility — open the session by disclosing: (1) What I have"
add "(repo, branch, worktree, loaded context). (2) What I'm missing (services"
add "unhealthy, files not read, perms unknown). (3) What I'm about to do."

# Emit additionalContext JSON (escape backslash and double-quote for JSON safety)
SAFE_STATUS="$(printf '%s' "$STATUS" | sed 's/\\/\\\\/g; s/"/\\"/g; s/@@NL@@/\\n/g')"
printf '{"hookEventName":"SessionStart","additionalContext":"Environment Check:\\n%s"}' "$SAFE_STATUS"
exit 0
