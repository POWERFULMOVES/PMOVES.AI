#!/usr/bin/env bash
# Pattern B consumer: install the newest CI CHIT bundle at the canonical
# user-scoped path so consumer nodes never juggle run IDs or paths.
#
# Producers vs consumers: only the LINUX ai-lab runners (spark, b850) can run
# sync-secrets-local.yml. The 4090 and 5090 DO have online Windows runners,
# but they are consumers: the workflow's `shell: bash` steps run under WSL
# bash there and die on the mangled Windows script path, so the workflow now
# refuses those targets. Windows nodes run THIS script instead.
#
#   make -C pmoves secrets-pull                # this script
#   make -C pmoves secrets-funnel-from-prod    # pull + materialize tier files
#
# Contract (SECRETS_DISTRIBUTION_PATTERNS.md, Pattern B):
#   - producer: .github/workflows/sync-secrets-local.yml uploads
#     chit-bundle-<target>-<run_id> with 1-day retention. The artifact holds
#     env.cgp.json.enc: the bundle SEALED with AES-256-GCM
#     (pmoves/tools/chit_bundle_crypto.py), bound to its run id, target and
#     repo. Until that seal existed the artifact was env.cgp.json itself --
#     base16 hex, which is an encoding, not encryption -- on a PUBLIC repo.
#   - consumer (this script): resolve the newest SUCCESSFUL run, pick this
#     node's bundle (PMOVES_NODE, default 5090; falls back to any
#     chit-bundle-*), DECRYPT it with this node's CHIT_BUNDLE_KEY, validate
#     the payload, install 0600 at CHIT_EXPORT_PATH.
#   - key (fail closed): CHIT_BUNDLE_KEY in the environment, else the file
#     named by CHIT_BUNDLE_KEY_FILE, else <bundle dir>/chit_bundle.key. With
#     none of them this script stops BEFORE any gh call -- no dispatch, no
#     download. An unsealed (legacy) artifact is refused, never installed.
#     When no unexpired bundle exists, it DISPATCHES the producer run itself,
#     waits for it, and installs that run's bundle (PMOVES_BUNDLE_NO_DISPATCH=1
#     restores the old fail-with-a-hint behaviour).
#
# History: originally shipped with PR #2214 but pmoves/scripts/secrets/ is
# gitignored, so the file never landed — the make target dangled until this
# restoration (PR #2310).
set -euo pipefail

REPO="${PMOVES_REPO:-POWERFULMOVES/PMOVES.AI}"
WORKFLOW="sync-secrets-local.yml"
NODE="${PMOVES_NODE:-5090}"
# Ordered producer targets for recovery dispatch hints. Must be LINUX
# runner-backed labels and must stay in step with PRODUCER_TARGETS in
# .github/workflows/sync-secrets-local.yml, which rejects any other target.
# (4090/5090 have Windows runners but are consumers -- dispatching
# targets=5090 fails fast by design.) PMOVES_BUNDLE_PRODUCER (singular) is the
# legacy override and is still honoured when the list is unset.
#
# Enrolling a new Linux producer = add its label in THREE places: this
# KNOWN_PRODUCERS, PRODUCER_TARGETS in sync-secrets-local.yml, and
# KNOWN_PRODUCERS in pmoves/tools/chit_provenance_check.py.
# pmoves/tests/test_secrets_funnel_producers.py::test_the_producer_lists_cannot_drift
# fails if they disagree.
KNOWN_PRODUCERS="spark,b850"
PRODUCERS="${PMOVES_BUNDLE_PRODUCERS:-${PMOVES_BUNDLE_PRODUCER:-$KNOWN_PRODUCERS}}"
# A stale override (e.g. PMOVES_BUNDLE_PRODUCER=5090) would print a dispatch
# hint the workflow refuses. Warn -- non-fatal, stderr -- and carry on.
for _p in ${PRODUCERS//,/ }; do
  case ",$KNOWN_PRODUCERS," in
    *",$_p,"*) ;;
    *) echo "⚠ producer label '$_p' is not a known Linux producer ($KNOWN_PRODUCERS); sync-secrets-local.yml will refuse targets=$_p" >&2 ;;
  esac
