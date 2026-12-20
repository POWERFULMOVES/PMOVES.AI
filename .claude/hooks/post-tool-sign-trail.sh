#!/usr/bin/env bash
# PostToolUse hook: auto-sign Graphiti trail entries after Edit/Write.
#
# Reads Claude Code's JSON from stdin.  If tool_input.file_path matches
# *AGENT_TRAIL* or *graphiti*, calls sign_trail.py and optionally publishes
# agent.graphiti.signed.v1 to NATS.
#
# MUST always exit 0 — never block Claude.
# Graceful skip when CHIT_PASSPHRASE unset, Python unavailable, or NATS down.

set -o pipefail 2>/dev/null || true

# Read stdin (Claude Code passes tool context as JSON)
INPUT="$(cat 2>/dev/null)" || INPUT=""
if [ -z "$INPUT" ]; then
    exit 0
fi

# Resolve Python via shared resolver (test-then-trust, uv-first)
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/resolve-python.sh"
if [ -z "$PYTHON_CMD" ]; then
    exit 0
fi

# Extract file_path from tool_input
FILE_PATH="$(echo "$INPUT" | $PYTHON_CMD -c "
import sys, json
try:
    d = json.load(sys.stdin)
    # Claude Code hook schema: tool_input.file_path for Edit/Write
    fp = d.get('tool_input', {}).get('file_path', '')
    print(fp)
except Exception:
    print('')
" 2>/dev/null)" || FILE_PATH=""

if [ -z "$FILE_PATH" ]; then
    exit 0
fi

# Only trigger for trail/graphiti file paths
case "$FILE_PATH" in
    *AGENT_TRAIL*|*agent_trail*|*graphiti*|*GRAPHITI*)
        ;;
    *)
        exit 0
        ;;
esac

# Resolve paths (SCRIPT_DIR already set by resolver above)
PROJECT_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
SIGN_TOOL="$PROJECT_DIR/pmoves/tools/sign_trail.py"

if [ ! -f "$SIGN_TOOL" ]; then
    exit 0
fi

# Extract summary from the file path (use basename as fallback summary)
BASENAME="$(basename "$FILE_PATH" 2>/dev/null)" || BASENAME="trail-entry"
SUMMARY="Auto-signed trail write: $BASENAME"

# WHO SIGNS. Explicit AGENT_ID wins; otherwise the ONE resolver, through the
# shared hook helper. This used to default to the literal `claude-opus` while
# no launcher exported AGENT_ID, so every node signed as the same placeholder.
# $CLAUDE_ENV_FILE cannot fix that: it reaches the model's Bash commands, not
# hooks (TAC_HARNESS_OVERLAY_MAP.md § Claude Code native seams). Unresolved is
# signed as `unresolved` -- stated, never a guessed name.
#
# BUDGET. The PostToolUse timeout for this hook is 10s (.claude/settings.json).
# Resolve gets 3s and signing 6s, so both fit; a resolver timeout is disclosed
# and signs `unresolved` rather than eating the signing budget.
TIMEOUT_CMD="$(command -v timeout 2>/dev/null || echo "")"
RESOLVE_BUDGET=3
# The raw agent_type from the hook input. It is NOT used as-is: it goes to the
# resolver, which validates it as an agent type name and hands back `role`.
RAW_ROLE="$(echo "$INPUT" | $PYTHON_CMD -c "
import sys, json
try:
    v = json.load(sys.stdin).get('agent_type', '')
    print(v if isinstance(v, str) else '')
except Exception:
    print('')
" 2>/dev/null)" || RAW_ROLE=""
SIGN_AGENT="${AGENT_ID:-}"
ROLE=""
if [ -f "$SCRIPT_DIR/identity/hook_identity.py" ]; then
    if command -v uv >/dev/null 2>&1; then
        _HELPER=(uv run --quiet "$SCRIPT_DIR/identity/hook_identity.py")
    else
        _HELPER=("$PYTHON_CMD" "$SCRIPT_DIR/identity/hook_identity.py")
    fi
    [ -n "$TIMEOUT_CMD" ] && _HELPER=("$TIMEOUT_CMD" "$RESOLVE_BUDGET" "${_HELPER[@]}")
    # stderr is NOT discarded: the helper names why identity is unresolved
    # (including its own 2.5s resolver timeout), and that must be visible.
    _RESOLVED="$(PMOVES_HOOK_IDENTITY_TIMEOUT=2.5 "${_HELPER[@]}" field cipher_agent_id,role "--role=$RAW_ROLE")"
    _rc=$?
    if [ "$_rc" -eq 124 ]; then
        echo "[sign-trail] identity resolver exceeded its ${RESOLVE_BUDGET}s budget; treating identity as unresolved" >&2
        _RESOLVED=""
    fi
    _CARD="${_RESOLVED%%$'\t'*}"
    case "$_RESOLVED" in *$'\t'*) ROLE="${_RESOLVED#*$'\t'}" ;; esac
    [ -n "$SIGN_AGENT" ] || SIGN_AGENT="$_CARD"
    unset _HELPER _RESOLVED _rc _CARD
fi
if [ -z "$SIGN_AGENT" ]; then
    echo "[sign-trail] identity unresolved (AGENT_ID unset, resolver gave no card); signing as 'unresolved'" >&2
    SIGN_AGENT="unresolved"
fi
# A subagent acts FOR the identity that spawned it: same card, and the
# VALIDATED role (never the raw agent_type) in the summary.
if [ -n "$ROLE" ]; then
    SUMMARY="$SUMMARY (role: $ROLE)"
fi

# Sign the trail entry (best-effort, 6s timeout; see BUDGET above)
if [ -n "$TIMEOUT_CMD" ]; then
    SIGNED_JSON="$($TIMEOUT_CMD 6 $PYTHON_CMD "$SIGN_TOOL" \
        --agent-id "$SIGN_AGENT" \
        --summary "$SUMMARY" \
        --phase "${PHASE:-Phase H}" \
        2>/dev/null)" || {
        exit 0
    }
else
    SIGNED_JSON="$($PYTHON_CMD "$SIGN_TOOL" \
        --agent-id "$SIGN_AGENT" \
        --summary "$SUMMARY" \
        --phase "${PHASE:-Phase H}" \
        2>/dev/null)" || {
        exit 0
    }
fi

if [ -z "$SIGNED_JSON" ]; then
    exit 0
fi

# Best-effort NATS publish
if command -v nats >/dev/null 2>&1; then
    echo "$SIGNED_JSON" | timeout 3 nats pub "agent.graphiti.signed.v1" 2>/dev/null || true
fi

exit 0
