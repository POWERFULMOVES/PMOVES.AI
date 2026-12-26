#!/usr/bin/env bash
# a0_instance_up.sh — preflight, permissions, presets seed and start for ONE named Agent Zero instance.
#
# Known Road: `make up-a0-darkxside` / `make up-a0-spark` / `make up-a0-cartographer` (mk/a0-instances.mk),
# which is the only supported way in -- it supplies the compose prefix. In plan
# mode the script performs the whole preflight and stops: nothing is granted,
# seeded or started.
#
# WHY A SCRIPT AND NOT A RECIPE
#   The instance's correctness is a property of the RENDERED compose project
#   and of the presets file the runtime will really open, and a make recipe
#   cannot hold that much shell without becoming unreadable. It also keeps
#   every mutating step out of any recipe line that contains $(MAKE): GNU make
#   executes those even under `make -n`.
#
# WHAT IT REFUSES (fail-closed, before anything is changed)
#   1. the compose render fails (base layer + instances overlay),
#   2. an external network the instance joins does not exist,
#   3. the image is not present locally (the instances have no build stanza),
#   4. an A0_SET_*model override contradicts the presets lane (A0 ignores it),
#   5. a bind dir is owned by neither the operator nor the runtime user,
#   6. a compose service the LANE names has no running container,
#   7. that service shares no network with the instance.
#   6 and 7 are the Ollama reach contract for a0-spark. The stock
#   pmoves-agent-zero-1 failed exactly there: its presets pointed at the
#   docker0 host gateway while it sat only on internal networks.
#
# WHICH LANE IS CHECKED, AND WHY THAT ONE
#   A0 2.5 resolves models from usr/plugins/_model_config/presets.yaml and
#   ignores A0_SET_<role>_model_*. Bring-up seeds that file from the
#   checked-in variant ONCE and never overwrites it. So the lane that will be
#   used is the LIVE file when one exists, else the variant about to be
#   seeded. tools/a0_instances.py `lane` reads exactly that and the script
#   reach-checks the hosts THAT lane names -- not the A0_SET_ env.
#
# WHAT IT CHANGES ON THE HOST (outside Docker)
#   Creates the instance's data/a0-instances/<name> bind dirs and grants the
#   container's runtime user (uid 65532) rwX on them with an ACL, on
#   OPERATOR-owned entries only: entries the container wrote as the runtime
#   user are already theirs, and an ACL change on them would be EPERM. So a
#   re-run on a populated tree is a no-op for those. Ownership never changes.
#
# ACCEPTANCE
#   After `compose up` the script waits (bounded) for the connector and runs
#   tools/a0_instances.py `prove`: one-token completions on each model lane,
#   run inside the instance, status only. A dead lane fails the bring-up.
#
# WHAT IT NEVER DOES
#   Overwrite a live presets.yaml, read or print an env file, run `compose
#   down` (shared project networks), pull an image, or use sudo.
#
# DRY_RUN -- the truth table of the sibling target up-a0-archon-scoped
#   (Makefile): dry unless the value is one of 0 / false / no / off or empty.
#   So `true`, `yes`, `on` and `1` are all plan mode, here as well as in make:
#   a direct caller cannot get a real bring-up out of DRY_RUN=true.
#
# Environment (set by mk/a0-instances.mk):
#   A0_INSTANCE                 darkxside | spark | cartographer
#   A0_INSTANCES_COMPOSE_ARGS   compose prefix: env-files + `-f` base + overlay
#   DRY_RUN                     see above
#   PROJECT                     compose project (pmoves)
#   PMOVES_DIR                  pmoves/ (default: the parent of this script)
#   PYTHON                      python interpreter with PyYAML (default python3)
#   A0_RUNTIME_UID              uid the stock A0 image runs as (65532; see its Dockerfile)
#   A0_UP_ACCEPT                1 (default): prove connector + lanes after start and
#                               fail if dead; 0: skip the proof
#   A0_UP_WAIT                  seconds to poll the connector for before proving (600)
set -euo pipefail

usage() {
  echo "usage: make up-a0-darkxside | make up-a0-spark | make up-a0-cartographer [DRY_RUN=1]" >&2
}

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

# The last lines of a captured stderr, on one line: a refusal names its cause.
# The tool prefixes its own refusals with "ERROR: "; this script adds one too,
# so the inner prefix is dropped rather than printed twice.
tail_of() {
  tail -n 2 "$1" | tr '\n' ' ' | sed -e 's/ *$//' -e 's/^ERROR: //'
}