done
unset _p

# Canonical bundle path — mirrors mk/codex.mk CHIT_EXPORT_PATH resolution.
if [ -n "${CHIT_EXPORT_PATH:-}" ]; then
  DEST="$CHIT_EXPORT_PATH"
elif [ -n "${APPDATA:-}" ]; then
  DEST="$APPDATA/pmoves/chit/env.cgp.json"
else
  DEST="${XDG_CONFIG_HOME:-$HOME/.config}/pmoves/chit/env.cgp.json"
fi
# gh on Windows handles forward slashes; normalize backslashes for bash.
DEST="${DEST//\\//}"
DEST_DIR="$(dirname "$DEST")"

command -v gh >/dev/null || { echo "❌ gh CLI required"; exit 1; }

# Python that runs the decrypt + validation. PMOVES_PY is set by the make
# target to CODEX_PY (the project venv when present) and may be two words on
# Windows ("py -3"), hence the array.
read -r -a PYCMD <<< "${PMOVES_PY:-python}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CRYPTO="$SCRIPT_DIR/../tools/chit_bundle_crypto.py"

# BUNDLE KEY PREFLIGHT -- before any gh call. Dispatching a producer run, or
# downloading an artifact, that this node cannot decrypt only spends a CI run
# and leaves a sealed file lying around. The key is never printed or passed on
# argv; the decryptor reads it from the environment / key file itself.
if [ -z "${CHIT_BUNDLE_KEY:-}" ]; then
  if [ -n "${CHIT_BUNDLE_KEY_FILE:-}" ] && [ -s "$CHIT_BUNDLE_KEY_FILE" ]; then
    :
  elif [ -s "$DEST_DIR/chit_bundle.key" ]; then
    export CHIT_BUNDLE_KEY_FILE="$DEST_DIR/chit_bundle.key"
  else
    echo "❌ No CHIT bundle key on this node -- refusing to pull (nothing dispatched, nothing downloaded)."
    echo "   Pattern B artifacts are SEALED (AES-256-GCM) and this node needs the key to open them."
    echo "   The operator places it out of band (it is never inside the bundle), as one of:"
    echo "     - $DEST_DIR/chit_bundle.key  (mode 0600, the key on one line)"
    echo "     - CHIT_BUNDLE_KEY_FILE=<path to such a file>"
    echo "     - CHIT_BUNDLE_KEY in the environment"
    exit 1
  fi
fi

# Distinguish gh auth/API failures from a genuine absence of successful runs.
GH_ERR="$(mktemp)"
RUN_ID="$(gh run list --repo "$REPO" --workflow "$WORKFLOW" --status success \
  --limit 1 --json databaseId --jq '.[0].databaseId' 2>"$GH_ERR" || true)"
if [ -s "$GH_ERR" ] && { [ -z "$RUN_ID" ] || [ "$RUN_ID" = "null" ]; }; then
  echo "❌ gh query failed (auth/API error, NOT necessarily missing runs):"
  sed 's/^/   /' "$GH_ERR"
  command rm -- "$GH_ERR"
  exit 1
fi
command rm -- "$GH_ERR"

