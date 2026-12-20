#!/usr/bin/env bash
# with-pmoves-env.sh -- run a command with the PMOVES node environment loaded.
#
# WHY THIS EXISTS
#   MiniMax Code keeps its MCP server list in a local config file. PMOVES
#   credentials (CIPHER_API_TOKEN, NATS_URL, AGENT_ZERO_MCP_TOKEN,
#   SUPABASE_SERVICE_ROLE_KEY, ...) live in pmoves/env.shared, which the
#   fleet deliberately keeps OUT of every agent-readable config: the
#   launcher sources it and starts the client with the environment already
#   populated. A client that is started from a desktop GUI never gets that
#   for free.
#
#   So the MCP entry stores a COMMAND, not a secret. This wrapper is that
#   command: it loads the node env the same way the fleet launcher does and
#   then execs the server. No credential is ever written into an MCP config,
#   a command line, a log, or an agent transcript.
#
# USAGE
#   bash with-pmoves-env.sh <command> [args...]
#
#   $VAR and ${VAR} references in <args> are expanded AFTER the env is
#   loaded, so an arg may name a secret without carrying it:
#       with-pmoves-env.sh npx @supabase/mcp-server-postgrest \
#           --apiUrl "$SUPABASE_REST_URL" --apiKey "$SUPABASE_SERVICE_ROLE_KEY"
#
# WORKTREE BEHAVIOUR
#   env.shared is per NODE, not per checkout, so it is read from the main
#   checkout (the git common dir) when the current tree does not carry one.
#   The command itself runs against the CURRENT tree, so a worktree's
#   pmoves-nats-mcp/ is the code that gets exercised.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"

# Repo root that CONTAINS pmoves/scripts/mcp-minimax/ -> the tree we run in.
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"

# pmoves/ dir that holds the node env. Prefer the current tree; fall back to
# the main checkout so a worktree still gets this node's credentials.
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
# `if [ $# -gt 0 ]; then exec "$@"; fi` -- so sourcing it with this
# wrapper's arguments still in place makes the loader exec those
# arguments itself, unexpanded, and the expansion below never happens.
# Clearing $@ first gives the loader an empty argument list, which is the
# "just load the environment" case it was written for.
ORIG_ARGS=("$@")
set --
# shellcheck disable=SC1090
. "$LOADER"

# Expand $VAR / ${VAR} in one argument without eval. Only well-formed
# variable references are substituted; everything else is passed through.
#
# The indirect lookup goes through a PLAIN variable name. Writing it as
# ${!BASH_REMATCH[2]-} instead makes bash read "BASH_REMATCH[2]" as the
# NAME to dereference -- "[2]" is not a legal name -- so the expansion
# is an "invalid indirect expansion" error and the argument passes through
# unexpanded.
expand_arg() {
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

if [ ${#ORIG_ARGS[@]} -eq 0 ]; then
  echo "usage: with-pmoves-env.sh <command> [args...]" >&2
  exit 64
fi

EXPANDED=()
for arg in "${ORIG_ARGS[@]}"; do
  EXPANDED+=("$(expand_arg "$arg")")
done

cd "$REPO_ROOT"
exec "${EXPANDED[@]}"