INSTANCE="${A0_INSTANCE:-}"
DRY_RUN="${DRY_RUN:-}"
PROJECT="${PROJECT:-pmoves}"
PMOVES_DIR="${PMOVES_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
PYTHON_BIN="${PYTHON:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 || PYTHON_BIN=python3
TOOL="$PMOVES_DIR/tools/a0_instances.py"

is_dry_run() {
  local value="$DRY_RUN"
  value="${value#"${value%%[![:space:]]*}"}" # leading whitespace
  value="${value%"${value##*[![:space:]]}"}" # trailing whitespace
  case "$value" in "" | 0 | false | no | off) return 1 ;; *) return 0 ;; esac
}

[ -n "$INSTANCE" ] || { usage; fail "A0_INSTANCE is not set"; }
case "$INSTANCE" in
  darkxside | spark | cartographer) service="a0-$INSTANCE" ;;
  *) usage; fail "A0_INSTANCE must be darkxside, spark or cartographer (got '$INSTANCE')" ;;
esac
# shellcheck disable=SC2154
[ -n "${A0_INSTANCES_COMPOSE_ARGS:-}" ] || fail "A0_INSTANCES_COMPOSE_ARGS is not set -- run through make (mk/a0-instances.mk)"
[ -f "$TOOL" ] || fail "$TOOL is missing"
[ -f "$PMOVES_DIR/docker-compose.a0-instances.yml" ] || fail "docker-compose.a0-instances.yml is missing under $PMOVES_DIR"

# Word-splitting is intended: the prefix is a list of `--env-file X` / `-f Y`
# tokens with no spaces inside a token.
# shellcheck disable=SC2086
compose() {
  docker compose -p "$PROJECT" --project-directory "$PMOVES_DIR" $A0_INSTANCES_COMPOSE_ARGS "$@"
}

tool() { # tool <command> : the rendered project on stdin, stderr captured
  printf '%s' "$render" | PMOVES_DIR="$PMOVES_DIR" "$PYTHON_BIN" "$TOOL" "$1" "$service" "${@:2}" 2>"$err"
}

err="$(mktemp)"
trap 'rm -f "$err"' EXIT

# ---- 1. render (its stderr is kept: a failed render says why) ----------------
if ! render="$(compose config --format json 2>"$err")"; then
  fail "compose render failed -- run: make a0-instances-render -- $(tail_of "$err")"
fi
if ! fields="$(tool fields)"; then exit 1; fi # the tool printed its reason
eval "$fields" # service container image usr_dir + arrays networks external_networks ports a0_mounts
echo "=== $service: image $image | ports [${ports[*]-}] | networks [${networks[*]-}] ==="

# ---- 2. the lane that will actually be used -----------------------------------
if ! lane_fields="$(tool lane)"; then
  fail "model lane refused -- $(tail_of "$err")"
fi
eval "$lane_fields" # lane_source lane_selection lane_presets lane_chat lane_utility lane_embedding
#                   + arrays lane_compose_hosts lane_external_hosts
echo "lane: $lane_source presets $lane_presets (selection \"$lane_selection\")"
echo "      chat      $lane_chat"
echo "      utility   $lane_utility"
echo "      embedding $lane_embedding"

# ---- 3. external networks must pre-exist (compose adopts, never creates) -----
for net in ${external_networks[@]+"${external_networks[@]}"}; do
  docker network inspect "$net" >/dev/null 2>&1 ||
    fail "network $net is external and does not exist -- make -C pmoves ensure-overlay-networks"
done

# ---- 4. the image must be local ------------------------------------------------
# There is no build stanza. `make up-agents` is NOT the road to the image on a
# node that already runs the stock A0: it is a monolith `up -d` over ten shared
# services and recreates every one whose rendered config differs from its
# running container -- on SPARK that is the stock agent-zero itself.
if ! docker image inspect "$image" >/dev/null 2>&1; then
  echo "ERROR: image $image is not present locally and the instances have no build stanza." >&2
  echo "       Build it WITHOUT touching any container:  make -C pmoves a0-instances-stock-image" >&2
  echo "       On a node whose stock A0 runs the published image, point the instances at that ref:" >&2
  echo "         A0_INSTANCE_IMAGE=<the stock's image> make -C pmoves up-a0-$INSTANCE" >&2
  echo "       Do NOT use up-agents for this on a node that runs the stack: it recreates drifted services." >&2
  exit 1
fi

# ---- 5. reach: every compose service the LANE names must share a network ------
for host in ${lane_external_hosts[@]+"${lane_external_hosts[@]}"}; do
  echo "reach: $host is not a compose service of this stack -- not pre-checked (external host)"
