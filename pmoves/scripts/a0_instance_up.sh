#!/usr/bin/env bash
# a0_instance_up.sh — preflight, presets seed and start for ONE named Agent Zero instance.
#
# Known Road: `make up-a0-darkxside` / `make up-a0-spark` (mk/a0-instances.mk),
# which is the only supported way in -- it supplies the compose prefix. With
# DRY_RUN=1 the script performs the preflight and stops: nothing is seeded and
# no container is created.
#
# WHY A SCRIPT AND NOT A RECIPE
#   The instance's correctness is a property of the RENDERED compose project,
#   and a make recipe cannot hold that much shell without becoming unreadable.
#   It also keeps every mutating step out of any recipe line that contains
#   $(MAKE): GNU make executes those even under `make -n`.
#
# WHAT IT REFUSES (fail-closed, before anything is created)
#   1. the compose render fails (base layer + instances overlay),
#   2. an external network the instance joins does not exist,
#   3. the image is not present locally (the instances have no build stanza),
#   4. a model URL names a compose service with no running container,
#   5. that service shares no network with the instance.
#   4 and 5 are the Ollama reach contract for a0-spark. The stock
#   pmoves-agent-zero-1 failed exactly there: its presets pointed at the
#   docker0 host gateway while it sat only on internal networks.
#
# WHAT IT NEVER DOES
#   Overwrite a live presets.yaml (an operator may switch lanes in the UI),
#   read or print an env file, run `compose down` (shared project networks),
#   pull an image, or use sudo / change ownership of anything.
#
# WHAT IT CHANGES ON THE HOST (outside Docker)
#   Creates the instance's data/a0-instances/<name> bind dirs and grants the
#   container's runtime user (uid 65532) rwX on them with an ACL. Without
#   that the runtime cannot write /a0 (Known Road failure 1). Ownership stays
#   with the operator.
#
# Environment (set by mk/a0-instances.mk):
#   A0_INSTANCE                 darkxside | spark
#   A0_INSTANCES_COMPOSE_ARGS   compose prefix: env-files + `-f` base + overlay
#   DRY_RUN                     1 = preflight only
#   PROJECT                     compose project (pmoves)
#   PMOVES_DIR                  pmoves/ (default: the parent of this script)
#   PYTHON                      python interpreter with the stdlib (default python3)
#   A0_RUNTIME_UID              uid the stock A0 image runs as (65532; see its Dockerfile)
set -euo pipefail

usage() {
  echo "usage: make up-a0-darkxside | make up-a0-spark [DRY_RUN=1]" >&2
}

fail() {
  echo "ERROR: $*" >&2
  exit 1
}

INSTANCE="${A0_INSTANCE:-}"
DRY_RUN="${DRY_RUN:-0}"
PROJECT="${PROJECT:-pmoves}"
PMOVES_DIR="${PMOVES_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
PYTHON_BIN="${PYTHON:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 || PYTHON_BIN=python3

[ -n "$INSTANCE" ] || { usage; fail "A0_INSTANCE is not set"; }
case "$INSTANCE" in
  darkxside | spark) service="a0-$INSTANCE" ;;
  *) usage; fail "A0_INSTANCE must be darkxside or spark (got '$INSTANCE')" ;;
esac
# shellcheck disable=SC2154
[ -n "${A0_INSTANCES_COMPOSE_ARGS:-}" ] || fail "A0_INSTANCES_COMPOSE_ARGS is not set -- run through make (mk/a0-instances.mk)"

# Word-splitting is intended: the prefix is a list of `--env-file X` / `-f Y`
# tokens with no spaces inside a token.
# shellcheck disable=SC2086
compose() {
  docker compose -p "$PROJECT" --project-directory "$PMOVES_DIR" $A0_INSTANCES_COMPOSE_ARGS "$@"
}

# ---- 1. render ---------------------------------------------------------------
if ! render="$(compose config --format json 2>/dev/null)"; then
  fail "compose render failed -- run: make a0-instances-render"
fi
if ! fields="$(printf '%s' "$render" | "$PYTHON_BIN" "$PMOVES_DIR/tools/a0_instances.py" "$service")"; then
  exit 1 # the tool printed its own reason
fi
eval "$fields" # service container image usr_dir + the arrays networks external_networks model_hosts ports a0_mounts
# Arrays are iterated with the ${arr[@]+"${arr[@]}"} idiom: an EMPTY array is
# not an unbound variable under `set -u` on any bash version.

