#!/usr/bin/env bash
# sse-with-token.sh -- expose a bearer-authenticated SSE MCP server over stdio.
#
# WHY A BRIDGE
#   MiniMax Code can speak SSE natively, but an SSE entry carries its
#   Authorization header in the MCP config -- which is exactly where a
#   credential must not live. This wrapper instead:
#     1. loads the node env (pmoves/env.shared) the way the fleet launcher
#        does, so the token exists only in the child process environment;
#     2. hands the URL and the token to mcp-remote, which speaks the SSE
#        transport and presents the token as a header;
#     3. serves stdio to the client.
#   The credential exists in one process's environment for the lifetime of
#   the MCP server and nowhere else.
#
# USAGE
#   bash sse-with-token.sh <sse-url> <token-var> [extra mcp-remote args...]
#
#   The URL may contain $VAR / ${VAR} references, which are expanded after
#   the env is loaded. A token that belongs in the URL PATH (Agent Zero
#   mounts it as /mcp/t-<token>/sse) is referenced the same way:
#       bash sse-with-token.sh \
#           'http://z890:8081/mcp/t-${AGENT_ZERO_MCP_TOKEN}/sse' AGENT_ZERO_MCP_TOKEN
#
#   A token-var of "-" means the URL carries no credential.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

if [ $# -lt 2 ]; then
  echo "usage: sse-with-token.sh <sse-url> <token-var> [extra args...]" >&2
  exit 64
fi

URL_TEMPLATE="$1"
TOKEN_VAR="$2"
shift 2

# Locate the node env: current tree first, main checkout as fallback.
PMOVES_DIR="$REPO_ROOT/pmoves"
if [ ! -f "$PMOVES_DIR/env.shared" ]; then
  GIT_COMMON="$(git -C "$REPO_ROOT" rev-parse --git-common-dir 2>/dev/null || true)"
  if [ -n "$GIT_COMMON" ]; then
    MAIN_ROOT="$(cd "$GIT_COMMON/.." && pwd 2>/dev/null || true)"
    if [ -n "$MAIN_ROOT" ] && [ -f "$MAIN_ROOT/pmoves/env.shared" ]; then
      PMOVES_DIR="$MAIN_ROOT/pmoves"
    fi
  fi
fi

LOADER="$PMOVES_DIR/scripts/with-env.sh"
if [ ! -f "$LOADER" ]; then
  echo "pmoves-mcp: env loader not found at $LOADER" >&2
  exit 1
fi

# The loader is SOURCED, not executed. A sourced script inherits the
# caller's positional parameters, and with-env.sh ends with
# `if [ $# -gt 0 ]; then exec "$@"; fi` -- sourcing it with arguments
# still in place makes the loader exec them itself, bypassing the token
# handling below entirely. Clearing $@ gives it the empty-argument case.
set --
# shellcheck disable=SC1090
. "$LOADER"

# Same substitution rules as with-pmoves-env.sh, and the same reason for the
# plain-name indirect lookup: ${!BASH_REMATCH[2]-} is an invalid indirect
# expansion, not an array read.
expand_ref() {
  local s="$1" whole name val
  while [[ "$s" =~ (\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)) ]]; do
    whole="${BASH_REMATCH[1]}"
    if [ -n "${BASH_REMATCH[2]:-}" ]; then
      name="${BASH_REMATCH[2]}"
    else
      name="${BASH_REMATCH[3]}"
    fi
    val="${!name-}"
    s="${s//"$whole"/"$val"}"
  done
  printf '%s' "$s"
}

URL="$(expand_ref "$URL_TEMPLATE")"

# The token is read into a shell variable and handed to mcp-remote as an
# argv element. It is never echoed and never written to disk.
TOKEN=""
if [ "$TOKEN_VAR" != "-" ]; then
  TOKEN="${!TOKEN_VAR-}"
  if [ -z "$TOKEN" ]; then
    echo "pmoves-mcp: token var $TOKEN_VAR is empty or unset" >&2
    exit 1
  fi
fi

cd "$REPO_ROOT"

# mcp-remote flags used here, and why:
#   --header "Name:Value"  the bearer. mcp-remote 0.15.2 parses this form
#                          (its --help text does not list it, but the flag
#                          exists and is parsed by parseCommandLineArgs).
#   --allow-http           these endpoints are plain http on the node's
#                          loopback / tailnet, not https.
#   --silent               keeps the bridge's stderr out of the MCP channel.
#   --connect-timeout      a bounded connect, so an unreachable endpoint
#                          fails fast instead of hanging the MCP server.
MCP_REMOTE_ARGS=(--allow-http --silent --connect-timeout 20)

if [ -z "$TOKEN" ]; then
  exec npx -y mcp-remote "$URL" "${MCP_REMOTE_ARGS[@]}" "$@"
fi

exec npx -y mcp-remote "$URL" \
  --header "Authorization:Bearer $TOKEN" \
  "${MCP_REMOTE_ARGS[@]}" "$@"