done
for host in ${lane_compose_hosts[@]+"${lane_compose_hosts[@]}"}; do
  # No pipeline: under `set -o pipefail` a failing `docker ps` inside `$(...)`
  # would abort the assignment silently and blame the wrong step.
  cids="$(docker ps -q \
    --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$host")" || fail "docker ps failed looking for $host"
  cid="${cids%%$'\n'*}"
  if [ -z "$cid" ]; then
    echo "ERROR: the lane of $service names $host, but no $host container of project $PROJECT is running." >&2
    # `up-ollama` is safe exactly when the container is absent: it creates it.
    # With one running but drifted it would recreate it (SPARK: running config
    # hash bd3aa3b8..., rendered 3d3dce9c...).
    echo "       Start it ONLY because it is absent:  make -C pmoves up-ollama" >&2
    exit 1
  fi
  host_nets="$(docker inspect "$cid" \
    --format '{{range $k, $v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}' | sort)"
  # `comm -12 A - <<<B`: lines common to the instance's networks (A) and the
  # host's networks (B on stdin).
  shared="$(comm -12 \
    <(printf '%s\n' ${networks[@]+"${networks[@]}"} | sort) - <<<"$host_nets")"
  if [ -z "$shared" ]; then
    fail "$service shares no network with $host ($cid) -- bring-up refused"
  fi
  echo "reach: $service -> $host on: $(echo $shared) ($cid)"
done

# ---- 6. permissions: plan always, apply only for real --------------------------
# tools/a0_instances.py `grant` plans first and refuses before changing
# anything when a bind dir belongs to neither the operator nor the runtime
# user; it then grants by ACL on operator-owned entries only, so a re-run on a
# populated tree does not hit EPERM on what the container wrote.
grant_args=()
is_dry_run || grant_args+=(--apply)
if ! printf '%s' "$render" | PMOVES_DIR="$PMOVES_DIR" "$PYTHON_BIN" "$TOOL" grant "$service" ${grant_args[@]+"${grant_args[@]}"}; then
  exit 1 # the tool printed its reason (setfacl's own stderr included)
fi

# ---- 7. plan mode stops here ----------------------------------------------------
if is_dry_run; then
  dst="$usr_dir/plugins/_model_config/presets.yaml"
  if [ -f "$dst" ]; then echo "presets: live file kept ($dst) -- it is the lane above"
  else echo "presets: would seed $dst <- config/agent-zero/model-presets-$service.yaml -- that file is the lane above"; fi
  echo "then:   compose up -d $service"
  if [ "${A0_UP_ACCEPT:-1}" = "1" ]; then
    echo "then:   wait up to ${A0_UP_WAIT:-600}s for the connector and prove each model lane (status only)"
  else
    echo "then:   no acceptance (A0_UP_ACCEPT=0) -- prove the lane separately: make -C pmoves a0-$INSTANCE-prove"
  fi
  echo "DRY_RUN=$DRY_RUN: preflight passed; nothing granted, seeded or started."
  exit 0
fi

# ---- 8. seed (only when nothing is live), then start ---------------------------
dst="$usr_dir/plugins/_model_config/presets.yaml"
variant="$PMOVES_DIR/config/agent-zero/model-presets-$service.yaml"
if [ ! -f "$dst" ]; then
  # The directory carries a DEFAULT acl since step 6, so the copied file is
  # writable by the runtime user as well as by the operator.
  mkdir -p "$(dirname "$dst")" && cp "$variant" "$dst"
  echo "presets: seeded $dst <- config/agent-zero/model-presets-$service.yaml"
else
  echo "presets: live file kept ($dst)"
fi
compose up -d "$service"

# ---- 9. acceptance: the connector and the model lanes, never /healthz ---------
# /healthz answers 200 while the supervisor's own probe masks a 404 on the
# connector path as ok, and it never touches the model. So bring-up ends on
# `prove`: the connector contract called directly, then a one-token completion
# on each lane INSIDE the instance (status only). A cold boot takes minutes,
# hence the bounded wait for the connector.
if [ "${A0_UP_ACCEPT:-1}" = "1" ]; then
  echo "acceptance: waiting up to ${A0_UP_WAIT:-600}s for the connector, then proving each model lane"
  if ! printf '%s' "$render" | PMOVES_DIR="$PMOVES_DIR" "$PYTHON_BIN" "$TOOL" prove "$service" \
    --wait "${A0_UP_WAIT:-600}"; then
    echo "ERROR: $service was started but is NOT acceptable (report above)." >&2
    echo "       A cold boot can outrun the wait (A0_UP_WAIT): re-run  make -C pmoves a0-$INSTANCE-prove" >&2
    exit 1
  fi
else
  echo "acceptance skipped (A0_UP_ACCEPT=0) -- prove the lane:  make -C pmoves a0-$INSTANCE-prove"
fi