echo "=== $service: image $image | ports [${ports[*]-}] | networks [${networks[*]-}] ==="

# ---- 2. external networks must pre-exist (compose adopts, never creates) -----
for net in ${external_networks[@]+"${external_networks[@]}"}; do
  docker network inspect "$net" >/dev/null 2>&1 ||
    fail "network $net is external and does not exist -- make -C pmoves ensure-overlay-networks"
done

# ---- 3. the image must be local ----------------------------------------------
if ! docker image inspect "$image" >/dev/null 2>&1; then
  echo "ERROR: image $image is not present locally and the instances have no build stanza." >&2
  echo "       It is the stock Agent Zero image -- built by the agents bring-up: make -C pmoves up-agents" >&2
  echo "       (or point A0_INSTANCE_IMAGE at a published ref and pull it first)" >&2
  exit 1
fi

# ---- 4. presets: the checked-in variant, seeded only when nothing is live ----
dst="$usr_dir/plugins/_model_config/presets.yaml"
variant="$PMOVES_DIR/config/agent-zero/model-presets-$service.yaml"
[ -f "$variant" ] || fail "checked-in variant $variant is missing"
if [ -f "$dst" ]; then
  echo "presets: live file kept ($dst)"
else
  echo "presets: would seed $dst <- config/agent-zero/model-presets-$service.yaml"
fi

# ---- 5. reach: every compose service a model URL names must share a network --
for host in ${model_hosts[@]+"${model_hosts[@]}"}; do
  cid="$(docker ps -q \
    --filter "label=com.docker.compose.project=$PROJECT" \
    --filter "label=com.docker.compose.service=$host" | head -n1)"
  if [ -z "$cid" ]; then
    echo "ERROR: $service names $host in its model lane, but no $host container of project $PROJECT is running." >&2
    echo "       Start it first -- the Ollama road is: make -C pmoves up-ollama" >&2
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

# ---- 6. plan, or permissions + seed + start ----------------------------------
if [ "$DRY_RUN" = "1" ]; then
  echo "DRY_RUN=1: preflight passed; nothing seeded, nothing started."
  echo "plan: grant uid ${A0_RUNTIME_UID:-65532} rwX by ACL on ${#a0_mounts[@]} /a0 bind dirs, seed presets if absent, compose up -d $service"
  exit 0
fi

# ---- 6b. the runtime user must be able to write its own tree ------------------
# The stock image runs as uid 65532 (services/agent-zero/Dockerfile). A tree
# created here is owned by the OPERATOR, so that user cannot write it -- and
# "unwritable plugin dir" is failure 1 of the Known Road this lane follows.
# Grant the access with an ACL, the same entries the stock instance's data
# dirs carry on SPARK (user:65532:rwx + default). No root is needed: the owner
# sets the ACL, and ownership stays with the operator, so the files remain
# editable here. A filesystem without ACLs fails closed with the manual road.
RUNTIME_UID="${A0_RUNTIME_UID:-65532}"
command -v setfacl >/dev/null 2>&1 || fail "setfacl is required (package 'acl'), or once by hand: sudo chown -R $RUNTIME_UID:$RUNTIME_UID the instance's data/a0-instances/$INSTANCE tree"
for dir in ${a0_mounts[@]+"${a0_mounts[@]}"}; do
  mkdir -p "$dir"
  setfacl -R -m "u:$RUNTIME_UID:rwX" -m "d:$RUNTIME_UID:rwX" "$dir" 2>/dev/null ||
    fail "could not grant uid $RUNTIME_UID access to $dir (ACL unsupported?), or once by hand: sudo chown -R $RUNTIME_UID:$RUNTIME_UID $dir"
done
echo "permissions: uid $RUNTIME_UID rwX granted on ${#a0_mounts[@]} /a0 bind dirs (ACL)"

# ---- 6c. seed (only when nothing is live), then start -------------------------
if [ ! -f "$dst" ]; then
  # The directory ACL above is a DEFAULT acl too, so the copied file is
  # writable by the runtime user as well as by the operator.
  mkdir -p "$(dirname "$dst")" && cp "$variant" "$dst"
  echo "presets: seeded $dst <- config/agent-zero/model-presets-$service.yaml"
fi
compose up -d "$service"
