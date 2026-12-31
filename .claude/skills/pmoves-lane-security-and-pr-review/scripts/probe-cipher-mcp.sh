#!/usr/bin/env bash
# Probe cipher's MCP endpoint the way a harness client does: streamable HTTP JSON-RPC at /mcp.
#
# WHY: an MCP client's config decides which artifact serves a request. For crush on PMOVES-SPARK
# `~/.config/crush/crush.json` carries mcp.pmoves-cipher = {"type":"http","url":"http://localhost:8105/mcp"},
# so the CONTAINER answers and no repo-side `dist/` is involved. Testing `POST /api/memory` instead
# tests a route the client never uses (and which caps content at 10,000 chars, so it cannot even
# represent the failing input).
#
# What it proves: whether `pmoves_cipher_store` / `pmoves_cipher_session_save` succeed through the
# real transport, and — with a payload over 10,000 chars — whether you get the body-validator cap
# (`too_big`) or something worse. A successful save reports {"embedded": true}, which is the field
# that matters: the vector path can fail while the call still looks fine.
#
# USAGE
#   scripts/probe-cipher-mcp.sh                        # store, default size
#   SIZE=160000 scripts/probe-cipher-mcp.sh            # deliberately over the 10k-char cap
#   TOOL=pmoves_cipher_session_save scripts/probe-cipher-mcp.sh
#   URL=http://127.0.0.1:8105/mcp AGENT=spark-keel scripts/probe-cipher-mcp.sh
#
# TOKEN: read from $CIPHER_TOKEN, else from $TOKEN_FILE, else from a pmoves/.env.local key
# (KEY_NAME, default CIPHER_TOKEN_SPARK_KEEL). It is never placed on a command line — the value
# goes into a 0600 temp file and is read by python. Interpolating a secret into a shell string is
# how commands get corrupted: the value can be redacted mid-flight, deleting a quote.
set -euo pipefail

URL="${URL:-http://127.0.0.1:8105/mcp}"
AGENT="${AGENT:-spark-keel}"
TOOL="${TOOL:-pmoves_cipher_store}"
SIZE="${SIZE:-2000}"
KEY_NAME="${KEY_NAME:-CIPHER_TOKEN_SPARK_KEEL}"
REPO_ENV="${REPO_ENV:-$HOME/agent-zero/PMOVES.AI/pmoves/.env.local}"

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
tokfile="$tmp/token"; umask 077

if [ -n "${CIPHER_TOKEN:-}" ]; then
  printf '%s' "$CIPHER_TOKEN" > "$tokfile"
elif [ -n "${TOKEN_FILE:-}" ] && [ -r "$TOKEN_FILE" ]; then
  cp "$TOKEN_FILE" "$tokfile"
elif [ -r "$REPO_ENV" ]; then
  python3 - "$REPO_ENV" "$KEY_NAME" "$tokfile" <<'PY'
import sys
path, name, out = sys.argv[1], sys.argv[2], sys.argv[3]
val = ""
for line in open(path, encoding="utf-8", errors="replace"):
    if line.startswith(name + "="):
        val = line.split("=", 1)[1].strip()
        break
open(out, "w").write(val)
PY
else
  echo "no token source: set CIPHER_TOKEN, TOKEN_FILE, or REPO_ENV" >&2; exit 2
fi

[ -s "$tokfile" ] || { echo "token is empty — check $KEY_NAME in $REPO_ENV" >&2; exit 2; }
echo "token staged ($(wc -c < "$tokfile" | tr -d ' ') bytes) · url=$URL · tool=$TOOL · size=$SIZE"

python3 - "$URL" "$AGENT" "$TOOL" "$SIZE" "$tokfile" <<'PY'
import json, sys, urllib.error, urllib.request

url, agent, tool, size, tokfile = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
token = open(tokfile).read().strip()


def rpc(payload, session=None, timeout=300):
    headers = {"Content-Type": "application/json",
               "Accept": "application/json, text/event-stream",
               "Authorization": "Bearer " + token}
    if session:
        headers["mcp-session-id"] = session
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8", "replace")


def sse(raw):
    """MCP replies as server-sent events; the last data: line is the response."""
    out = None
    for line in raw.splitlines():
        if line.startswith("data:"):
            body = line[5:].strip()
            if body:
                try:
                    out = json.loads(body)
                except json.JSONDecodeError:
                    pass
    if out is None:
        try:
            out = json.loads(raw)
        except json.JSONDecodeError:
            out = {"raw": raw[:300]}
    return out


st, hdrs, raw = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                     "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                                "clientInfo": {"name": "probe", "version": "1"}}})
print(f"initialize -> HTTP {st}")
if st != 200:
    print("body:", raw[:300]); sys.exit(1)
session = hdrs.get("mcp-session-id") or hdrs.get("Mcp-Session-Id")
if not session:
    print("WARN: no mcp-session-id header (some servers reply statelessly); continuing")

rpc({"jsonrpc": "2.0", "method": "notifications/initialized"}, session=session)

text = ("probe content " * (size // 15 + 1))[:size]
print(f"payload: {len(text)} chars (~{len(text)//4} est. tokens)")

args = {"agentId": agent, "content": text, "category": "context", "tags": ["probe"]}
if tool.endswith("session_save"):
    args = {"agentId": agent, "summary": text, "harness": "probe", "model": "probe"}
if tool.endswith("search") or tool.endswith("recall"):
    args = {"agentId": agent, "query": text}

st, _, raw = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                  "params": {"name": tool, "arguments": args}}, session=session)
body = sse(raw)
print(f"{tool} -> HTTP {st}")

if "error" in body:
    msg = json.dumps(body["error"])
    print("ERROR:", msg[:400])
    if "too_big" in msg:
        print("\nReading: this is the 10,000-CHARACTER body-validator cap, not the embedding window.")
        print("  ~2,500 tokens, so this surface can never reproduce an 8192-token overflow.")
    elif "exceed_context_size_error" in msg:
        print("\nReading: the embedder itself refused — the request reached it, unsharded.")
    sys.exit(1)

text_out = "".join(c.get("text", "") for c in (body.get("result", {}).get("content") or [])
                   if c.get("type") == "text")
print("result:", text_out[:300])
ok = "embedded" in text_out.lower() and "true" in text_out.lower()
print("\nPASS — embedded: true" if ok else "\nCHECK — no 'embedded: true' in the result; the vector path may have failed silently")
sys.exit(0 if ok else 1)
PY