# Newest unexpired chit-bundle-* of a run, this node's own preferred.
# Prints "name<TAB>id<TAB>digest" (digest as the artifacts API reports it,
# "sha256:<hex>", empty when the API omits it), or nothing.
artifact_of() {
  gh api "repos/$REPO/actions/runs/$1/artifacts" \
    --jq "[.artifacts[]|select(.name|startswith(\"chit-bundle-\"))|select(.expired|not)]
          | (map(select(.name|startswith(\"chit-bundle-$NODE-\"))) + .) | .[0]
          | if . == null then empty else \"\\(.name)\\t\\(.id)\\t\\(.digest // \"\")\" end"
}
# split_artifact LINE -> sets ARTIFACT, ARTIFACT_ID, ARTIFACT_DIGEST
split_artifact() {
  ARTIFACT="" ARTIFACT_ID="" ARTIFACT_DIGEST=""
  IFS=$'\t' read -r ARTIFACT ARTIFACT_ID ARTIFACT_DIGEST <<< "$1" || true
}

# gh_run_field ID FIELD -- one run view query, fails soft (empty) so a
# transient API error cannot kill the caller under set -e.
gh_run_field() {
  local v
  v="$(gh run view "$1" --repo "$REPO" --json "$2" --jq ".$2" 2>/dev/null || true)"
  printf '%s\n' "${v//\"/}"  # gh --jq string output is quoted; strip for compare
}

# gh_retry CMD... -- up to 3 attempts against transient gh failures (rate
# limit, proxy hiccup). A command substitution like
#   before="$(gh run list ...)"
# under `set -e` aborts the whole script with ZERO output on the first
# failure -- the exact silent-death mode the PR review flagged. Every gh
# call whose failure is not itself the answer goes through here.
#
# stdout carries ONLY the command's stdout (stderr warnings must never be
# parsed as run ids or timestamps); on final failure the last stderr is
# replayed to stderr and the command's own exit code is returned. The rc is
# captured in the else-branch: `$?` read after a false `if ...; fi` is 0.
gh_retry() {
  local attempt=0 out rc=1 err
  err="$(mktemp)"
  while [ "$attempt" -lt 3 ]; do
    attempt=$((attempt + 1))
    if out="$("$@" 2>"$err")"; then
      command rm -- "$err"
      printf '%s\n' "$out"
      return 0
    else
      rc=$?
    fi
    if [ "$attempt" -lt 3 ]; then sleep $((attempt * 2)); fi
  done
  sed 's/^/   /' "$err" >&2
  command rm -- "$err"
  return "$rc"
}

# SELF-DISPATCH. Bundles live one day (deliberately: the artifact holds every
# prod secret), so on most days a consumer finds nothing to pull. Any node
# whose gh is authed may DISPATCH the producer run -- the producers themselves
# stay the Linux runners in $PRODUCERS. Opt out with PMOVES_BUNDLE_NO_DISPATCH=1.
DISPATCH_TIMEOUT="${PMOVES_BUNDLE_DISPATCH_TIMEOUT:-900}"
case "$DISPATCH_TIMEOUT" in
  ''|*[!0-9]*) echo "❌ PMOVES_BUNDLE_DISPATCH_TIMEOUT must be whole seconds (got '$DISPATCH_TIMEOUT')"; exit 1 ;;
esac
DISCOVER_TIMEOUT="${PMOVES_BUNDLE_DISCOVER_TIMEOUT:-60}"
POLL_INTERVAL="${PMOVES_BUNDLE_POLL_INTERVAL:-10}"
self_dispatch() {
  local why="$1" before floor_ts floor new="" id created best_ts="" dispatch_out deadline
  if [ "${PMOVES_BUNDLE_NO_DISPATCH:-0}" = "1" ]; then
    echo "❌ $why"
    echo "   Self-dispatch is off (PMOVES_BUNDLE_NO_DISPATCH=1). Dispatch a fresh run on the Linux producers ($PRODUCERS):"
    echo "   gh workflow run $WORKFLOW --ref main -f targets=$PRODUCERS"
    exit 1
  fi
  echo "→ $why"
  echo "→ Self-dispatching $WORKFLOW on the Linux producers ($PRODUCERS)"
  # Pre-dispatch snapshot. If it cannot be taken, STOP: an empty floor would
  # make every recent workflow_dispatch run look "new", including old and
  # foreign ones, so we would install whatever happened to be there.
  if ! floor_ts="$(gh_retry gh run list --repo "$REPO" --workflow "$WORKFLOW" --limit 1 \
      --json createdAt --jq '.[0].createdAt // "0"')" \
     || ! before="$(gh_retry gh run list --repo "$REPO" --workflow "$WORKFLOW" --limit 20 \
      --json databaseId --jq '[.[].databaseId|tostring]|join(",")')"; then
    echo "❌ Could not snapshot existing $WORKFLOW runs before dispatching (gh error above); nothing dispatched."
    exit 1
  fi
  floor="${floor_ts//\"/}"
  before=",$before,"
  if ! dispatch_out="$(gh workflow run "$WORKFLOW" --repo "$REPO" --ref main -f "targets=$PRODUCERS" 2>&1)"; then
    [ -n "$dispatch_out" ] && printf '%s\n' "$dispatch_out" | sed 's/^/   /'
    echo "❌ Dispatch refused (gh needs a token with workflow/actions:write scope). Run by hand:"
    echo "   gh workflow run $WORKFLOW --ref main -f targets=$PRODUCERS"
    exit 1
  fi
  [ -n "$dispatch_out" ] && printf '%s\n' "$dispatch_out" | sed 's/^/   /'
  # EXACT correlation first: gh versions that get the run id back from the
  # dispatch API print the created run's URL. That id IS our run -- no race.
  new="$(printf '%s\n' "$dispatch_out" | sed -n 's|.*/actions/runs/\([0-9][0-9]*\).*|\1|p' | head -1)"
  if [ -z "$new" ]; then
    # FALLBACK correlation (older gh, no URL). A candidate must be a
    # workflow_dispatch run absent from the pre-dispatch snapshot whose
    # SERVER-side createdAt is strictly newer than the floor (immune to local
    # clock skew). Among candidates take the OLDEST: two consumers that
    # dispatch concurrently from the same floor then converge on the same
    # run instead of each adopting whichever appeared last. A foreign run
    # can still be adopted in that race; it has identical inputs, and a
    # failure in it fails this pull CLOSED (nothing installed) -- re-run.
    local disc_deadline=$((SECONDS + DISCOVER_TIMEOUT))
    while [ "$SECONDS" -lt "$disc_deadline" ]; do
      for id in $(gh_retry gh run list --repo "$REPO" --workflow "$WORKFLOW" \
          --event workflow_dispatch --limit 20 --json databaseId --jq '.[].databaseId' || true); do
        case "$before" in *",$id,"*) continue ;; esac
        created="$(gh_run_field "$id" createdAt)"
        [ -n "$created" ] && [ "$created" \> "$floor" ] || continue
        if [ -z "$best_ts" ] || [ "$created" \< "$best_ts" ]; then new="$id"; best_ts="$created"; fi
      done
      [ -n "$new" ] && break
      sleep 5
    done
    [ -n "$new" ] || { echo "❌ Dispatched, but no new workflow_dispatch run appeared within ${DISCOVER_TIMEOUT}s."; exit 1; }
    echo "→ Adopted run $new (createdAt $best_ts > pre-dispatch floor $floor)"
  else
    echo "→ Dispatched run $new (id returned by the dispatch API)"
  fi
  echo "→ Waiting for run $new (timeout ${DISPATCH_TIMEOUT}s): gh run view $new --repo $REPO"
  # ONE deadline for the whole wait, tracked by bash's SECONDS, so it holds on
  # every platform (stock macOS has no `timeout`) and is never paid twice.
  # `gh run watch` is only a fast path: it does not support fine-grained PATs
  # (`gh run watch --help`), so any non-zero exit falls through to polling
  # run status -- which those tokens can read -- for the time that remains.
  deadline=$((SECONDS + DISPATCH_TIMEOUT))
  if command -v timeout >/dev/null \
     && timeout "$DISPATCH_TIMEOUT" gh run watch "$new" --repo "$REPO" --exit-status --interval "$POLL_INTERVAL" >/dev/null 2>&1; then
    RUN_ID="$new"; return 0
  fi
  local status="" conclusion=""
  while :; do
    status="$(gh_run_field "$new" status)"
    [ "$status" = "completed" ] && break
    [ "$SECONDS" -lt "$deadline" ] || break
    sleep "$POLL_INTERVAL"
  done
  [ "$status" = "completed" ] && conclusion="$(gh_run_field "$new" conclusion)"
  if [ "$status" != "completed" ] || [ "$conclusion" != "success" ]; then
    echo "❌ Run $new did not succeed in time (status=${status:-unknown} conclusion=${conclusion:-unknown}). Is a producer runner ($PRODUCERS) online?"
    echo "   gh run view $new --repo $REPO"
    exit 1
  fi
  RUN_ID="$new"
}

if [ -z "$RUN_ID" ] || [ "$RUN_ID" = "null" ]; then
  self_dispatch "No successful $WORKFLOW run found."
fi

split_artifact "$(artifact_of "$RUN_ID")"
if [ -z "$ARTIFACT" ]; then
  self_dispatch "Run $RUN_ID has no unexpired chit-bundle-* artifact (retention is 1 day)."
  split_artifact "$(artifact_of "$RUN_ID")"
  [ -n "$ARTIFACT" ] || { echo "❌ Run $RUN_ID succeeded but uploaded no chit-bundle-* artifact (the producer skips the upload when it has no CHIT_BUNDLE_KEY -- see the run's annotations)."; exit 1; }
fi
# The target the artifact was sealed for: chit-bundle-<target>-<run_id>.
ART_TARGET="${ARTIFACT#chit-bundle-}"
ART_TARGET="${ART_TARGET%-"$RUN_ID"}"


TMP="$(mktemp -d)"
STAGE=""
PROV_STAGE=""
# Remove the download dir AND any staged copy left by a failure between
# staging and the rename (set -e aborts there), so no partial bundle lingers.
cleanup() {
  command rm -r -f -- "$TMP"
  if [ -n "$STAGE" ] && [ -e "$STAGE" ]; then command rm -- "$STAGE" || true; fi
  if [ -n "$PROV_STAGE" ] && [ -e "$PROV_STAGE" ]; then command rm -- "$PROV_STAGE" || true; fi
}
trap cleanup EXIT
echo "→ Downloading $ARTIFACT from run $RUN_ID"
gh run download "$RUN_ID" --repo "$REPO" --name "$ARTIFACT" --dir "$TMP"

SEALED="$(find "$TMP" -name 'env.cgp.json.enc' | head -1)"
if [ -z "$SEALED" ]; then
  if [ -n "$(find "$TMP" -name 'env.cgp.json' | head -1)" ]; then
    echo "❌ $ARTIFACT holds an UNSEALED env.cgp.json (pre-encryption producer). Refusing to install it."
    echo "   Dispatch a fresh producer run so a sealed artifact exists, then re-run secrets-pull."
  else
    echo "❌ Artifact did not contain env.cgp.json.enc"
  fi
  exit 1
fi

# DECRYPT + AUTHENTICATE. A wrong key, a tampered envelope, or an envelope
# sealed for a different run / target / repo fails here, and the existing
# bundle is left exactly as it was. The plaintext lands in $TMP (mktemp -d,
# owner-only) and is removed by the EXIT trap.
BUNDLE="$TMP/env.cgp.json"
if ! "${PYCMD[@]}" "$CRYPTO" open --in "$SEALED" --out "$BUNDLE" \
     --expect-run-id "$RUN_ID" --expect-target "$ART_TARGET" --expect-repo "$REPO"; then
  echo "❌ Could not open the sealed bundle (wrong/missing CHIT_BUNDLE_KEY, tampered artifact, or a bundle sealed for another run) -- keeping any existing bundle."
  exit 1
fi

# Validate the payload BEFORE touching the destination — an empty/corrupt
# artifact must never clobber a working bundle.
"${PYCMD[@]}" - "$BUNDLE" <<'PYEOF' || { echo "❌ Downloaded bundle failed validation — keeping any existing bundle."; exit 1; }
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    data = json.load(fh)
if not isinstance(data, dict) or not data:
    raise SystemExit("empty or non-object CGP payload")
PYEOF

mkdir -p "$DEST_DIR"
# Owner-only perms, atomic replace: stage next to the destination, then move
# over any old bundle (matches the workflow's 0600 install). The stage is
# CREATED 0600 under umask 077: CGP is an encoding, not encryption, so a
# cp-then-chmod would leave cleartext world-readable (umask 022 -> 0644) for
# the gap between the two. The chmod stays as belt-and-braces.
STAGE="$DEST.tmp.$$"
(umask 077; cp "$BUNDLE" "$STAGE")
chmod 600 "$STAGE"
# -f: on a producer node the runner (root) may own the old bundle; without -f
# mv PROMPTS on a tty before replacing a read-only file.
mv -f -- "$STAGE" "$DEST"

# PROVENANCE MARKER -- who wrote this bundle.
#
# `chit-export` writes to the SAME path (CHIT_EXPORT_PATH, mk/codex.mk:4), and it
# runs as the second step of `secrets-rotate`. So rotating ANY unrelated secret
# silently replaces a CI bundle with a local export derived from env.shared --
# which is a strict subset, because prod-only keys never live in env.shared.
#
# Measured 2026-09-03 on the 4090: MINIMAX_TOKEN_PLAN_API_KEY arrived via this
# bundle, reached env.tier-llm, and TensorZero came up healthy. Three later
# `secrets-rotate` runs (for NATS_PASSWORD and DEFAULT_VOICE_PROVIDER) each
# overwrote the bundle, the next ordinary funnel regenerated env.tier-llm without
# the key, and the gateway crash-looped again hours later -- presenting as an
# unrelated regression in a service nobody had touched.
#
# Nothing warned, because a producer and a consumer shared one path with no way
# to tell the two apart. This marker is that way: chit-export reads it and
# refuses rather than clobbering a bundle it did not produce.
#
# Stage-and-rename, like the bundle above. On a PRODUCER node the runner
# container (root) stamps this same marker through its bind mount, leaving it
# root-owned 0600; a direct `> "$DEST.provenance"` from the operator then fails
# with "Permission denied" (measured on B850, 2026-09-25) and the marker keeps
# naming the runner's artifact instead of the one just installed. A rename only
# needs write permission on the (user-owned) directory, so it replaces it;
# -f because mv would otherwise PROMPT on a tty for a read-only destination.
#
# artifact_id / artifact_digest: what the artifacts API reported for the
# artifact we pulled, so chit_provenance_check can re-ask the API and compare.
# bundle_sha256: digest of the bundle as installed, so the check can tell
# whether the marker still describes the file next to it.
BUNDLE_SHA256="$("${PYCMD[@]}" -c 'import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$DEST" 2>/dev/null || true)"
PROV_STAGE="$DEST.provenance.tmp.$$"
if (umask 077; printf '%s\n' \
     "source=ci" \
     "artifact=$ARTIFACT" \
     "installed_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
     "artifact_id=$ARTIFACT_ID" \
     "artifact_digest=$ARTIFACT_DIGEST" \
     "artifact_sealed=AES-256-GCM" \
     "bundle_sha256=$BUNDLE_SHA256" \
     > "$PROV_STAGE") 2>/dev/null \
   && chmod 600 "$PROV_STAGE" 2>/dev/null \
   && mv -f -- "$PROV_STAGE" "$DEST.provenance" 2>/dev/null; then
  :
else
  if [ -e "$PROV_STAGE" ]; then command rm -- "$PROV_STAGE" 2>/dev/null || true; fi
  echo "⚠ Could not write the provenance marker $DEST.provenance -- chit-export may not recognise this bundle as CI-pulled."
fi

echo "✔ CHIT bundle installed at $DEST (artifact: $ARTIFACT, sealed AES-256-GCM, decrypted locally, mode 0600)"
echo "  Next: make -C pmoves secrets-funnel-sync-from-bundle (or the one-shot secrets-funnel-from-prod)"
